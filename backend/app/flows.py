"""Smart-money data: who is really buying or selling. All official, free, no keys.

🇮🇳 NSE (nsearchives.nseindia.com / nseindia.com)
  📦 Delivery %          products/content/sec_bhavdata_full_DDMMYYYY.csv   (daily bhavcopy with deliverable quantity)
  🤝 Bulk & block deals  historicalOR CSV and daily bulk.csv · block.csv
  👔 Insider trades      api/corporates-pit                                  (SEBI PIT disclosures: promoters, directors, KMP)
  🚨 Surveillance        archives/equities/mkt/REG_INDDDMMYY.csv             (GSM, ASM, ESM, IBC, pledge, default… per NSE spec)
🇺🇸 SEC EDGAR
  👔 Form 4 insider trades (officers, directors, 10% owners), open-market buys & sells
"""
from __future__ import annotations

import csv
import io
import math
from functools import lru_cache
import random
import re
import statistics
import threading
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from typing import Optional

from . import calendars, config, sessions, store, us

ARCH = "https://nsearchives.nseindia.com"
IST = calendars.IST
_lock = threading.Lock()
_last = [0.0]


class FlowError(Exception):
    pass


class SessionMismatch(FlowError):
    pass


def _today() -> date:
    return datetime.now(IST).date()


def _nse_text(url: str, params: Optional[dict] = None, headers: Optional[dict] = None) -> Optional[str]:
    """GET from NSE with the browser-like cookie session. None = file not published (holiday / not yet)."""
    for attempt in range(2):
        with _lock:
            w = 1.0 - (time.time() - _last[0])
            if w > 0:
                time.sleep(w)
            _last[0] = time.time()
        try:
            r = calendars._nse_session().get(url, params=params, headers=headers, timeout=config.REQUEST_TIMEOUT)
        except Exception as e:  # noqa: BLE001
            calendars._nse["s"] = None
            if attempt:
                raise FlowError(f"NSE not reachable: {e}") from e
            continue
        if r.status_code == 404:
            return None
        if r.status_code == 200 and r.text.strip() and not r.text.lstrip().startswith("<"):
            return r.text
        calendars._nse["s"] = None            # expired cookies / blocked page → one fresh session
    raise FlowError("NSE refused the request (try again in a minute)")


def _f(v) -> Optional[float]:
    try:
        s = str(v).replace(",", "").strip()
        return float(s) if s not in ("", "-", "NA", "nil") else None
    except (TypeError, ValueError):
        return None


def _csv(text: str) -> list[dict]:
    rows = list(csv.reader(io.StringIO(text.removeprefix("ï»¿").lstrip("\ufeff"))))
    if not rows:
        return []
    head = [h.strip() for h in rows[0]]
    return [{head[i]: (c.strip() if isinstance(c, str) else c) for i, c in enumerate(r) if i < len(head)} for r in rows[1:] if any(x.strip() for x in r)]


def _pick(row: dict, *keys) -> Optional[str]:
    low = {k.lower().replace(" ", "").replace("_", ""): v for k, v in row.items()}
    for k in keys:
        v = low.get(k.lower().replace(" ", "").replace("_", ""))
        if v not in (None, ""):
            return v
    return None


# ================================================================== 📦 delivery %
def parse_bhav(text: str, expected: Optional[date] = None) -> dict:
    out, conflicts = {}, set()
    stamp = None
    for r in _csv(text):
        if (r.get("SERIES") or "").strip() not in ("EQ", "BE", "BZ", "SM", "ST"):
            continue
        if expected and (stamp is None or stamp != r.get("DATE1")):
            stamp = r.get("DATE1")
            if calendars._nse_date(stamp or "") != expected:
                raise SessionMismatch("Delivery file date does not match the requested session")
        sym = (r.get("SYMBOL") or "").strip().upper()
        close, prev = _f(r.get("CLOSE_PRICE")), _f(r.get("PREV_CLOSE"))
        qty, dq, dp = _f(r.get("TTL_TRD_QNTY")), _f(r.get("DELIV_QTY")), _f(r.get("DELIV_PER"))
        turnover = _f(r.get("TURNOVER_LACS"))
        if not sym or not close or not qty or close <= 0 or qty <= 0 or not qty.is_integer():
            continue
        if any(x is not None and not math.isfinite(x) for x in (close, prev, qty, dq, dp, turnover)):
            continue
        if dq is not None and (not dq.is_integer() or not 0 <= dq <= qty):
            continue
        if dp is not None and (not 0 <= dp <= 100 or (dq is not None and abs(dp - 100 * dq / qty) > 0.02)):
            continue
        point = {"close": close, "prev": prev, "qty": qty, "dq": dq, "dp": dp,
                 "turnover": round(turnover / 100, 2) if turnover is not None else None}
        if sym in out and out[sym] != point:
            conflicts.add(sym)
        out[sym] = point
    return {sym: row for sym, row in out.items() if sym not in conflicts}


@lru_cache(maxsize=150)
def _sample_day(path, d):
    # Test fixtures never enter an exchange archive or survive a process restart.
    return _demo_bhav(d)


def _bhav_day(d: date, *, online: bool = True) -> Optional[dict]:
    if config.DEMO:
        return _sample_day(str(config.DB_PATH), d) or None
    # Earlier cache entries carried no file date or indication of demo mode.
    key = "BHAV::DATED::" + d.isoformat()
    hit = store.get_company(key)
    if hit and hit[1].get("date") == d.isoformat() and hit[1].get("rows"):
        return hit[1]["rows"]
    if not online:
        return None
    text = _nse_text(f"{ARCH}/products/content/sec_bhavdata_full_{d.strftime('%d%m%Y')}.csv")
    rows = parse_bhav(text, expected=d) if text else {}
    if rows:
        store.put_company(key, {"date": d.isoformat(), "rows": rows})
    return rows or None


_delivery_lock = threading.Lock()
_retry_after = {}


def delivery_days(n: int = 10) -> list[tuple[str, dict]]:
    """Newest settled files. NSE sometimes serves the previous session on a holiday."""
    end = sessions.expected("IN")
    out = []
    with _delivery_lock:
        online = True
        for offset in range(2 * n + 12):
            d = end - timedelta(days=offset)
            if d.weekday() >= 5:
                continue
            key = (str(config.DB_PATH), d)
            fetch = online and time.monotonic() >= _retry_after.get(key, 0)
            try:
                rows = _bhav_day(d, online=fetch)
            except SessionMismatch:
                rows = None  # keep looking, never save a file under a different date
            except FlowError:
                online, rows = False, None  # continue through verified local copies
            if rows:
                out.append((d.isoformat(), rows))
                _retry_after.pop(key, None)
                if len(out) >= n:
                    break
            elif fetch and not config.DEMO:
                _retry_after[key] = time.monotonic() + 300
        if not out and not config.DEMO:
            for k in sorted(store.keys_like("BHAV::DATED::20%"), reverse=True):
                iso = k.rsplit("::", 1)[-1]
                if iso <= end.isoformat():
                    rows = _bhav_day(date.fromisoformat(iso), online=False)
                    if rows:
                        out.append((iso, rows))
                        if len(out) >= n:
                            break
    return out


