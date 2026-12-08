"""My Funds → tax view: capital gains worked out from the CAS's own transactions, first-in-first-out (as the tax rules require).

Rules used (Income-tax Act 2025 from 1 Apr 2026; rates unchanged by Budget 2025 and Budget 2026):
  equity-oriented funds   long-term if held more than 12 months; LTCG 12.5% above Rs 1.25 lakh a financial year; STCG 20%
                          units bought before 1 Feb 2018: cost = higher of actual cost and (lower of NAV on 31 Jan 2018 and sale value)
  debt funds (bought from 1 Apr 2023)  every gain taxed at your slab rate, whatever the holding period
  other funds (gold, international, fund-of-funds…)  long-term if held more than 24 months, 12.5%; otherwise slab rate
Tax in rupees is shown only for equity-oriented funds (the slab rate is yours, not known here). Cess and surcharge are not added.
A fund whose class cannot be settled from its SEBI category (balanced advantage, multi-asset…) is marked "check".
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional

from . import data as D

EQ_LIMIT = 125000.0
GF_DATE = date(2018, 1, 31)
ADD = ("PURCHASE", "PURCHASE_SIP", "SWITCH_IN", "SWITCH_IN_MERGER", "DIVIDEND_REINVEST")
OUT = ("REDEMPTION", "SWITCH_OUT", "SWITCH_OUT_MERGER")


def _d(s: str) -> date:
    return datetime.strptime(s[:10], "%Y-%m-%d").date()


def add_months(d: date, m: int) -> date:
    y, mo = divmod(d.month - 1 + m, 12)
    y += d.year
    mo += 1
    for day_ in (d.day, 30, 29, 28):
        try:
            return date(y, mo, day_)
        except ValueError:
            continue
    return date(y, mo, 28)


def fy_start(today: date) -> date:
    return date(today.year if today.month >= 4 else today.year - 1, 4, 1)


def tax_class(category: Optional[str], name: str) -> tuple[str, str]:
    """('equity'|'debt'|'other'|'check', reason)."""
    c, n = (category or "").lower(), (name or "").lower()
    if c.startswith("equity scheme") or "elss" in c:
        return "equity", "Equity scheme (SEBI category)"
    if "arbitrage" in c or "aggressive hybrid" in c or "equity savings" in c:
        return "equity", "Hybrid that keeps 65%+ in Indian shares by its category rule"
    if c.startswith("debt scheme") or "conservative hybrid" in c:
        return "debt", "Debt scheme (SEBI category)"
    if c.startswith("hybrid scheme"):
        return "check", "Hybrid: the tax class depends on how much it keeps in Indian shares — check the fund's own tax note"
    if "index" in c or "etf" in c or "other scheme" in c:
        if re.search(r"gold|silver|international|global|us |nasdaq|s&p|overseas|world|feeder|fund of fund|fof", n):
            return "other", "Gold, silver, international or fund-of-funds"
        if re.search(r"gilt|g-sec|gsec|sdl|bond|psu|crisil|t-bill|liquid|debt|target maturity|money market|bharat bond", n):
            return "debt", "Index fund or ETF that holds bonds"
        if re.search(r"nifty|sensex|bse|midcap|smallcap|largecap|next 50|bank|it |pharma|equal weight|momentum|quality|value|alpha", n):
            return "equity", "Index fund or ETF on an Indian share index"
    return "check", "Tax class not clear from the category — check the fund's own tax note"


def build_lots(tx: list[dict]) -> tuple[list[dict], list[dict], Optional[str]]:
    """Purchase lots still held, and each sale's matched lots. Returns (lots, sales, problem)."""
    lots: list[dict] = []
    sales: list[dict] = []
    for t in sorted(tx, key=lambda x: (x["d"], 0 if x["t"] in ADD else 1)):
        k, u, a = t["t"], t.get("u"), t.get("a")
        if k in ADD and u and u > 0:
            lots.append({"d": t["d"], "u": u, "cost": abs(a or 0)})
        elif k in ("STAMP_DUTY_TAX",) and a and lots:
            lots[-1]["cost"] += abs(a)
        elif k == "REVERSAL" and u and u < 0:
            need = -u
            for lot in reversed(lots):
                take = min(need, lot["u"])
                if take <= 0:
                    continue
                lot["cost"] -= lot["cost"] * take / lot["u"]
                lot["u"] -= take
                need -= take
                if need <= 1e-6:
                    break
            lots = [x for x in lots if x["u"] > 1e-6]
        elif k in OUT and u:
            need, price = abs(u), (abs(a) / abs(u) if a else None)
            parts = []
            while need > 1e-6 and lots:
                lot = lots[0]
                take = min(need, lot["u"])
                c = lot["cost"] * take / lot["u"]
                parts.append({"d": lot["d"], "u": take, "cost": c})
                lot["cost"] -= c
                lot["u"] -= take
                need -= take
                if lot["u"] <= 1e-6:
                    lots.pop(0)
            if need > 1e-3:
                return lots, sales, "a sale is larger than the purchases before it (the statement may not start at the first purchase)"
            sales.append({"d": t["d"], "price": price, "parts": parts})
        elif u and u > 0 and k not in ADD:
            lots.append({"d": t["d"], "u": u, "cost": 0.0})            # bonus / segregated units: no cost
    return lots, sales, None


