"""Gold, silver and crude cards for Funds & Bonds.

  prices      front-month futures on Yahoo Finance: gold and silver (COMEX, US$ per troy ounce), Brent and WTI crude
              (US$ per barrel); USD/INR from Yahoo too. Same daily series the Pre-Market page uses (kept 20 minutes).
  india       gold and silver: the IBJA benchmark (ibjarates.com), India's own rate incl. import duty, before 3% GST.
  in rupees   international price x USD/INR on the same day:
                gold   ₹ per 10 g = $/oz x USDINR / 31.1035 x 10
                silver ₹ per kg   = $/oz x USDINR / 31.1035 x 1000
                crude  ₹ per barrel = $/bbl x USDINR
              This is the world price in rupees, BEFORE Indian import duty and GST, so a jeweller's or MCX price is higher.
  funds       how many Direct-Growth gold / silver funds AMFI prices today (ETFs and fund-of-funds), with links.
"""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Optional

from .. import premarket as PM
from . import data as D
from . import metrics as M
from .sourcecheck import is_direct_growth

OZ = 31.1034768
ITEMS = [
    {"id": "gold", "sym": "GC=F", "name": "Gold", "usd_unit": "$/oz", "inr_unit": "₹ per 10 g", "inr": lambda p, fx: p * fx / OZ * 10,
     "about": "Rises when people want safety or the rupee weakens. Gold ETFs and gold fund-of-funds track it in rupees."},
    {"id": "silver", "sym": "SI=F", "name": "Silver", "usd_unit": "$/oz", "inr_unit": "₹ per kg", "inr": lambda p, fx: p * fx / OZ * 1000,
     "about": "Half safe-haven, half industrial metal (solar panels, electronics), so it swings more than gold."},
    {"id": "brent", "sym": "BZ=F", "name": "Brent crude", "usd_unit": "$/bbl", "inr_unit": "₹ per barrel", "inr": lambda p, fx: p * fx,
     "about": "India imports most of its oil: dearer crude hurts oil marketers, paints, airlines and the rupee; helps ONGC and Oil India."},
    {"id": "wti", "sym": "CL=F", "name": "WTI crude", "usd_unit": "$/bbl", "inr_unit": "₹ per barrel", "inr": lambda p, fx: p * fx,
     "about": "The US benchmark; usually a few dollars below Brent."},
]
FUND_PAT = {"gold": re.compile(r"\bgold\b", re.I), "silver": re.compile(r"\bsilver\b", re.I)}


def _series(bars: list[dict]) -> list[tuple[str, float]]:
    return [(b["t"], float(b["c"])) for b in bars if b.get("c")]


def _chg(s: list, years: float) -> Optional[float]:
    if not s:
        return None
    back = M.years_back(s[-1][0], years)
    v0 = M.value_on_or_before(s, back)
    if not v0 or (M._d(back) - M._d(v0[0])).days > 10:
        return None
    return round((s[-1][1] / v0[1] - 1) * 100, 2)


def funds_for(kind: str) -> list[dict]:
    pat = FUND_PAT.get(kind)
    if not pat:
        return []
    rows = D.master()["rows"]
    recent = (D._today() - timedelta(days=15)).isoformat()
    return [{"code": r["code"], "name": r["name"], "category": r.get("category")} for r in rows
            if pat.search(r["name"]) and is_direct_growth(r) and r["date"] >= recent and not re.search(r"\b(multi|asset allocation)\b", r["name"], re.I)]


def rupee_series(it: dict, prices: list, fx: list) -> list:
    rup = []
    for d_, p in prices:
        f = M.value_on_or_before(fx, d_) if fx else None
        if f and (M._d(d_) - M._d(f[0])).days <= 5:
            rup.append((d_, it["inr"](p, f[1])))
    return rup


def card(it: dict, fx: list) -> dict:
    try:
        s = _series(PM.daily(it["sym"]))
    except Exception as e:  # noqa: BLE001
        return {"id": it["id"], "name": it["name"], "error": f"Price did not load ({str(e)[:100]})"}
    if not s:
        return {"id": it["id"], "name": it["name"], "error": "No price data"}
    rup = rupee_series(it, s, fx)
    last, prev = s[-1], s[-2] if len(s) > 1 else None
    yr = [x for x in s if x[0] >= M.years_back(last[0], 1)]
    spark = M.sample(yr, 7)
    out = {"id": it["id"], "name": it["name"], "about": it["about"], "date": last[0], "usd": round(last[1], 2), "usd_unit": it["usd_unit"],
           "day": round((last[1] / prev[1] - 1) * 100, 2) if prev else None,
           "chg": {k: _chg(s, y) for k, y in (("1M", 1 / 12), ("1Y", 1), ("5Y", 5))},
           "high52": round(max(v for _, v in yr), 2) if yr else None, "low52": round(min(v for _, v in yr), 2) if yr else None,
           "spark": [{"d": d_, "v": round(v, 2)} for d_, v in spark]}
    if rup:
        out.update(inr=round(rup[-1][1], 0), inr_unit=it["inr_unit"], inr_date=rup[-1][0],
                   inr_chg={k: _chg(rup, y) for k, y in (("1M", 1 / 12), ("1Y", 1), ("5Y", 5))})
    if it["id"] in ("gold", "silver"):
        try:
            from . import ibja
            ind = ibja.card(it["id"], D._today().isoformat())
            if ind:
                out["india"] = ind
                if out.get("inr"):
                    out["india"]["gap_pct"] = round((ind["price"] / out["inr"] - 1) * 100, 1)
        except Exception:  # noqa: BLE001
            pass
    try:
        f = funds_for(it["id"])
    except Exception:  # noqa: BLE001
        f = []
    if f:
        out["funds"] = {"count": len(f), "sample": f[:4], "categories": sorted({x["category"] for x in f if x.get("category")})}
    return out


def cards() -> dict:
    try:
        fx = _series(PM.daily("INR=X"))
    except Exception:  # noqa: BLE001
        fx = []
    return {"cards": [card(it, fx) for it in ITEMS], "fx": {"rate": round(fx[-1][1], 2), "date": fx[-1][0]} if fx else None,
            "note": "Futures prices from Yahoo Finance; rupee figures are the world price × USD/INR, before Indian import duty and GST."}