def delivery() -> dict:
    hit = None if config.DEMO else store.get_company("DELIVERY::IN")
    if (hit and hit[1].get("dated") and time.time() - hit[0] < 1800
            and hit[1].get("date") == sessions.expected("IN").isoformat()
            and len(hit[1].get("days", [])) >= 10 and not hit[1].get("actions_incomplete")):
        return hit[1]
    days = delivery_days(10)
    if not days:
        if hit and hit[1].get("dated"):
            return hit[1]
        raise FlowError("No NSE bhavcopy found for the last two weeks")
    if hit and hit[1].get("dated") and hit[1].get("days") == [day for day, _ in days] and time.time() - hit[0] < 300:
        return hit[1]
    (d0, today), hist = days[0], days[1:]
    from . import movers
    from . import delivery_basis
    actions, incomplete = delivery_basis.action_window([day for day, _ in days], True)
    idx = {u["symbol"] for u in movers._universe("IN")}
    rows = []
    for sym, t in today.items():
        past = [h[sym] for _, h in hist if sym in h and h[sym].get("dq") is not None]
        avg_dq = statistics.mean(p["dq"] for p in past) if past else None
        percentages = [p["dp"] for p in past if p.get("dp") is not None]
        avg_dp = statistics.mean(percentages) if percentages else None
        prior = hist[0][1].get(sym, {}).get("close") if hist else None
        ref, _ = delivery_basis.reference(t, actions.get(d0, {}).get(sym), prior)
        ret = round((t["close"] / ref - 1) * 100, 2) if ref else None
        rows.append({"symbol": sym, "close": t["close"], "ret": ret, "dp": t["dp"], "dq": t["dq"], "turnover": t["turnover"],
                     "avg_dp": round(avg_dp, 1) if avg_dp is not None else None,
                     "dq_x": round(t["dq"] / avg_dq, 2) if avg_dq and t.get("dq") is not None else None, "in_index": sym in idx,
                     "deliv_value": round(t["dq"] * t["close"] / 1e7, 2) if t["dq"] is not None else None})     # ₹ Cr actually taken delivery
    out = {"date": d0, "days": [d for d, _ in days], "rows": rows,
           "source": "NSE daily bhavcopy with deliverable quantity (sec_bhavdata_full)"}
    out.update(dated=True, demo=config.DEMO, actions_incomplete=incomplete)
    if not config.DEMO:
        store.put_company("DELIVERY::IN", out)
    return out


def delivery_lists(d: dict, only_index: bool = True, min_turnover: float = 5.0) -> dict:
    rs = [r for r in d["rows"] if (not only_index or r["in_index"]) and (r["turnover"] or 0) >= min_turnover and r.get("dp") is not None and r.get("deliv_value") is not None]
    strong = lambda r: (r.get("dq_x") or 0) >= 1.5 and r["dp"] >= 50
    return {
        "buying": sorted([r for r in rs if (r["ret"] or 0) > 0 and strong(r)], key=lambda r: -(r["dq_x"] * r["dp"])),
        "selling": sorted([r for r in rs if (r["ret"] or 0) < 0 and strong(r)], key=lambda r: -(r["dq_x"] * r["dp"])),
        "highest": sorted(rs, key=lambda r: -r["dp"])[:60],
        "value": sorted(rs, key=lambda r: -r["deliv_value"])[:60],
    }


def delivery_for(sym: str) -> Optional[dict]:
    if sym.startswith("US:"):
        return None
    days = delivery_days(10)
    series = [{"date": d, "dp": rows[sym]["dp"], "dq": rows[sym]["dq"], "close": rows[sym]["close"], "qty": rows[sym]["qty"]}
              for d, rows in days if sym in rows]
    if not series:
        return None
    t, past = series[0], series[1:]
    percentages = [p["dp"] for p in past if p["dp"] is not None]
    quantities = [p["dq"] for p in past if p["dq"] is not None]
    avg = statistics.mean(percentages) if percentages else None
    avg_dq = statistics.mean(quantities) if quantities else None
    return {"today": t, "series": list(reversed(series)), "avg_dp": round(avg, 1) if avg is not None else None,
            "dq_x": round(t["dq"] / avg_dq, 2) if avg_dq and t["dq"] is not None else None}


# ================================================================== 🤝 bulk & block deals
def parse_deals(text: str, kind: str) -> list[dict]:
    out = []
    for r in _csv(text):
        sym = _pick(r, "Symbol")
        qty, px = _f(_pick(r, "Quantity Traded", "Quantity", "QTY")), _f(_pick(r, "Trade Price / Wght. Avg. Price", "Trade Price", "Price", "WAP"))
        side = (_pick(r, "Buy/Sell", "Buy / Sell", "BuySell") or "").strip().upper()
        dt_ = calendars._nse_date(_pick(r, "Date") or "")
        if (not sym or not dt_ or not qty or not px or side not in {"BUY", "SELL", "B", "S"}
                or not qty.is_integer() or qty <= 0 or px <= 0 or not math.isfinite(qty * px)):
            continue
        out.append({"kind": kind, "date": dt_.isoformat(), "symbol": sym.strip().upper(), "name": _pick(r, "Security Name", "Name") or sym,
                    "client": (_pick(r, "Client Name", "Client") or "").strip(), "side": "BUY" if side.startswith("B") else "SELL",
                    "qty": qty, "price": px, "value": round(qty * px / 1e7, 2), "remarks": _pick(r, "Remarks")})
    return out


def _client_key(name: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (name or "").upper())


def dedupe_deals(rows: list[dict]) -> list[dict]:
    """NSE lists a trade made in the block-deal window in BOTH files: block.csv, and bulk.csv when it is more than
    0.5% of the company. Same day, stock, client (spaces / dots ignored), side and quantity, price within 0.5%
    -> one trade, kept as the block deal and marked also_bulk. Different quantities stay separate trades."""
    blocks = [r for r in rows if r["kind"] == "block"]
    out = [dict(r) for r in blocks]
    used: set = set()
    for b in rows:
        if b["kind"] != "bulk":
            continue
        k = (b["date"], b["symbol"], _client_key(b["client"]), b["side"], b["qty"])
        hit = next((i for i, x in enumerate(blocks) if i not in used and (x["date"], x["symbol"], _client_key(x["client"]), x["side"], x["qty"]) == k
                    and x["price"] and abs(x["price"] - b["price"]) / x["price"] <= 0.005), None)
        if hit is None:
            out.append(dict(b))
        else:
            used.add(hit)
            out[hit]["also_bulk"] = True
    return out