def _gf_nav(code: Optional[str]) -> Optional[float]:
    if not code:
        return None
    try:
        nav = D.nav_history(code)
    except Exception:  # noqa: BLE001
        return None
    best = None
    for d_, v in nav:
        if d_ <= GF_DATE.isoformat():
            best = v
        else:
            break
    return best


def _gain(cls: str, buy: str, sell: date, units: float, cost: float, price: float, gf: Optional[float]) -> tuple[float, bool]:
    bd = _d(buy)
    if cls == "equity" and bd <= GF_DATE and gf:
        fmv = min(gf * units, price * units)
        cost = max(cost, fmv)
    months = 12 if cls in ("equity", "check") else 24
    long = cls != "debt" and sell > add_months(bd, months)
    return price * units - cost, long


def scheme_tax(f: dict, sc: dict, today: date) -> dict:
    cls, why = tax_class(f.get("category"), f.get("name") or "")
    out = {"name": f["name"], "code": f.get("code"), "class": cls, "class_why": why}
    if not sc["tx"]:
        return {**out, "skip": "the statement has no transactions for this fund"}
    if (sc.get("open") or 0) > 0.001:
        return {**out, "skip": "the statement starts after your first purchase (opening balance), so the buy dates of those units are not known — ask CAMS for a statement 'since inception'"}
    lots, sales, problem = build_lots(sc["tx"])
    if problem:
        return {**out, "skip": problem}
    held = sum(x["u"] for x in lots)
    if abs(held - (sc.get("units") or 0)) > 0.01:
        return {**out, "skip": f"the purchases and sales add up to {held:.3f} units but the statement shows {sc.get('units') or 0:.3f}"}
    gf = _gf_nav(f.get("code")) if any(_d(x["d"]) <= GF_DATE for x in lots) or any(_d(p["d"]) <= GF_DATE for s in sales for p in s["parts"]) else None
    nav = f["nav"]
    fy0 = fy_start(today)
    real = {"st": 0.0, "lt": 0.0}
    for s in sales:
        if _d(s["d"]) < fy0 or s["price"] is None:
            continue
        for p in s["parts"]:
            g, lg = _gain(cls, p["d"], _d(s["d"]), p["u"], p["cost"], s["price"], gf)
            real["lt" if lg else "st"] += g
    un = {"st": 0.0, "lt": 0.0, "lt_units": 0.0, "st_units": 0.0}
    lot_rows = []
    nxt = None
    months = 24 if cls == "other" else 12
    for x in lots:
        g, lg = _gain(cls, x["d"], today, x["u"], x["cost"], nav, gf)
        un["lt" if lg else "st"] += g
        un["lt_units" if lg else "st_units"] += x["u"]
        turns = add_months(_d(x["d"]), months)
        if cls != "debt" and not lg and (nxt is None or turns < nxt["date_d"]):
            nxt = {"date_d": turns, "units": x["u"], "gain": g}
        lot_rows.append({"d": x["d"], "units": round(x["u"], 3), "cost": round(x["cost"], 2), "gain": round(g, 2), "long": lg,
                         "lock_until": add_months(_d(x["d"]), 36).isoformat() if "elss" in (f.get("category") or "").lower() else None})
    if nxt:
        nxt = {"date": (nxt["date_d"]).isoformat(), "units": round(nxt["units"], 3), "gain": round(nxt["gain"], 2)}
    locked = sum(x["units"] for x in lot_rows if x["lock_until"] and x["lock_until"] > today.isoformat())
    return {**out, "realised": {k: round(v, 2) for k, v in real.items()}, "unrealised": {k: round(v, 2) for k, v in un.items()},
            "next_long": nxt, "locked_units": round(locked, 3) if locked else 0, "lots": lot_rows, "n_lots": len(lot_rows),
            "grandfathered": bool(gf)}


