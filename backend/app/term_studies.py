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
    for p in a["now"]:
        typ = p.get("type")
        pats.append({k: p.get(k) for k in ("type", "dir", "tf", "formed", "start", "why", "level", "target", "stop", "rr",
                                             "status", "close", "pct_from_level", "broke", "bars_ago", "confirmed") if p.get(k) is not None}
                    | {"name": patterns.NAMES.get(typ, typ), "rule": patterns.RULES.get(typ), "bias": patterns.BIAS.get(typ)})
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
