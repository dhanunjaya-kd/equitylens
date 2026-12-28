"""Home page 'Today' strip: what matters today, from data the app already keeps (nothing new is downloaded here
except the day's results calendar, which is cached). Each part is independent: one failing leaves the rest."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

from . import calendars, store

IST = calendars.IST


def _premarket(day: str) -> Optional[dict]:
    hit = store.get_company(f"PREMARKET::CALL::IN::{day}")
    if not hit:
        return None
    c = hit[1]
    return {"day": day, "call": c.get("call"), "label": c.get("label"), "built": c.get("built"),
            "is_latest": False, "outcome": c.get("outcome")}


def _latest_premarket() -> Optional[dict]:
    keys = sorted(store.keys_like("PREMARKET::CALL::IN::%"), reverse=True)
    if not keys:
        return None
    hit = store.get_company(keys[0])
    if not hit:
        return None
    c = hit[1]
    track = store.get_company("PREMARKET::TRACK::IN")
    acc = None
    if track and isinstance(track[1], dict):
        acc = (track[1].get("all") or {}).get("gap_accuracy") or (track[1].get("second_half") or {}).get("gap_accuracy")
    return {"day": c.get("day") or keys[0].split("::")[-1], "call": c.get("call"), "label": c.get("label"),
            "built": c.get("built"), "is_latest": True, "outcome": c.get("outcome"), "accuracy": acc}


def _sector_pulse(market: str) -> Optional[dict]:
    """Top gaining and lagging sectors from cached Market Movers data."""
    from . import movers
    hit = store.get_company(movers._key(market))
    rows = (hit[1].get("rows") if hit else None) or []
    if not rows:
        return None
    secs = movers._sectors(rows, "1D") if hasattr(movers, "_sectors") else []
    if not secs:
        return None
    best = secs[0]
    worst = secs[-1]
    return {"best": {"sector": best.get("sector"), "ret": best.get("avg")},
            "worst": {"sector": worst.get("sector"), "ret": worst.get("avg")},
            "count": len(secs)}


def _entry_flips(market: str, mine: set) -> list[dict]:
    """Recent entry-decision flips (Avoid <-> Enter), prioritizing watchlist stocks."""
    hit = store.get_company("DRIFT::HISTORY")
    if not hit or not isinstance(hit[1], dict):
        return []
    out = []
    for sym, d in hit[1].items():
        if d.get("market", "IN") != market:
            continue
        if d.get("entry") and d.get("prev_entry") and d["entry"] != d["prev_entry"]:
            out.append({"symbol": sym, "name": d.get("name") or sym, "from": d["prev_entry"],
                        "to": d["entry"], "at": d.get("entry_at"), "mine": sym in mine})
    out.sort(key=lambda x: (not x["mine"], -(x.get("at") or 0)))
    return out[:8]


def _fiidii() -> Optional[dict]:
    from . import config, fiidii
    history = ((store.get_company("FIIDII::CASH") or (0, {}))[1] if config.DEMO else fiidii.cash_history())
    if not history:
        return None
    d = max(history)
    row = history[d]
    return {"date": d, "fii": (row.get("fii") or {}).get("net"), "dii": (row.get("dii") or {}).get("net")}


def _ipos(today: str) -> Optional[dict]:
    cur, up = store.get_company("IPO::current::v2"), store.get_company("IPO::upcoming::v2")
    if not cur and not up:
        return None
    items = (cur[1].get("items") if cur else []) or []
    ups = (up[1].get("items") if up else []) or []
    return {"open": len(items), "open_main": sum(1 for x in items if not x.get("sme")),
            "closing_today": [{"symbol": x["symbol"], "company": x["company"], "times": x.get("times"), "sme": x.get("sme")}
                              for x in items if x.get("end") == today],
            "opening_next": [{"symbol": x["symbol"], "company": x["company"], "start": x["start"], "sme": x.get("sme")}
                             for x in sorted(ups, key=lambda x: x.get("start") or "9") if x.get("start") and x["start"] > today][:3]}


def _breadth(market: str) -> Optional[dict]:
    """Advances / declines today across the market list the app keeps (Market Movers data)."""
    from . import movers
    hit = store.get_company(movers._key(market))
    rows = (hit[1].get("rows") if hit else None) or []
    day = max((r.get("date") or "" for r in rows), default="")
    rows = [r for r in rows if r.get("date") == day and (r.get("ret") or {}).get("1D") is not None]
    if not rows:
        return None
    m = movers._mood(rows, "1D")
    if not m:
        return None
    return {"advances": m["advances"], "declines": m["declines"], "unchanged": m["unchanged"], "above200": m["above200"],
            "new_highs": m["new_highs"], "new_lows": m["new_lows"], "label": m["label"], "tone": m["tone"],
            "session": day, "count": len(rows)}


def _results(today, mine: set) -> Optional[dict]:
    got = calendars.earnings("IN", today, 1)
    rows = [r for r in got["rows"] if r.get("type") == "Results"]
    return {"count": len(rows), "mine": [r["symbol"] for r in rows if r["symbol"] in mine],
            "top": [{"symbol": r["symbol"], "name": r.get("name")} for r in rows[:5]]}


# ------------------------------------------------------------------ US parts (saved data only, except the cached earnings day)
def _us_results(day, mine: set) -> Optional[dict]:
    got = calendars.earnings("US", day, 1)
    rows = got["rows"]
    idx = [r for r in rows if r.get("in_index")]
    pick = sorted(idx or rows, key=lambda r: -(r.get("market_cap") or 0))
    return {"day": day.isoformat(), "count": len(rows), "sp500": len(idx), "mine": [r["symbol"] for r in rows if r["symbol"] in mine],
            "before": sum(1 for r in idx if r.get("timing") == "BMO"), "after": sum(1 for r in idx if r.get("timing") == "AMC"),
            "top": [{"symbol": r["symbol"], "name": r.get("name"), "timing": r.get("timing")} for r in pick[:4]]}


def _us_ipos(day: str) -> Optional[dict]:
    """From the Nasdaq IPO calendar months the IPO page saved (IPO::US::YYYY-MM)."""
    from . import ipo
    up, priced, seen = [], [], set()
    for mon in ipo._us_months(date.fromisoformat(day)):
        hit = store.get_company(f"IPO::US::{mon}")
        for k, rows in ((hit[1].get("items") if hit else None) or {}).items():
            for x in rows:
                key = (k, x.get("deal") or x.get("company"))
                if key in seen:
                    continue
                seen.add(key)
                if k == "upcoming" and x.get("expected") and x["expected"] >= day:
                    up.append(x)
                elif k == "priced" and x.get("priced") and x["priced"] <= day:
                    priced.append(x)
    if not seen:
        return None
    up.sort(key=lambda x: x["expected"])
    priced.sort(key=lambda x: x["priced"], reverse=True)
    wk = (date.fromisoformat(day) + timedelta(days=7)).isoformat()
    return {"this_week": sum(1 for x in up if x["expected"] <= wk), "upcoming": len(up),
            "next": [{"symbol": x.get("symbol"), "company": x["company"], "expected": x["expected"], "value_m": x.get("value_m")} for x in up[:2]],
            "last": [{"symbol": x.get("symbol"), "company": x["company"], "priced": x["priced"], "price": x.get("final_price")} for x in priced[:1]]}


def _us_bigmoney() -> Optional[dict]:
    """Latest CFTC week saved (no download here): asset managers' and hedge funds' net in S&P 500 futures."""
    from . import fiidii
    rows = [w for w in fiidii.cot_history() if (w.get("13874A") or {}).get("oi")]
    if not rows:
        return None
    def net(w, g):
        m = w["13874A"]
        return round(100 * (m[g]["long"] - m[g]["short"]) / m["oi"], 1)
    last, prev = rows[-1], (rows[-2] if len(rows) > 1 else None)
    return {"date": last.get("date") or last["tuesday"],
            **{g: {"net_pct": net(last, g), "change": round(net(last, g) - net(prev, g), 1) if prev else None} for g in ("asset_mgr", "lev_funds")}}


def get(market: str = "IN", symbols: str = "") -> dict:
    from . import news
    now = datetime.now(IST)
    day = now.date()
    mine = {s.strip().upper() for s in (symbols or "").split(",") if s.strip()}
    out = {"market": market, "now": now.isoformat(timespec="minutes"), "errors": {}}
    parts = {"breaking": lambda: news.breaking_now(market)[:2], "breadth": lambda: _breadth(market),
             "sectors": lambda: _sector_pulse(market), "flips": lambda: _entry_flips(market, mine)}
    if market == "IN":
        parts.update(premarket=lambda: _premarket(day.isoformat()) or _latest_premarket(), fiidii=_fiidii,
                     ipo=lambda: _ipos(day.isoformat()), results=lambda: _results(day, mine))
    elif market == "US":
        et = calendars.us_eastern_now()
        out["us_now"] = et.isoformat(timespec="minutes")
        parts.update(results=lambda: _us_results(et.date(), mine), ipo=lambda: _us_ipos(et.date().isoformat()), bigmoney=_us_bigmoney)
    for k, f in parts.items():
        try:
            out[k] = f()
        except Exception as e:  # noqa: BLE001 - one part failing leaves the rest
            out[k] = None
            out["errors"][k] = str(e)[:120]
    return out
