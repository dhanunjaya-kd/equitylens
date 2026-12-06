"""Order flow (footprint) from the user's own broker feed: Fyers or Upstox, read-only.

What is recorded, from the moment a symbol is opened in the Order flow panel while the broker is connected:
every update of the broker's live feed gives the last traded price, the day's total traded quantity and the best
bid / ask. The quantity traded since the previous update is the rise in the day's total (never invented). It is
counted as BUYING when it traded at or above the ask that stood before it, SELLING at or below the bid, and when it
traded between the two by its side of the mid-price, then by the tick rule (up from the last trade = buy) - the
standard quote rule (Lee & Ready, 1991) that footprint tools use with a level-1 feed. The panel says so.

Nothing is back-filled: brokers don't hand out past trades, so a day shows only what was recorded while connected.
Indices have no traded volume, so NIFTY / BANKNIFTY / FINNIFTY / MIDCPNIFTY / SENSEX use their nearest monthly future.
Stored in data/orderflow.sqlite3 (kept apart from the main database), per minute and price.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import logging
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests

from . import brokers, config

log = logging.getLogger("equitylens")
IST = timezone(timedelta(hours=5, minutes=30))
DB = config.DATA_DIR / "orderflow.sqlite3"
SETTINGS = config.DATA_DIR / "orderflow.json"
FUT_OF = {"NIFTY": "NIFTY", "BANKNIFTY": "BANKNIFTY", "FINNIFTY": "FINNIFTY", "MIDCPNIFTY": "MIDCPNIFTY", "SENSEX": "SENSEX"}
METHOD = ("Buy / sell split by the quote rule: a trade at or above the ask that stood before it is buying, at or below the "
          "bid is selling, between them by the side of the mid-price, then by the tick rule. Quantity = rise in the day's "
          "traded volume between two feed updates.")
MAX_SYMBOLS = 8

_lock = threading.RLock()
STATE: dict = {"status": "off", "broker": None, "message": None, "since": None, "symbols": {}}
_feed = {"obj": None, "broker": None}
_sym: dict = {}            # feed key -> {"symbol", "bid", "ask", "last", "side", "vtt"}
_dirty: dict = {}          # (symbol, minute) -> True
_mem: dict = {}            # (symbol, minute) -> {"bar": [o,h,l,c,v], "cells": {price: [buy, sell]}}
_big: list = []
_flusher: list = [None]


# ------------------------------------------------------------------ storage
def _db() -> sqlite3.Connection:
    c = sqlite3.connect(DB, timeout=30, check_same_thread=False)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("CREATE TABLE IF NOT EXISTS bars (sym TEXT, minute INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, buy REAL, sell REAL, PRIMARY KEY (sym, minute))")
    c.execute("CREATE TABLE IF NOT EXISTS cells (sym TEXT, minute INTEGER, price REAL, buy REAL, sell REAL, PRIMARY KEY (sym, minute, price))")
    c.execute("CREATE TABLE IF NOT EXISTS big (sym TEXT, ts REAL, price REAL, qty REAL, side TEXT)")
    return c


def flush() -> None:
    with _lock:
        keys = list(_dirty)
        _dirty.clear()
        rows = [(k, _mem.get(k)) for k in keys]
        big = _big[:]
        _big.clear()
    if not rows and not big:
        return
    c = _db()
    try:
        with c:
            for (sym, minute), m in rows:
                if not m:
                    continue
                o, h, l, cl, v = m["bar"]
                buy = sum(x[0] for x in m["cells"].values())
                sell = sum(x[1] for x in m["cells"].values())
                c.execute("INSERT OR REPLACE INTO bars VALUES (?,?,?,?,?,?,?,?,?)", (sym, minute, o, h, l, cl, v, buy, sell))
                c.executemany("INSERT OR REPLACE INTO cells VALUES (?,?,?,?,?)",
                              [(sym, minute, p, b, s) for p, (b, s) in m["cells"].items()])
            if big:
                c.executemany("INSERT INTO big VALUES (?,?,?,?,?)", big)
    finally:
        c.close()


def _flush_loop() -> None:
    while True:
        time.sleep(2)
        try:
            flush()
            _trim_memory()
        except Exception as e:  # noqa: BLE001
            log.warning("order flow: could not save: %s", e)


def _trim_memory() -> None:
    cut = (time.time() // 60 - 30) * 60          # keep the last half hour in memory; the rest is on disk
    with _lock:
        for k in [k for k in _mem if k[1] < cut and k not in _dirty]:
            _mem.pop(k, None)


# ------------------------------------------------------------------ the counting (pure, tested)
def side_of(price: float, bid: Optional[float], ask: Optional[float], last: Optional[float], last_side: Optional[str]) -> Optional[str]:
    if ask and price >= ask:
        return "buy"
    if bid and price <= bid:
        return "sell"
    if bid and ask and ask > bid:
        mid = (bid + ask) / 2
        if price > mid:
            return "buy"
        if price < mid:
            return "sell"
    if last is not None:
        if price > last:
            return "buy"
        if price < last:
            return "sell"
    return last_side


def on_update(key: str, price: Optional[float], vtt: Optional[float], bid: Optional[float], ask: Optional[float],
              ts: Optional[float], big_qty: float = 0) -> Optional[dict]:
    """One feed update -> the trade it holds (or None). Returns {"symbol", "minute", "price", "qty", "side"}."""
    with _lock:
        s = _sym.get(key)
        if s is None or price is None or not price > 0:
            return None
        out = None
        prev_vtt = s.get("vtt")
        if vtt is not None and prev_vtt is not None and vtt > prev_vtt:
            qty = vtt - prev_vtt
            side = side_of(price, s.get("bid"), s.get("ask"), s.get("last"), s.get("side"))
            t = ts or time.time()
            minute = int(t // 60 * 60)
            sym = s["symbol"]
            m = _mem.setdefault((sym, minute), {"bar": [price, price, price, price, 0.0], "cells": {}})
            b = m["bar"]
            b[1], b[2], b[3], b[4] = max(b[1], price), min(b[2], price), price, b[4] + qty
            cell = m["cells"].setdefault(round(price, 2), [0.0, 0.0])
            if side == "buy":
                cell[0] += qty
            elif side == "sell":
                cell[1] += qty
            else:                                  # the very first trade with no quote and no earlier trade: half each
                cell[0] += qty / 2
                cell[1] += qty / 2
            _dirty[(sym, minute)] = True
            if big_qty and qty >= big_qty:
                _big.append((sym, t, price, qty, side or "?"))
            out = {"symbol": sym, "minute": minute, "price": price, "qty": qty, "side": side}
            s["side"] = side or s.get("side")
            s["last"] = price
        if vtt is not None:
            s["vtt"] = vtt
        if bid:
            s["bid"] = bid
        if ask:
            s["ask"] = ask
        return out


# ------------------------------------------------------------------ instruments (broker master lists, once a day)
_master: dict = {}


def _cached_master(name: str, url: str, parse):
    hit = _master.get(name)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    val = parse(r.content)
    _master[name] = (time.time(), val)
    return val


def _fyers_fo(raw: bytes) -> list:
    out = []
    for row in csv.reader(io.StringIO(raw.decode("utf-8", "replace"))):
        if len(row) > 13 and row[9].endswith("FUT"):
            try:
                out.append({"ticker": row[9], "lot": float(row[3] or 0), "tick": float(row[4] or 0.05), "expiry": int(float(row[8] or 0)),
                            "under": row[13].strip()})
            except ValueError:
                continue
    return out


def _upstox_all(raw: bytes) -> list:
    return json.loads(gzip.decompress(raw).decode("utf-8"))


def instrument(broker: str, symbol: str) -> dict:
    """The broker's own code for the symbol: the stock itself, or for an index its nearest monthly future."""
    sym = symbol.upper().replace("US:", "")
    now = time.time()
    if broker == "fyers":
        if sym in FUT_OF:
            exch = "BSE" if sym == "SENSEX" else "NSE"
            fo = _cached_master(f"fyers_{exch}", f"https://public.fyers.in/sym_details/{exch}_FO.csv", _fyers_fo)
            futs = sorted([f for f in fo if f["under"] == FUT_OF[sym] and f["expiry"] > now], key=lambda f: f["expiry"])
            if not futs:
                raise ValueError(f"No live {sym} future in Fyers' list")
            f = futs[0]
            return {"key": f["ticker"], "label": f["ticker"].split(":")[1], "lot": f["lot"], "tick": f["tick"], "kind": "future"}
        return {"key": f"NSE:{sym}-EQ", "label": f"{sym} (NSE cash)", "lot": 1, "tick": 0.05, "kind": "stock"}
    if broker == "upstox":
        exch = "BSE" if sym == "SENSEX" else "NSE"
        allr = _cached_master(f"upstox_{exch}", f"https://assets.upstox.com/market-quote/instruments/exchange/{exch}.json.gz", _upstox_all)
        if sym in FUT_OF:
            seg = "BSE_FO" if sym == "SENSEX" else "NSE_FO"
            futs = sorted([r for r in allr if r.get("segment") == seg and r.get("instrument_type") == "FUT"
                           and (r.get("underlying_symbol") or r.get("name", "")).upper() == FUT_OF[sym] and (r.get("expiry") or 0) / 1000 > now],
                          key=lambda r: r["expiry"])
            if not futs:
                raise ValueError(f"No live {sym} future in Upstox' list")
            r = futs[0]
        else:
            r = next((x for x in allr if x.get("segment") == "NSE_EQ" and (x.get("trading_symbol") or "").upper() == sym), None)
            if not r:
                raise ValueError(f"{sym} is not in Upstox' NSE list")
        tick = float(r.get("tick_size") or 5)
        return {"key": r["instrument_key"], "label": r.get("trading_symbol") or sym, "lot": float(r.get("lot_size") or 1),
                "tick": tick / 100 if tick >= 1 else tick, "kind": "future" if sym in FUT_OF else "stock"}
    raise ValueError("Connect Fyers or Upstox in Settings first")