DEAL_HISTORY = "https://www.nseindia.in/api/historicalOR/bulk-block-short-deals"
DEAL_PAGE = "https://www.nseindia.in/report-detail/display-bulk-and-block-deals"
DEAL_KINDS = ("bulk", "block")
_deal_lock = threading.Lock()


def _deal_feed(kind, start, end, target):
    """The archive's JSON response is truncated. The CSV contains the full date range."""
    params = {"optionType": kind + "_deals", "from": start.strftime("%d-%m-%Y"),
              "to": end.strftime("%d-%m-%Y"), "csv": "true"}
    days, bounds = {}, None
    for history in (True, False):
        try:
            text = (_nse_text(DEAL_HISTORY, params, headers={"Referer": DEAL_PAGE}) if history
                    else _nse_text(f"{ARCH}/content/equities/{kind}.csv"))
            if not text:
                continue
            parsed = parse_deals(text, kind)
            if not parsed or len(parsed) != len(_csv(text)):
                continue  # malformed export, never replace a complete day with a subset
            batch = {}
            for row in parsed:
                if start.isoformat() <= row["date"] <= end.isoformat():
                    batch.setdefault(row["date"], []).append(row)
            days.update(batch)
            if history and days:
                bounds = (min(days), max(days))
                if bounds[1] >= target:
                    break
        except (FlowError, csv.Error, ValueError):
            continue
    return days, bounds


def _sync_deals(end, target):
    start = end - timedelta(days=29)
    calendar = (store.get_company("SESSION::IN") or (0, {}))[1].get("days", [])
    dates = {d for d in calendar if start.isoformat() <= d <= target}
    feeds = {k: _deal_feed(k, start, end, target) for k in DEAL_KINDS}
    for batch, _ in feeds.values():
        dates.update(batch)
    for day in sorted(dates, reverse=True):
        key = "DEALS::" + day
        previous = (store.get_company(key) or (0, {}))[1]
        rows = previous.get("rows", [])
        covered = set(previous.get("covered", [r["kind"] for r in rows]))
        for kind, (batch, bounds) in feeds.items():
            if day in batch:
                # One feed can publish before the other. Keep its counterpart intact.
                rows = [r for r in rows if r["kind"] != kind] + batch[day]
                covered.add(kind)
            elif bounds and bounds[0] < day < bounds[1]:
                # Only an intervening confirmed trading day can be called empty.
                covered.add(kind)
        if covered and (rows != previous.get("rows") or sorted(covered) != previous.get("covered")):
            store.put_company(key, {"rows": rows, "covered": sorted(covered)})
    status = {"end": end.isoformat(), "target": target,
              "archives": all(bounds for _, bounds in feeds.values()),
              "current": all(target in batch for batch, _ in feeds.values())}
    store.put_company("DEALS::check", status)
    return status


def deals(day: Optional[str] = None) -> dict:
    end = sessions.expected("IN")
    target = sessions.latest("IN") or end.isoformat()
    last = {}
    if config.DEMO:
        dates = [(end - timedelta(days=i)).isoformat() for i in range(10) if (end - timedelta(days=i)).weekday() < 5]
        selected = day or dates[0]
        rows = [r for kind in DEAL_KINDS for r in parse_deals(_demo_deals(kind, date.fromisoformat(selected)), kind)] if selected in dates else []
        covered = DEAL_KINDS if selected in dates else ()
    else:
        with _deal_lock:
            ts, last = store.get_company("DEALS::check") or (0, {})
            if (last.get("target") != target or last.get("end") != end.isoformat()
                    or time.time() - ts >= (3600 if last.get("archives") and last.get("current") else 900)):
                last = _sync_deals(end, target)
        dates = sorted((k[7:] for k in store.keys_like("DEALS::20%") if k[7:] <= end.isoformat()), reverse=True)
        selected = day or (dates[0] if dates else None)
        data = (store.get_company("DEALS::" + selected) or (0, {}))[1] if selected in dates else {}
        rows = [r for r in data.get("rows", []) if r.get("date") == selected]
        covered = data.get("covered", {r["kind"] for r in rows})
    return {"date": selected, "dates": dates, "target": target, "demo": config.DEMO,
            "history_incomplete": last.get("archives") is False,
            "pending": [k for k in DEAL_KINDS if k not in covered],
            "rows": sorted(dedupe_deals(rows), key=lambda r: -r["value"]),
            "source": "NSE bulk and block deals"}


def deals_for(sym: str) -> list[dict]:
    if config.DEMO:
        return [r for r in deals()["rows"] if r["symbol"] == sym]
    rows = []
    for k in store.keys_like("DEALS::20%"):
        hit = store.get_company(k)
        rows += dedupe_deals([r for r in (hit[1]["rows"] if hit else []) if r["symbol"] == sym])
    return sorted(rows, key=lambda r: r["date"], reverse=True)


# ================================================================== 👔 India insider (PIT) trades
def parse_pit(j) -> list[dict]:
    data = j if isinstance(j, list) else (j or {}).get("data") or []
    out = []
    for r in data:
        sym = (r.get("symbol") or "").strip().upper()
        sec = (r.get("secType") or "").lower()
        if not sym or (sec and not any(w in sec for w in ("equity", "share"))):
            continue
        typ = (r.get("tdpTransactionType") or r.get("transactionType") or "").strip()
        qty, val = _f(r.get("secAcq")), _f(r.get("secVal"))
        d = next((x for x in (calendars._nse_date(r.get(k) or "") for k in ("acqfromDt", "acqtoDt", "date", "intimDt")) if x), None)
        cat = (r.get("personCategory") or "").strip()
        mode = (r.get("acqMode") or "").strip()
        side = "BUY" if typ.lower().startswith("buy") or typ.lower() == "acquisition" else "SELL" if typ.lower().startswith(("sell", "sale", "disposal")) \
            else "PLEDGE" if "pledge" in typ.lower() and "revok" not in typ.lower() and "release" not in typ.lower() else "OTHER"
        out.append({"symbol": sym, "name": (r.get("company") or sym).strip(), "person": (r.get("acqName") or "").strip(), "category": cat,
                    "promoter": "promoter" in cat.lower(), "type": typ or side, "side": side, "mode": mode,
                    "market": "market" in mode.lower(), "qty": qty, "value": round(val / 1e7, 3) if val else None,   # ₹ Cr
                    "price": round(val / qty, 2) if val and qty else None, "date": d.isoformat() if d else None,
                    "after_pct": _f(r.get("afterAcqSharesPer")), "before_pct": _f(r.get("befAcqSharesPer")),
                    "reported": (r.get("intimDt") or "")[:11].strip() or None})
    return out


PIT_API = "https://www.nseindia.com/api/corporates-pit"
PIT_GG_API = "https://www.nseindia.com/api/corporates-pit-gg"     # newer list (XBRL-era filings, since May 2026)