def harvest(t: dict, nav: float, room: float, today: date) -> Optional[dict]:
    """Oldest-first sale of long-term units whose total gain stays within `room` (equity only). Units bought back the same
    day keep the holding but reset the cost, which is how the yearly Rs 1.25 lakh limit is used."""
    if t.get("class") != "equity" or room <= 0 or t.get("skip"):
        return None
    sell_u = gain = 0.0
    for x in t["lots"]:
        if not x["long"] or (x["lock_until"] and x["lock_until"] > today.isoformat()):
            break
        if x["gain"] <= 0:
            sell_u += x["units"]
            continue
        if gain + x["gain"] <= room:
            sell_u += x["units"]
            gain += x["gain"]
        else:
            per = x["gain"] / x["units"]
            u = (room - gain) / per
            sell_u += u
            gain += u * per
            break
    if sell_u <= 0 or gain <= 0:
        return None
    return {"units": round(sell_u, 3), "amount": round(sell_u * nav, 2), "gain": round(gain, 2)}


def tax_view(funds: list[dict], schemes: list[dict], today: Optional[date] = None) -> dict:
    today = today or date.today()
    by_name = {s["name"]: s for s in schemes}
    rows = []
    for f in funds:
        sc = by_name.get(f["cas_name"])
        if sc:
            r = scheme_tax(f, sc, today)
            if (sc.get("units") or 0) <= 0.001 and not (r.get("realised") and (r["realised"]["lt"] or r["realised"]["st"])):
                continue                                      # sold before this year: nothing to show
            rows.append(r)
    eq = [r for r in rows if r["class"] == "equity" and not r.get("skip")]
    eq_lt_real = sum(r["realised"]["lt"] for r in eq)          # net of long-term losses in the same funds
    eq_st_real = sum(r["realised"]["st"] for r in eq)
    room = max(0.0, EQ_LIMIT - max(0.0, eq_lt_real))
    left = room
    navs = {f["name"]: f["nav"] for f in funds}
    for r in rows:
        h = harvest(r, navs.get(r["name"]) or 0, left, today)
        if h:
            r["harvest"] = h
            left -= h["gain"]
    fy0 = fy_start(today)
    return {"fy": f"{fy0.year}-{str(fy0.year + 1)[-2:]}", "fy_from": fy0.isoformat(), "rows": rows,
            "equity": {"lt_realised": round(eq_lt_real, 2), "st_realised": round(eq_st_real, 2), "limit": EQ_LIMIT,
                       "room": round(room, 2),
                       "tax_lt_so_far": round(max(0.0, eq_lt_real - EQ_LIMIT) * 0.125, 2),
                       "tax_st_so_far": round(max(0.0, eq_st_real) * 0.20, 2),
                       "unrealised_lt": round(sum(r["unrealised"]["lt"] for r in eq), 2),
                       "unrealised_st": round(sum(r["unrealised"]["st"] for r in eq), 2)}}