# ------------------------------------------------------------------ the broker feeds
def _pb_varint(b: bytes, i: int):
    r = s = 0
    while True:
        x = b[i]
        i += 1
        r |= (x & 0x7F) << s
        s += 7
        if not x & 0x80:
            return r, i


def pb_fields(b: bytes) -> list:
    """A protobuf message as [(field, wire type, value)] (value: int, float bits as bytes, or bytes)."""
    out, i, n = [], 0, len(b)
    while i < n:
        tag, i = _pb_varint(b, i)
        f, wt = tag >> 3, tag & 7
        if wt == 0:
            v, i = _pb_varint(b, i)
        elif wt == 1:
            v, i = b[i:i + 8], i + 8
        elif wt == 2:
            ln, i = _pb_varint(b, i)
            v, i = b[i:i + ln], i + ln
        elif wt == 5:
            v, i = b[i:i + 4], i + 4
        else:
            break
        out.append((f, wt, v))
    return out


def _d(v) -> float:
    import struct
    return struct.unpack("<d", v)[0] if isinstance(v, (bytes, bytearray)) and len(v) == 8 else float(v)


def upstox_decode(msg: bytes) -> list:
    """Upstox market-data feed v3 (protobuf FeedResponse) -> [(key, ltp, ltt_ms, vtt, bid, ask)] for full-mode stock
    and future updates. Field numbers from Upstox' MarketDataFeedV3.proto."""
    out = []
    for f, _, v in pb_fields(msg):
        if f != 2:                                         # feeds: map<string, Feed>
            continue
        key, feed = None, None
        for f2, _, v2 in pb_fields(v):
            if f2 == 1:
                key = v2.decode("utf-8", "replace")
            elif f2 == 2:
                feed = v2
        if not key or feed is None:
            continue
        ltp = ltt = vtt = bid = ask = None
        for f3, _, v3 in pb_fields(feed):
            if f3 != 2:                                    # fullFeed
                continue
            for f4, _, v4 in pb_fields(v3):
                if f4 != 1:                                # marketFF (indexFF has no volume)
                    continue
                for f5, _, v5 in pb_fields(v4):
                    if f5 == 1:                            # ltpc
                        for f6, _, v6 in pb_fields(v5):
                            if f6 == 1:
                                ltp = _d(v6)
                            elif f6 == 2:
                                ltt = v6
                    elif f5 == 2:                          # marketLevel.bidAskQuote[0]
                        for f6, _, v6 in pb_fields(v5):
                            if f6 == 1 and bid is None:
                                for f7, _, v7 in pb_fields(v6):
                                    if f7 == 2:
                                        bid = _d(v7)
                                    elif f7 == 4:
                                        ask = _d(v7)
                    elif f5 == 6:                          # vtt
                        vtt = v5
        out.append((key, ltp, ltt, vtt, bid, ask))
    return out