# old-style field -> fragments of the field names a newer NSE list may use
_PIT_FIELDS = {
    "symbol": ("symbol",), "company": ("companyname", "company", "smname", "issuer"),
    "acqName": ("acqname", "nameoftheperson", "nameofperson", "personname", "acquirer", "insidername"),
    "personCategory": ("personcategory", "categoryofperson", "category"),
    "tdpTransactionType": ("tdptransactiontype", "transactiontype", "typeoftransaction", "acqdisp", "buysell"),
    "acqMode": ("acqmode", "modeofacq", "mode"),
    "secAcq": ("secacq", "noofsecurities", "numberofsecurities", "quantity", "noofshares"),
    "secVal": ("secval", "valueofsecurit", "value"),
    "acqfromDt": ("acqfromdt", "acqfrom", "dateofallotment", "fromdate", "transactiondate", "tradedate"),
    "acqtoDt": ("acqtodt", "acqto", "todate"),
    "intimDt": ("intimdt", "intimation", "broadcast", "submission", "disseminat", "date"),
    "secType": ("sectype", "typeofsecurit", "securitytype"),
    "befAcqSharesPer": ("befacqsharesper", "beforeper", "prepercent", "preholding"),
    "afterAcqSharesPer": ("afteracqsharesper", "afterper", "postpercent", "postholding"),
    "xbrl": ("xbrl",),
}


def pit_normalise(r: dict) -> dict:
    """Map a record from either NSE insider list onto the classic corporates-pit field names."""
    if not isinstance(r, dict) or ("symbol" in r and "secAcq" in r):
        return r
    norm = {re.sub(r"[^a-z0-9]", "", k.lower()): k for k in r}
    out, used = {}, set()
    for field, frags in _PIT_FIELDS.items():
        for frag in frags:
            key = next((orig for low, orig in norm.items() if low not in used and (low == frag or frag in low)), None)
            if key is not None:
                out[field] = r[key]
                used.add(re.sub(r"[^a-z0-9]", "", key.lower()))
                break
    return out
PIT_PAGE = "https://www.nseindia.com/companies-listing/corporate-filings-insider-trading"


def _pit_json(params: dict, api: str = PIT_API) -> list:
    import json as _json
    text = _nse_text(api, params, headers={"Referer": PIT_PAGE})
    j = _json.loads(text) if text else {}
    return j if isinstance(j, list) else (j or {}).get("data") or []


def pit_variants(start, end) -> list[tuple[str, dict]]:
    f = "%d-%m-%Y"
    return [("date range", {"index": "equities", "from_date": start.strftime(f), "to_date": end.strftime(f)}),
            ("latest (as NSE's page loads it)", {"index": "equities"}),
            ("date range, no index", {"from_date": start.strftime(f), "to_date": end.strftime(f)})]


def pit_gg_variants(start, end) -> list[dict]:
    f = "%d-%m-%Y"
    return [{"index": "equities", "from_date": start.strftime(f), "to_date": end.strftime(f)}, {"index": "equities"}, {}]


def pit_fetch(start, end) -> dict:
    """NSE's insider API can answer an empty list unless it is asked the way its own page asks:
    open the insider-trading page first (cookies + referer), then try the request shapes the page uses,
    and finally week by week."""
    try:
        calendars._nse_session().get(PIT_PAGE, timeout=config.REQUEST_TIMEOUT)
    except Exception:  # noqa: BLE001
        pass
    for _, params in pit_variants(start, end):
        try:
            data = _pit_json(params)
        except Exception:  # noqa: BLE001
            data = []
        if data:
            return {"data": data}
    for params in pit_gg_variants(start, end):            # NSE's newer insider list
        try:
            data = _pit_json(params, PIT_GG_API)
        except Exception:  # noqa: BLE001
            data = []
        if data:
            return {"data": data, "kind": "gg"}           # list of filings; details live in each filing's XBRL
    data, d = [], end
    while d > start:                                      # last resort: 7-day windows
        a = max(start, d - timedelta(days=6))
        try:
            data += _pit_json({"index": "equities", "from_date": a.strftime("%d-%m-%Y"), "to_date": d.strftime("%d-%m-%Y")})
        except Exception:  # noqa: BLE001
            pass
        d = a - timedelta(days=1)
    return {"data": data}


# ---- details of each filing (NSE's newer list only links to an XBRL file per filing)
_xq: list = []                  # filings waiting for their XBRL
_xq_lock = threading.Lock()
_xq_running = [False]


def _xml_key(url: str) -> str:
    return "PITX2::" + url.rsplit("/", 1)[-1]


def _nse_xml(url: str) -> Optional[str]:
    with _lock:
        w = 1.0 - (time.time() - _last[0])
        if w > 0:
            time.sleep(w)
        _last[0] = time.time()
    r = calendars._nse_session().get(url, timeout=config.REQUEST_TIMEOUT)
    if r.status_code == 200 and ("contextRef" in r.text or "<xbrl" in r.text[:2000]):
        return r.text
    return None


def _pick_fact(g: dict, wants: list, exclude: tuple = ()) -> Optional[str]:
    """First fact whose (lower-cased) name contains every fragment of one of the wanted groups."""
    for frags in wants:
        for k, v in g.items():
            if all(f in k for f in frags) and not any(x in k for x in exclude):
                return v
    return None


def _pct(v) -> Optional[float]:
    """XBRL stores percentages as fractions (0.0006 = 0.06 %)."""
    x = _f(v)
    return round(x * 100, 4) if x is not None else None


def parse_pit_xbrl(text: str) -> list[dict]:
    """A SEBI PIT (Regulation 7) XBRL filing -> one classic-style record per person/transaction.
    Facts are grouped by their XBRL context; field names are matched by meaning, not exact tags."""
    root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    by_ctx: dict = {}
    for el in root.iter():
        ctx = el.get("contextRef")
        val = (el.text or "").strip()
        if not ctx or not val:
            continue
        local = el.tag.rsplit("}", 1)[-1]
        by_ctx.setdefault(ctx, {})[re.sub(r"[^a-z0-9]", "", local.lower())] = val

    def person_of(f: dict) -> Optional[str]:
        return _pick_fact(f, [("nameof", "person"), ("nameof", "acquirer"), ("nameof", "promoter"), ("nameof", "director"),
                         ("acquirer", "name"), ("personname",)], exclude=("company", "entity", "compliance", "signatory"))

    common: dict = {}
    for f in by_ctx.values():
        if not person_of(f):
            common.update(f)
    out = []
    for f in by_ctx.values():
        who = person_of(f)
        if not who:
            continue
        g = {**common, **f}
        out.append({
            "acqName": who,
            "personCategory": _pick_fact(g, [("categoryof", "person"), ("category",)]),
            "secType": _pick_fact(g, [("typeof", "securit", "acqui"), ("typeof", "securit", "dispos"), ("typeof", "securit")],
                             exclude=("prior", "post", "derivative")),
            "secAcq": _pick_fact(g, [("number", "securit", "acqui"), ("number", "securit", "dispos"), ("number", "securit", "transact"),
                                ("noof", "securit"), ("number", "securit")], exclude=("prior", "pre", "post", "after", "held", "derivative")),
            "secVal": _pick_fact(g, [("value", "securit"), ("value", "transaction"), ("value",)], exclude=("prior", "post", "face", "derivative")),
            "tdpTransactionType": _pick_fact(g, [("transaction", "type"), ("typeof", "transaction"), ("acquisitionordisposal",), ("buyorsell",)]),
            "acqMode": _pick_fact(g, [("modeof",), ("mode",)]),
            "acqfromDt": _pick_fact(g, [("date", "from"), ("from", "date")], exclude=("intimation",)),
            "acqtoDt": _pick_fact(g, [("dateto",), ("todate",), ("date", "allotment", "to")], exclude=("intimation", "from")),
            "intimDt": _pick_fact(g, [("intimation",)]),
            "befAcqSharesPer": _pct(_pick_fact(g, [("prior", "percent"), ("percent", "pre"), ("percent", "prior"), ("shareholding", "pre"),
                                                    ("percent", "before")])),
            "afterAcqSharesPer": _pct(_pick_fact(g, [("post", "percent"), ("percent", "post"), ("shareholding", "post"), ("percent", "after")])),
        })
    return out


