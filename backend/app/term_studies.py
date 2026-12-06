"""Terminal side panels that read one symbol's daily candles: candlestick patterns, chart patterns and gaps.

The same written rules as the Patterns page (patterns.py), run on this symbol's own 2 years of daily candles from the
terminal's chart feed, so they also work for indices and stocks outside the scan list. Each pattern carries this
symbol's own past record under the same rule (how often price moved the pattern's way 5 and 10 sessions later),
counted only when there were at least 3 past cases. Events: the results / dividend / board-meeting days EquityLens has
already saved from the exchange calendars for this symbol (no new request).
"""
from __future__ import annotations

import statistics
from datetime import datetime, timedelta, timezone
from typing import Optional

from . import patterns, store, terminal

IST = timezone(timedelta(hours=5, minutes=30))


def daily_bars(symbol: str) -> list[dict]:
    d = terminal.candles(symbol, "1D")
    off = d.get("offset") or 0
    out = []
    for b in d.get("bars") or []:
        if None in (b.get("o"), b.get("h"), b.get("l"), b.get("c")):
            continue
        day = datetime.fromtimestamp(b["t"] + off, tz=timezone.utc).date().isoformat()
        out.append({"t": day, "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b.get("v") or 0})
    return out


def _dated(p: dict, src: list[dict]) -> Optional[dict]:
    """The pattern's drawing (window-relative candle numbers) turned into dates on its own timeframe."""
    d = p.get("draw")
    if not isinstance(d, dict):
        return None
    t0 = d.get("t0")
    i0 = next((i for i, b in enumerate(src) if b["t"][:10] == t0), None)
    if i0 is None:
        return None
    at = lambda k: src[min(len(src) - 1, i0 + int(k))]["t"][:10]  # noqa: E731
    return {"lines": [{"t0": at(x[0]), "p0": x[1], "t1": at(x[2]), "p1": x[3], "name": x[4]} for x in d.get("lines") or []],
            "pivots": [{"t": at(x[0]), "p": x[1], "k": x[2]} for x in d.get("pivots") or []],
            "from": t0, "to": d.get("t1"),
            "days": [src[min(len(src) - 1, i0 + k)]["t"][:10] for k in range(len(d.get("bars") or []))],
            "fam": d.get("fam"), "roles": d.get("roles"), "height": d.get("height"), "ahead": d.get("ahead"),
            "end": d.get("end"), "brk": d.get("brk"),
            "lines_i": d.get("lines"), "pivots_i": d.get("pivots")}


def _record(events: list[dict], key: str, k: str) -> Optional[dict]:
    vals = [e[k] for e in events if e.get("type") == key and e.get(k) is not None]
    if len(vals) < 3:
        return None
    return {"n": len(vals), "worked": sum(1 for v in vals if v > 0), "median": round(statistics.median(vals), 2)}


def _gap_record(events: list[dict], d: str) -> Optional[dict]:
    ev = [e for e in events if e["dir"] == d and e.get("filled_20") is not None]
    if len(ev) < 3:
        return None
    return {"n": len(ev), "filled_5": sum(1 for e in ev if e.get("filled_5")), "filled_20": sum(1 for e in ev if e.get("filled_20"))}


def studies(symbol: str) -> dict:
    bars = daily_bars(symbol)
    if len(bars) < 60:
        return {"symbol": symbol, "ok": False, "why": f"only {len(bars)} daily candles; the rules need at least 60", "bars": len(bars)}
    a = patterns.analyse(bars)
    candles = [dict(c, rule=patterns.CANDLES[c["type"]][2], record5=_record(a["candle_events"], c["type"], "r5"),
                    record10=_record(a["candle_events"], c["type"], "r10")) for c in a["candles_now"]]
    pats = []
    wk = patterns.weekly(bars)
    for p in a["now"]:
        typ = p.get("type")
        drawn = _dated(p, bars if p.get("tf") != "W" else wk)
        pats.append({k: p.get(k) for k in ("type", "dir", "tf", "formed", "start", "why", "level", "target", "stop", "rr",
                                             "status", "close", "pct_from_level", "broke", "bars_ago", "confirmed") if p.get(k) is not None}
                    | {"name": patterns.NAMES.get(typ, typ), "rule": patterns.RULES.get(typ), "bias": patterns.BIAS.get(typ), "draw": drawn})
    gaps = a["gaps_now"]
    return {"symbol": symbol, "ok": True, "bars": len(bars), "from": bars[0]["t"], "to": bars[-1]["t"],
            "candles": candles, "patterns": pats, "gaps": gaps,
            "gap_record": {"up": _gap_record(a["gap_events"], "up"), "down": _gap_record(a["gap_events"], "down")},
            "breakout": a.get("brk"), "source": "daily candles from the terminal chart feed · rules as on the Patterns page"}


def events(symbol: str, today: Optional[str] = None) -> dict:
    sym = terminal.clean(symbol)
    today = today or datetime.now(IST).date().isoformat()
    since = (datetime.fromisoformat(today) - timedelta(days=45)).date().isoformat()
    rows = []
    mk = "US" if sym.startswith("US:") else "IN"
    for k in store.keys_like(f"CAL::{mk}::%"):
        hit = store.get_company(k)
        for r in (hit[1].get("rows") if hit and isinstance(hit[1], dict) else None) or []:
            if r.get("symbol") == sym and (r.get("date") or "") >= since:
                rows.append({kk: r.get(kk) for kk in ("date", "type", "purpose", "timing", "fiscal_quarter", "eps_estimate", "detail", "name") if r.get(kk) is not None})
    seen, out = set(), []
    for r in sorted(rows, key=lambda x: x.get("date") or ""):
        key = (r.get("date"), r.get("type"), r.get("purpose"))
        if key not in seen:
            seen.add(key)
            out.append(r)
    return {"symbol": sym, "today": today, "rows": out,
            "upcoming": [r for r in out if (r.get("date") or "") >= today], "past": [r for r in out if (r.get("date") or "") < today][::-1]}


# ------------------------------------------------------------------ levels from the next higher timeframe
# Chart 1m-4h -> the previous DAY; daily chart -> the previous WEEK; weekly chart -> the previous MONTH.
# Every number is arithmetic on the exchange's own high, low and close (floor-trader pivots and CPR are the standard
# published formulas); swing zones are prices where the higher timeframe turned at least 3 times, each with this
# symbol's own record of what price did on later visits. Nothing is estimated or fitted.
INTRADAY = ("1m", "3m", "5m", "15m", "30m", "1h", "4h")


def _by_month(bars: list[dict]) -> list[dict]:
    out: list[dict] = []
    for b in bars:
        k = b["t"][:7]
        if not out or out[-1]["t"][:7] != k:
            out.append({"t": b["t"][:10], "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b.get("v") or 0})
        else:
            m = out[-1]
            m["h"], m["l"], m["c"], m["v"] = max(m["h"], b["h"]), min(m["l"], b["l"]), b["c"], m["v"] + (b.get("v") or 0)
    return out


def pivots_of(h: float, l: float, c: float) -> dict:
    p = (h + l + c) / 3
    bc = (h + l) / 2
    tc = 2 * p - bc
    tc, bc = max(tc, bc), min(tc, bc)
    r = lambda v: round(v, 2)  # noqa: E731
    return {"P": r(p), "R1": r(2 * p - l), "S1": r(2 * p - h), "R2": r(p + (h - l)), "S2": r(p - (h - l)),
            "R3": r(h + 2 * (p - l)), "S3": r(l - 2 * (h - p)), "TC": r(tc), "BC": r(bc)}


def swing_zones(bars: list[dict], price: float, k: int = 2, min_touches: int = 3, keep: int = 4) -> list[dict]:
    """Zones where the bars turned (a high above / low below the k bars on each side) at least `min_touches` times,
    grouped when the turns lie within half an ATR(14). Each zone carries its touches, last touch and what price did
    on every later visit: held = within the next 3 bars price closed at least 1 ATR away on the side it came from;
    broke = it closed beyond the far edge."""
    n = len(bars)
    if n < 30:
        return []
    H, L, C = [b["h"] for b in bars], [b["l"] for b in bars], [b["c"] for b in bars]
    from . import patterns
    A = patterns.atr(H, L, C, 14)
    a_now = next((x for x in reversed(A) if x), None)
    if not a_now:
        return []
    turns = []
    for i in range(k, n - k):
        if all(H[i] > H[j] for j in range(i - k, i + k + 1) if j != i):
            turns.append((H[i], i, "high"))
        if all(L[i] < L[j] for j in range(i - k, i + k + 1) if j != i):
            turns.append((L[i], i, "low"))
    turns.sort()
    tol = a_now * 0.5
    groups, cur = [], []
    for t in turns:
        if cur and t[0] - cur[0][0] > tol:
            groups.append(cur)
            cur = []
        cur.append(t)
    if cur:
        groups.append(cur)
    zones = []
    for g in groups:
        if len(g) < min_touches:
            continue
        lo, hi = min(x[0] for x in g), max(x[0] for x in g)
        formed = sorted(x[1] for x in g)[1]                 # a zone exists once it has turned price twice
        visits = held = broke = 0
        i = formed + 1
        while i < n - 1:
            if L[i] <= hi and H[i] >= lo:                     # price came into the zone
                came_from_above = C[i - 1] > hi
                visits += 1
                end = min(n - 1, i + 3)
                a = A[i] or a_now
                if came_from_above:
                    if any(C[j] < lo for j in range(i, end + 1)):
                        broke += 1
                    elif any(C[j] >= hi + a for j in range(i, end + 1)):
                        held += 1
                else:
                    if any(C[j] > hi for j in range(i, end + 1)):
                        broke += 1
                    elif any(C[j] <= lo - a for j in range(i, end + 1)):
                        held += 1
                i = end + 1
            else:
                i += 1
        last = max(x[1] for x in g)
        zones.append({"low": round(lo, 2), "high": round(hi, 2), "mid": round((lo + hi) / 2, 2), "touches": len(g),
                      "highs": sum(1 for x in g if x[2] == "high"), "lows": sum(1 for x in g if x[2] == "low"),
                      "first": bars[min(x[1] for x in g)]["t"][:10],
                      "last": bars[last]["t"][:10], "visits": visits, "held": held, "broke": broke,
                      "side": "resistance" if lo > price else "support" if hi < price else "inside"})
    above = sorted([z for z in zones if z["side"] != "support"], key=lambda z: z["low"])[:keep]
    below = sorted([z for z in zones if z["side"] == "support"], key=lambda z: -z["high"])[:keep]
    return sorted(above + below, key=lambda z: -z["mid"])


def levels(symbol: str, frame: str, day: Optional[str] = None) -> dict:
    sym = terminal.clean(symbol)
    if frame in INTRADAY:
        src, unit = daily_bars(sym), "day"
        zsrc, zunit = src, "daily"
    elif frame == "1D":
        d = daily_bars(sym)
        src, unit = patterns_weekly(d), "week"
        zsrc, zunit = _weekly_long(sym) or src, "weekly"
    else:
        d = _weekly_long(sym)
        src, unit = _by_month(d), "month"
        zsrc, zunit = src, "monthly"
    if len(src) < 2:
        return {"symbol": sym, "ok": False, "why": "not enough history for these levels"}
    # the period on the chart now: the last one; the levels come from the one before it, unless the chart's
    # session (day) is newer than the last finished period
    last = src[-1]
    if unit == "day" and day and last["t"][:10] < day:
        prev = last
    else:
        prev = src[-2]
    h, l, c = prev["h"], prev["l"], prev["c"]
    price = src[-1]["c"]
    names = {"day": "Previous day", "week": "Previous week", "month": "Previous month"}
    return {"symbol": sym, "ok": True, "frame": frame, "from": unit, "period": prev["t"][:10],
            "label": names[unit], "prev": {"high": round(h, 2), "low": round(l, 2), "close": round(c, 2)},
            "pivots": pivots_of(h, l, c), "zones": swing_zones(zsrc[-400:], price), "zones_from": zunit,
            "price": round(price, 2),
            "how": {"pivots": "P = (H + L + C) / 3 · R1 = 2P − L · S1 = 2P − H · R2 = P + (H − L) · S2 = P − (H − L) · "
                              "R3 = H + 2(P − L) · S3 = L − 2(H − P)",
                    "cpr": "BC = (H + L) / 2 · TC = 2P − BC (the higher of the two is shown as TC)",
                    "zones": "prices where the " + zunit + " candles turned at least 3 times (within half an ATR); "
                             "held = price then closed 1 ATR away within 3 candles; broke = it closed beyond the zone"}}


def patterns_weekly(d: list[dict]) -> list[dict]:
    return patterns.weekly(d)


def _weekly_long(sym: str) -> list[dict]:
    try:
        w = terminal.candles(sym, "1W")
    except Exception:  # noqa: BLE001
        return []
    off = w.get("offset") or 0
    return [{"t": datetime.fromtimestamp(b["t"] + off, tz=timezone.utc).date().isoformat(), "o": b["o"], "h": b["h"], "l": b["l"],
             "c": b["c"], "v": b.get("v") or 0} for b in w.get("bars") or [] if None not in (b.get("o"), b.get("h"), b.get("l"), b.get("c"))]