def _big_for(key: str) -> float:
    return (_sym.get(key) or {}).get("big") or 0


def _start_fyers(c: dict, keys: list) -> None:
    from .vendor.fyers_ws import data_ws

    def on_msg(m):
        if not isinstance(m, dict) or "ltp" not in m:
            return
        k = m.get("symbol")
        on_update(k, m.get("ltp"), m.get("vol_traded_today"), m.get("bid_price"), m.get("ask_price"),
                  m.get("last_traded_time"), _big_for(k))
        _live()

    def on_err(e):
        _set_status("error", f"Fyers: {str(e)[:200]}")

    def on_open():
        _feed["obj"].subscribe(symbols=keys, data_type="SymbolUpdate")
        _feed["obj"].keep_running()
        _set_status("connecting", "Fyers connected; waiting for the first trade")

    ws = data_ws.FyersDataSocket(access_token=f"{c['app_id']}:{c['token']}", log_path="", litemode=False, write_to_file=False,
                                 reconnect=True, on_connect=on_open, on_close=lambda m: _set_status("off", "Fyers feed closed"),
                                 on_error=on_err, on_message=on_msg)
    _feed.update(obj=ws, broker="fyers")
    threading.Thread(target=ws.connect, daemon=True).start()


def _start_upstox(c: dict, keys: list) -> None:
    import uuid
    import websocket
    tok = c["token"]

    def on_open(ws):
        ws.send(json.dumps({"guid": str(uuid.uuid4()), "method": "sub", "data": {"mode": "full", "instrumentKeys": keys}}).encode(),
                opcode=websocket.ABNF.OPCODE_BINARY)
        _set_status("connecting", "Upstox connected; waiting for the first trade")

    def on_msg(ws, msg):
        if not isinstance(msg, (bytes, bytearray)):
            return
        for key, ltp, ltt, vtt, bid, ask in upstox_decode(bytes(msg)):
            on_update(key, ltp, vtt, bid, ask, (ltt / 1000) if ltt else None, _big_for(key))
        _live()

    ws = websocket.WebSocketApp("wss://api.upstox.com/v3/feed/market-data-feed", header={"Authorization": f"Bearer {tok}", "Accept": "*/*"},
                                on_open=on_open, on_message=on_msg,
                                on_error=lambda ws, e: _set_status("error", f"Upstox: {str(e)[:200]}"),
                                on_close=lambda ws, a, b: _set_status("off", "Upstox feed closed"))
    _feed.update(obj=ws, broker="upstox")
    threading.Thread(target=lambda: ws.run_forever(ping_interval=20, ping_timeout=10), daemon=True).start()