def _filing_url(r: dict) -> Optional[str]:
    u = r.get("xmlFileName") or next((v for v in r.values() if isinstance(v, str) and v.lower().endswith(".xml")), None)
    return u if u and u.startswith("http") else None


def _fetch_filing(url: str) -> Optional[list]:
    try:
        text = _nse_xml(url)
    except Exception:  # noqa: BLE001
        return None
    if not text:
        return None
    try:
        rows = parse_pit_xbrl(text)
    except ET.ParseError:
        rows = []
    store.put_company(_xml_key(url), {"rows": rows})
    return rows


def _fill_queue() -> None:
    while True:
        with _xq_lock:
            if not _xq:
                _xq_running[0] = False
                return
            url = _xq.pop(0)
        if not store.get_company(_xml_key(url)):
            _fetch_filing(url)


_pl_busy: set = set()


def _refresh_pitlist(lk: str, start, end) -> None:
    if lk in _pl_busy:
        return
    _pl_busy.add(lk)

    def run():
        try:
            j = pit_fetch(start, end)
            if j.get("data"):
                store.put_company(lk, j)
        except Exception:  # noqa: BLE001
            pass
        finally:
            _pl_busy.discard(lk)
    threading.Thread(target=run, daemon=True).start()


def expand_filings(data: list, budget: int = 0) -> tuple[list, int]:
    """Turn NSE's filing list into classic records using each filing's XBRL.
    Up to `budget` uncached filings are read now; the rest are read in the background.
    Returns (records, number still waiting)."""
    out, waiting, todo = [], 0, []
    saved = store.get_many([_xml_key(u) for u in (_filing_url(r) for r in data) if u])   # one query, not one per filing
    for r in data:
        base = {"symbol": r.get("symbol"), "company": r.get("companyName") or r.get("company"),
                "intimDt": r.get("broadcastDateTime") or r.get("exchdisstime"), "xbrl": r.get("ixbrl")}
        url = _filing_url(r)
        hit = saved.get(_xml_key(url)) if url else None
        rows = hit[1]["rows"] if hit else None
        if rows is None and url and budget > 0:
            budget -= 1
            rows = _fetch_filing(url)
        if rows:
            out += [{**base, **d} for d in rows]
        else:
            norm = pit_normalise(r)
            out.append({**norm, **base, "tdpTransactionType": "Filing (details loading)" if url and rows is None else "Filing"})
            if url and rows is None:
                waiting += 1
                todo.append(url)
    if todo:
        with _xq_lock:
            for u in todo:
                if u not in _xq:
                    _xq.append(u)
            start = not _xq_running[0]
            _xq_running[0] = True
        if start:
            threading.Thread(target=_fill_queue, daemon=True).start()
    return out, waiting


def insiders_in(days: int = 30, symbol: Optional[str] = None, *, background=False) -> dict:
    sym = (symbol or "").upper()
    key = ("DEMO::" if config.DEMO else "") + f"PIT5::IN::{days}" + (f"::{sym}" if sym else "")
    lk = f"PITLIST::{days}"
    hit = store.get_company(key)
    if (hit and hit[1].get("to") == _today().isoformat()
            and time.time() - hit[0] < (15 if hit[1].get("waiting") else 900)
            and (config.DEMO or hit[1].get("list_stamp") == store.stamp(lk))):
        return hit[1]
    end, start = _today(), _today() - timedelta(days=days)
    waiting = 0
    stamp, saved = None, False
    if config.DEMO:
        j = _demo_pit(start, end)
    else:
        lhit = store.get_company(lk)
        stamp = lhit[0] if lhit else None
        if (lhit and lhit[1].get("data") and time.time() - stamp < 900
                and datetime.fromtimestamp(stamp, IST).date() == end):
            j = lhit[1]
        elif not background and lhit and lhit[1].get("data"):
            j = lhit[1]                                   # show the saved list now, fetch the new one in the background
            saved = True
            _refresh_pitlist(lk, start, end)
        else:
            j = pit_fetch(start, end)
            if not j.get("data"):
                raise FlowError("NSE insider disclosures are currently unavailable. Retrying automatically.")
            store.put_company(lk, j)
            stamp = store.stamp(lk)
        if j.get("kind") == "gg":
            data = [r for r in j["data"] if not sym or (r.get("symbol") or "").upper() == sym]
            # one stock: read up to 25 filings now. The full list never waits on NSE: it shows what is saved
            # and the rest are read in the background (the page checks again while any are waiting).
            recs, waiting = expand_filings(data, budget=25 if sym else 0)
            j = {"data": recs}
    rows = [r for r in parse_pit(j) if r["date"] and (not sym or r["symbol"] == sym)]
    rows.sort(key=lambda r: (r["date"], r["value"] or 0), reverse=True)
    if saved:
        end = datetime.fromtimestamp(stamp, IST).date()
        start = end - timedelta(days=days)
    out = {"rows": rows, "from": start.isoformat(), "to": end.isoformat(), "waiting": waiting,
           "list_stamp": stamp, "saved": saved, "demo": config.DEMO,
           "source": "NSE insider-trading disclosures (SEBI PIT regulations)"}
    store.put_company(key, out)
    return out


def summarise(rows: list[dict], money_key: str = "value") -> dict:
    mk = [r for r in rows if r.get("market") and r["side"] in ("BUY", "SELL")]
    b = [r for r in mk if r["side"] == "BUY"]
    s = [r for r in mk if r["side"] == "SELL"]
    bv, sv = sum(r[money_key] or 0 for r in b), sum(r[money_key] or 0 for r in s)
    buyers = {r["person"] for r in b if r["person"]}
    recent = [r for r in b if r["date"] and r["date"] >= (_today() - timedelta(days=30)).isoformat()]
    return {"buys": len(b), "sells": len(s), "buy_value": round(bv, 2), "sell_value": round(sv, 2), "net_value": round(bv - sv, 2),
            "buyers": len(buyers), "cluster": len({r["person"] for r in recent if r["person"]}) >= 2,
            "pledges": sum(1 for r in rows if r["side"] == "PLEDGE")}


# ================================================================== 🚨 NSE surveillance (REG_IND)
# column → (label for code, severity) per NSE's REG_IND file structure (100 = not under the measure)
SURV = [
    ("GSM", lambda c: "Shortlisted for GSM" if c == "0" else f"GSM stage {c}", "high"),
    ("Long_Term_Additional_Surveillance_Measure", lambda c: f"Long-term ASM stage {c}", "high"),
    ("Unsolicited_SMS", lambda c: "Unsolicited SMS/tips watchlist", "medium"),
    ("Insolvency_Resolution_Process", lambda c: "Insolvency (IBC) disclosure" if c == "0" else f"Insolvency (IBC) stage {'I' if c == '1' else 'II'}", "high"),
    ("Short_Term_Additional_Surveillance_Measure", lambda c: f"Short-term ASM stage {c}", "medium"),
    ("Default", lambda c: "Loan default disclosed" if c == "0" else "Under surveillance for loan default", "high"),
    ("ICA", lambda c: "Inter-creditor agreement (stressed loans)", "medium"),
    ("Pledge", lambda c: "High promoter pledge (surveillance)", "high"),
    ("Add-on_PB", lambda c: "Add-on price band", "medium"),
    ("Total Pledge", lambda c: "High total pledge (promoter + others)", "medium"),
    ("Social Media Platforms", lambda c: "Under social-media tip surveillance", "medium"),
    ("ESM", lambda c: f"Enhanced Surveillance (ESM) stage {'I' if c == '1' else 'II'}", "high"),
    ("Loss making", lambda c: "Loss-making for 8+ quarters", "medium"),
    ("The Overall encumbered share in the scrip is more than 50 Percent", lambda c: "Promoter encumbrance ≥ 50% of capital", "high"),
    ("Under BZ/SZ Series", lambda c: "Moved to BZ/SZ series (non-compliance)", "high"),
    ("Company has failed to pay Annual listing fee", lambda c: "Annual listing fee unpaid", "medium"),
    ("Derivative contracts in the scrip to be moved out of F and O", lambda c: "Being moved out of F&O", "medium"),
]
# positions per the published layout, used when a header name differs slightly
SURV_POS = {"GSM": 5, "Long_Term_Additional_Surveillance_Measure": 6, "Unsolicited_SMS": 7, "Insolvency_Resolution_Process": 8,
            "Short_Term_Additional_Surveillance_Measure": 9, "Default": 10, "ICA": 11, "Pledge": 14, "Add-on_PB": 15, "Total Pledge": 16,
            "Social Media Platforms": 17, "ESM": 18, "Loss making": 19,
            "The Overall encumbered share in the scrip is more than 50 Percent": 20, "Under BZ/SZ Series": 21,
            "Company has failed to pay Annual listing fee": 22, "Derivative contracts in the scrip to be moved out of F and O": 24}


def parse_reg_ind(text: str) -> dict:
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    if not rows:
        return {}
    head = [h.strip() for h in rows[0]]
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    hidx = {norm(h): i for i, h in enumerate(head)}
    sym_i = hidx.get("symbol", 1)
    out = {}
    for r in rows[1:]:
        if len(r) <= sym_i or not r[sym_i].strip():
            continue
        flags = []
        for col, label, sev in SURV:
            i = next((v for k, v in hidx.items() if k.startswith(norm(col)[:14])), SURV_POS[col])
            if i >= len(r):
                continue
            code = r[i].strip()
            if code and code != "100":
                flags.append({"measure": col, "code": code, "label": label(code), "severity": sev})
        if flags:
            out[r[sym_i].strip().upper()] = flags
    return out


REPORTS_API = "https://www.nseindia.com/api/daily-reports"


def report_files(key: str = "CM") -> list[dict]:
    """NSE's 'All reports' page lists each day's files with their real names and folders.
    Returns [{"name": "REG_IND131126.csv", "url": "https://nsearchives…/REG_IND131126.csv", "group": "CurrentDay"}]."""
    import json as _json
    text = _nse_text(REPORTS_API, {"key": key}, headers={"Referer": "https://www.nseindia.com/all-reports"})
    j = _json.loads(text) if text else {}
    out = []
    for group, items in (j.items() if isinstance(j, dict) else [("all", j)]):
        for it in items if isinstance(items, list) else []:
            if not isinstance(it, dict):
                continue
            vals = [str(v) for v in it.values() if isinstance(v, str)]
            name = next((v for v in vals if re.search(r"\.(csv|zip|txt|dat)$", v, re.I) and "/" not in v), "")
            path = next((v for v in vals if v.startswith("http")), "")
            if name and path:
                url = path if path.lower().endswith(name.lower()) else path.rstrip("/") + "/" + name
                out.append({"name": name, "url": url, "group": group, "title": it.get("displayName") or it.get("fileKey") or ""})
    return out


def surveillance_report_urls() -> list[str]:
    try:
        files = report_files("CM")
    except Exception:  # noqa: BLE001
        return []
    hits = [f for f in files if re.match(r"REG1?_IND", f["name"], re.I) or "surveillance" in f["title"].lower()]
    hits.sort(key=lambda f: (f["group"] != "CurrentDay", not f["name"].upper().startswith("REG_IND")))
    return [f["url"] for f in hits]


def _fetch_report(url: str) -> Optional[str]:
    """A report file as text; zipped reports are unpacked."""
    if not url.lower().endswith(".zip"):
        return _nse_text(url)
    import zipfile
    r = calendars._nse_session().get(url, timeout=config.REQUEST_TIMEOUT)
    if r.status_code != 200:
        return None
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        inner = next((n for n in z.namelist() if n.lower().endswith(".csv")), None)
        return z.read(inner).decode("utf-8", "replace") if inner else None


def surveillance_urls(d) -> list[str]:
    """REG_IND file names NSE has used: DDMMYY, DDMMYYYY, and the REG1_IND variant."""
    a, b = d.strftime("%d%m%y"), d.strftime("%d%m%Y")
    return [f"{ARCH}/archives/equities/mkt/REG_IND{a}.csv", f"{ARCH}/archives/equities/mkt/REG1_IND{a}.csv",
            f"{ARCH}/archives/equities/mkt/REG_IND{b}.csv", f"{ARCH}/archives/equities/mkt/REG1_IND{b}.csv"]