def _live() -> None:
    if STATE["status"] != "live":
        _set_status("live", None)


def _set_status(st: str, msg: Optional[str]) -> None:
    with _lock:
        STATE.update(status=st, message=msg)
        if st == "live" and not STATE.get("since"):
            STATE["since"] = time.time()


def _stop() -> None:
    o = _feed.get("obj")
    _feed.update(obj=None, broker=None)
    if o is None:
        return
    try:
        if hasattr(o, "close_connection"):
            threading.Thread(target=o.close_connection, daemon=True).start()
        else:
            o.close()
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ settings and status
def _settings() -> dict:
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(broker: Optional[str] = None, big: Optional[float] = None) -> dict:
    s = _settings()
    if broker is not None:
        if broker not in ("fyers", "upstox", ""):
            raise ValueError("Order flow works with Fyers or Upstox")
        s["broker"] = broker
    if big is not None:
        s["big_lots"] = max(0.0, float(big))
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(s), encoding="utf-8")
    return s


def connected_brokers() -> dict:
    d = brokers._load()
    return {b: bool(d.get(b, {}).get("token")) and not d.get(b, {}).get("error") for b in ("fyers", "upstox")}


def chosen_broker() -> Optional[str]:
    con = connected_brokers()
    pick = _settings().get("broker")
    if pick and con.get(pick):
        return pick
    return next((b for b in ("fyers", "upstox") if con[b]), None)


def status() -> dict:
    with _lock:
        st = dict(STATE, symbols=dict(STATE["symbols"]))
    return {**st, "brokers": connected_brokers(), "broker": chosen_broker(), "settings": _settings(), "method": METHOD}