def surveillance() -> dict:
    key = "DEMO::SURV::IN" if config.DEMO else "SURV::IN"
    hit = store.get_company(key)
    if hit and time.time() - hit[0] < 3600 and hit[1].get("date", "") >= sessions.expected("IN").isoformat():
        return hit[1]
    d, text, used, tried = _today(), None, None, 0
    if not config.DEMO:                                  # 1) the file NSE's own report list points to
        for url in surveillance_report_urls():
            tried += 1
            try:
                text = _fetch_report(url)
            except Exception:  # noqa: BLE001
                text = None
            if text and parse_reg_ind(text):
                m = re.search(r"(\d{6,8})\.", url)
                if not m:
                    continue
                try:
                    used = datetime.strptime(m.group(1), "%d%m%y" if len(m.group(1)) == 6 else "%d%m%Y").date()
                except ValueError:
                    continue
                if hit and hit[1]["date"] > used.isoformat():
                    return dict(hit[1], saved=True)
                out = {"date": used.isoformat(), "flags": parse_reg_ind(text), "source": "NSE surveillance indicator file (REG_IND)"}
                store.put_company(key, out)
                return out
            text = None
    for _ in range(12):                                  # 2) the usual archive file names
        if hit and d.isoformat() <= hit[1]["date"]:
            return dict(hit[1], saved=True)
        if d.weekday() < 5:
            if config.DEMO:
                text = _demo_reg_ind()
            else:
                for url in surveillance_urls(d):
                    tried += 1
                    try:
                        text = _nse_text(url)
                    except FlowError:
                        text = None
                    if text and parse_reg_ind(text):
                        break
                    text = None
            if text:
                used = d
                break
        d -= timedelta(days=1)
    if not text:
        if hit:
            return dict(hit[1], saved=True)
        raise FlowError(f"NSE surveillance file not found for the last two weeks ({tried} file names tried)")
    out = {"date": used.isoformat(), "flags": parse_reg_ind(text), "source": "NSE surveillance indicator file (REG_IND)"}
    store.put_company(key, out)
    return out


# ================================================================== 🇺🇸 SEC Form 4
CODES = {"P": "Open-market buy", "S": "Open-market sale", "A": "Grant / award", "M": "Option exercise", "F": "Tax withholding",
         "G": "Gift", "D": "Sold back to company", "C": "Conversion", "X": "Option exercise", "J": "Other", "W": "Inheritance"}


def _t(el, path: str) -> Optional[str]:
    x = el.find(path)
    if x is None:
        return None
    v = x.find("value")
    return ((v.text if v is not None else x.text) or "").strip() or None


def parse_form4(xml: str, url: str = "") -> list[dict]:
    root = ET.fromstring(re.sub(r'\sxmlns="[^"]+"', "", xml, count=1))
    owners = root.findall("reportingOwner")
    names, roles = [], []
    for o in owners:
        names.append(_t(o, "reportingOwnerId/rptOwnerName") or "")
        rel = o.find("reportingOwnerRelationship")
        r = []
        if rel is not None:
            if (_t(rel, "isDirector") or "") in ("1", "true"):
                r.append("Director")
            if (_t(rel, "isOfficer") or "") in ("1", "true"):
                r.append(_t(rel, "officerTitle") or "Officer")
            if (_t(rel, "isTenPercentOwner") or "") in ("1", "true"):
                r.append("10% owner")
        roles.append(", ".join(r) or "Insider")
    out = []
    for tx in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        code = _t(tx, "transactionCoding/transactionCode") or ""
        sh, px = _f(_t(tx, "transactionAmounts/transactionShares")), _f(_t(tx, "transactionAmounts/transactionPricePerShare"))
        ad = _t(tx, "transactionAmounts/transactionAcquiredDisposedCode") or ""
        out.append({"date": (_t(tx, "transactionDate") or "")[:10], "person": " / ".join(n for n in names if n), "role": roles[0] if roles else "Insider",
                    "code": code, "type": CODES.get(code, code or "Other"), "side": "BUY" if code == "P" else "SELL" if code == "S" else ("ACQ" if ad == "A" else "DISP"),
                    "market": code in ("P", "S"), "qty": sh, "price": px, "value": round(sh * px / 1e6, 3) if sh and px else None,   # $ M
                    "owned_after": _f(_t(tx, "postTransactionAmounts/sharesOwnedFollowingTransaction")), "url": url})
    return out


def insiders_us(sym: str, days: int = 180, max_filings: int = 30) -> dict:
    key = f"FORM4::{sym}"
    hit = store.get_company(key)
    if hit and time.time() - hit[0] < 3600 and sessions.fresh("US", hit[0]):
        return hit[1]
    info = us.lookup(sym)
    if not info:
        raise FlowError("Not found on SEC EDGAR")
    if config.DEMO:
        rows = _demo_form4(sym)
    else:
        subs = us._get_json(us.SUBS_URL.format(cik=info["cik"]))
        rec = (subs.get("filings") or {}).get("recent") or {}
        since = (_today() - timedelta(days=days)).isoformat()
        rows, n = [], 0
        for i, form in enumerate(rec.get("form") or []):
            if form != "4" or (rec["filingDate"][i] or "") < since:
                continue
            acc, doc = rec["accessionNumber"][i].replace("-", ""), rec["primaryDocument"][i].split("/")[-1]
            url = f"https://www.sec.gov/Archives/edgar/data/{info['cik']}/{acc}/{doc}"
            try:
                rows += parse_form4(us.get_text(url), url)
            except (ET.ParseError, us.USFetchError):
                pass
            n += 1
            if n >= max_filings:
                break
    rows = [r for r in rows if r["date"]]
    rows.sort(key=lambda r: r["date"], reverse=True)
    out = {"symbol": sym, "rows": rows, "summary": summarise(rows), "source": "SEC EDGAR Form 4 filings"}
    store.put_company(key, out)
    return out


def insiders_us_many(symbols: list[str]) -> dict:
    rows, errs = [], {}
    for sym in symbols[:25]:
        try:
            d = insiders_us(sym)
            name = (us.lookup(sym) or {}).get("name", sym)
            rows += [{**r, "symbol": sym, "name": name} for r in d["rows"]]
        except Exception as e:  # noqa: BLE001
            errs[sym] = str(e)
    rows.sort(key=lambda r: r["date"], reverse=True)
    return {"rows": rows, "errors": errs, "source": "SEC EDGAR Form 4 filings"}


# ================================================================== per-stock bundle
def for_stock(sym: str) -> dict:
    out: dict = {"symbol": sym, "errors": {}}
    if sym.startswith("US:"):
        try:
            out["insiders"] = insiders_us(sym)
        except Exception as e:  # noqa: BLE001
            out["errors"]["insiders"] = str(e)
        return out
    for k, fn in (("surveillance", lambda: surveillance()["flags"].get(sym, [])), ("delivery", lambda: delivery_for(sym)),
                  ("deals", lambda: deals_for(sym) if config.DEMO else (deals(), deals_for(sym))[1]),
                  ("insiders", lambda: (lambda rs: {"rows": rs, "summary": summarise(rs)})(insiders_in(90, sym)["rows"]))):
        try:
            out[k] = fn()
        except Exception as e:  # noqa: BLE001 - one source down must not hide the rest
            out["errors"][k] = str(e)
    return out


# ================================================================== demo data (same raw formats as the live files)
def _demo_syms() -> list[dict]:
    from . import movers
    return movers._universe("IN")


def _demo_bhav(d: date) -> dict:
    if d.weekday() >= 5:
        return {}
    head = "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER"
    lines = [head]
    for i, u in enumerate(_demo_syms()):
        rnd = random.Random(f"{u['symbol']}{d}")
        base = 200 + i * 37
        prev = round(base * (1 + rnd.uniform(-0.03, 0.03)), 2)
        close = round(prev * (1 + rnd.uniform(-0.04, 0.045)), 2)
        qty = int(rnd.uniform(2e5, 4e6) * (3 if (i % 7 == 0 and d >= _today() - timedelta(days=3)) else 1))
        dp = round(rnd.uniform(25, 70) + (20 if i % 7 == 0 else 0), 2)
        lines.append(f"{u['symbol']}, EQ, {d.strftime('%d-%b-%Y')}, {prev}, {prev}, {max(prev, close) * 1.01:.2f}, {min(prev, close) * 0.99:.2f}, "
                     f"{close}, {close}, {(prev + close) / 2:.2f}, {qty}, {qty * close / 1e5:.2f}, {qty // 300}, {int(qty * dp / 100)}, {dp}")
    lines.append(f"SOMEBOND, N1, {d.strftime('%d-%b-%Y')}, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 10, 0.1, 1, -, -")
    return parse_bhav("\n".join(lines))


def _demo_deals(kind: str, d=None) -> str:
    d = d or sessions.expected("IN")
    rnd = random.Random(kind + d.isoformat())
    lines = ["Date,Symbol,Security Name,Client Name,Buy/Sell,Quantity Traded,Trade Price / Wght. Avg. Price,Remarks"]
    clients = ["GOLDMAN SACHS (SINGAPORE) PTE", "SBI MUTUAL FUND", "SOCIETE GENERALE", "HDFC MUTUAL FUND", "GRAVITON RESEARCH CAPITAL LLP", "PROMOTER HOLDINGS LLP"]
    for u in rnd.sample(_demo_syms(), 6 if kind == "bulk" else 3):
        lines.append(f"{d.strftime('%d-%b-%Y')},{u['symbol']},{u['name']},{rnd.choice(clients)},{rnd.choice(['BUY', 'SELL'])},"
                     f"{rnd.randint(2, 40) * 100000},{rnd.uniform(150, 2500):.2f},-")
    return "\n".join(lines)


def _demo_pit(start: date, end: date) -> dict:
    rnd = random.Random(f"pit{end}")
    data = []
    for u in rnd.sample(_demo_syms(), 10) + [_demo_syms()[0]]:
        cat = rnd.choice(["Promoters", "Promoter Group", "Director", "Key Managerial Personnel", "Employees/Designated Employees"])
        typ = rnd.choice(["Buy", "Buy", "Sell", "Pledge Creation"])
        qty = rnd.randint(1, 50) * 10000
        px = rnd.uniform(150, 2500)
        d = end - timedelta(days=rnd.randint(0, (end - start).days))
        data.append({"symbol": u["symbol"], "company": u["name"], "acqName": rnd.choice(["Rakesh Kumar", "ABC Family Trust", "Sunita Rao", "XYZ Holdings Pvt Ltd"]),
                     "personCategory": cat, "secType": "Equity Shares", "secAcq": str(qty), "secVal": f"{qty * px:.0f}", "tdpTransactionType": typ,
                     "acqMode": "Market Purchase" if typ == "Buy" else "Market Sale" if typ == "Sell" else "-", "acqfromDt": d.strftime("%d-%b-%Y"),
                     "acqtoDt": d.strftime("%d-%b-%Y"), "intimDt": (d + timedelta(days=2)).strftime("%d-%b-%Y %H:%M"),
                     "befAcqSharesPer": "51.20", "afterAcqSharesPer": "51.35"})
    data.append({"symbol": "BONDCO", "company": "x", "secType": "Debentures", "secAcq": "1", "secVal": "1", "tdpTransactionType": "Buy", "acqfromDt": end.strftime("%d-%b-%Y")})
    return {"acqNameList": [], "data": data}


def _demo_reg_ind() -> str:
    head = ("ScripCode,Symbol,NSE Exclusive,Status,Series,GSM,Long_Term_Additional_Surveillance_Measure (Long Term ASM),Unsolicited_SMS,"
            "Insolvency_Resolution_Process(IRP),Short_Term_Additional_Surveillance_Measure (Short Term ASM),Default,ICA,Filler4,Filler5,Pledge,"
            "Add-on_PB,Total Pledge,Social Media Platforms,ESM,Loss making,The Overall encumbered share in the scrip is more than 50 Percent,"
            "Under BZ/SZ Series,Company has failed to pay Annual listing fee,Filler12,Derivative contracts in the scrip to be moved out of F and O,"
            "Filler13,Filler14,Filler15,Filler16")
    base = ["100"] * 24
    rows = [head]
    for i, u in enumerate(_demo_syms()[:8]):
        v = list(base)
        if i == 3:
            v[0] = "2"        # GSM stage 2
        if i == 5:
            v[1] = "1"; v[14] = "0"   # LT ASM 1, loss making
        if i == 7:
            v[9] = "1"        # pledge
        rows.append(",".join([str(1000 + i), u["symbol"], "N", "A", "EQ"] + v))
    return "\n".join(rows)


def _demo_form4(sym: str) -> list[dict]:
    rnd = random.Random("f4" + sym)
    xmls = []
    for k in range(6):
        d = _today() - timedelta(days=rnd.randint(2, 150))
        code = rnd.choice(["P", "S", "S", "A", "M", "F", "P"])
        xmls.append(f"""<?xml version="1.0"?><ownershipDocument><issuer><issuerTradingSymbol>{sym[3:]}</issuerTradingSymbol></issuer>
<reportingOwner><reportingOwnerId><rptOwnerName>{rnd.choice(['Doe Jane', 'Smith John', 'Lee Ann'])}</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isDirector>{rnd.choice(['0', '1'])}</isDirector><isOfficer>1</isOfficer><officerTitle>{rnd.choice(['CEO', 'CFO', 'EVP Sales'])}</officerTitle></reportingOwnerRelationship></reportingOwner>
<nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>{d.isoformat()}</value></transactionDate>
<transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>{rnd.randint(1, 80) * 500}</value></transactionShares><transactionPricePerShare><value>{rnd.uniform(120, 220):.2f}</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>{'A' if code in 'PAM' else 'D'}</value></transactionAcquiredDisposedCode></transactionAmounts>
<postTransactionAmounts><sharesOwnedFollowingTransaction><value>{rnd.randint(50, 900) * 1000}</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
</nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>""")
    rows = []
    for x in xmls:
        rows += parse_form4(x, "https://www.sec.gov/")
    return rows