def watch(symbol: str) -> dict:
    """Start (or keep) recording this symbol. Returns its instrument."""
    if config.DEMO:
        raise ValueError("Order flow needs a live broker feed; demo mode has none")
    b = chosen_broker()
    if not b:
        raise ValueError("Connect Fyers or Upstox in Settings → Live market data to see order flow")
    sym = symbol.upper()
    with _lock:
        have = STATE["symbols"].get(sym)
    if have and _feed["broker"] == b and _feed["obj"] is not None:
        return have
    inst = instrument(b, sym)
    big_lots = float(_settings().get("big_lots") or 0)
    with _lock:
        STATE["symbols"][sym] = inst
        if len(STATE["symbols"]) > MAX_SYMBOLS:              # the oldest stops being recorded
            first = next(iter(STATE["symbols"]))
            STATE["symbols"].pop(first, None)
        _sym.clear()
        for s, i in STATE["symbols"].items():
            _sym[i["key"]] = {"symbol": s, "big": big_lots * (i.get("lot") or 1)}
        keys = [i["key"] for i in STATE["symbols"].values()]
    _stop()
    c = brokers._cfg(b)
    _set_status("connecting", f"Connecting to {b.title()}…")
    (_start_fyers if b == "fyers" else _start_upstox)(c, keys)
    if not _flusher[0]:
        _flusher[0] = threading.Thread(target=_flush_loop, daemon=True, name="orderflow-save")
        _flusher[0].start()
    return inst


# ------------------------------------------------------------------ reading back
def data(symbol: str, tf: int = 1, row: float = 0, day: Optional[str] = None, lots: bool = False) -> dict:
    sym = symbol.upper()
    flush()
    d = day or datetime.now(IST).date().isoformat()
    start = int(datetime.fromisoformat(d).replace(tzinfo=IST).timestamp())
    end = start + 86400
    c = _db()
    try:
        bars = c.execute("SELECT minute,o,h,l,c,v,buy,sell FROM bars WHERE sym=? AND minute>=? AND minute<? ORDER BY minute", (sym, start, end)).fetchall()
        cells = c.execute("SELECT minute,price,buy,sell FROM cells WHERE sym=? AND minute>=? AND minute<?", (sym, start, end)).fetchall()
        big = c.execute("SELECT ts,price,qty,side FROM big WHERE sym=? AND ts>=? AND ts<? ORDER BY ts", (sym, start, end)).fetchall()
        days = [r[0] for r in c.execute("SELECT DISTINCT date(minute, 'unixepoch', '+5 hours', '+30 minutes') FROM bars WHERE sym=? ORDER BY 1 DESC LIMIT 15", (sym,))]
    finally:
        c.close()
    inst = STATE["symbols"].get(sym) or {}
    lot = (inst.get("lot") or 1) if lots else 1
    tick = inst.get("tick") or 0.05
    step = row if row and row > 0 else tick
    q = lambda v: round(v / lot, 2)  # noqa: E731
    by = {}
    for m, p, b, s in cells:
        t = m - ((m - start) % (tf * 60))
        price = round(round(p / step) * step, 4)
        cell = by.setdefault(t, {}).setdefault(price, [0.0, 0.0])
        cell[0] += b
        cell[1] += s
    out, cvd = [], 0.0
    agg: dict = {}
    for m, o, h, l, cl, v, b, s in bars:
        t = m - ((m - start) % (tf * 60))
        a = agg.get(t)
        if a is None:
            agg[t] = [o, h, l, cl, v, b, s]
        else:
            a[1], a[2], a[3], a[4], a[5], a[6] = max(a[1], h), min(a[2], l), cl, a[4] + v, a[5] + b, a[6] + s
    for t in sorted(agg):
        o, h, l, cl, v, b, s = agg[t]
        cvd += b - s
        cl_cells = sorted(([p, q(x[0]), q(x[1])] for p, x in by.get(t, {}).items()), key=lambda z: -z[0])
        poc = max(cl_cells, key=lambda z: z[1] + z[2])[0] if cl_cells else None
        out.append({"t": t, "o": o, "h": h, "l": l, "c": cl, "v": q(v), "buy": q(b), "sell": q(s), "delta": q(b - s), "cvd": q(cvd),
                    "poc": poc, "cells": cl_cells})
    return {"symbol": sym, "day": d, "days": days, "tf": tf, "row": step, "lot": inst.get("lot"), "lots": bool(lots and lot > 1),
            "instrument": inst, "bars": out, "big": [{"t": r[0], "p": r[1], "q": q(r[2]), "side": r[3]} for r in big],
            "status": status(), "offset": 19800}
