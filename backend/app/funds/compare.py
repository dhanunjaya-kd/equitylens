"""Compare 2 to 4 funds on the same dates: every number is worked out over the window all of them have NAVs for.

  growth          Rs 10,000 put into each on the first common day, weekly
  returns         1/3/5-year and whole-window yearly return, all ending on the same last common day
  head to head    every rolling 3-year window (weekly starts): which fund did best, and each fund's median
  falls           deepest fall inside the common window, and how long the worst one took to recover
  risk            yearly volatility and the worst month, from month-end NAVs inside the common window
  cost            expense ratio (AMFI table), for the plan each fund is
  overlap         stocks in common, when each fund's monthly portfolio has already been read (Fund Lens)
"""
from __future__ import annotations

import math
import statistics
from typing import Optional

from . import data as D
from . import metrics as M
from . import portfolios as P
from .sourcecheck import is_direct_growth


def common_window(navs: dict[str, list]) -> Optional[tuple[str, str]]:
    starts = [v[0][0] for v in navs.values() if v]
    ends = [v[-1][0] for v in navs.values() if v]
    if len(starts) != len(navs):
        return None
    a, b = max(starts), min(ends)
    return (a, b) if a < b else None


def _cut(s: list, a: str, b: str) -> list:
    return [x for x in s if a <= x[0] <= b]


def add_years(day: str, years: int) -> str:
    d = M._d(day)
    try:
        return d.replace(year=d.year + years).isoformat()
    except ValueError:                                   # 29 Feb
        return d.replace(year=d.year + years, day=28).isoformat()


def head_to_head(navs: dict[str, list], years: int = 3, step_days: int = 7) -> Optional[dict]:
    codes = list(navs)
    base = navs[codes[0]]
    if not base:
        return None
    wins = {c: 0 for c in codes}
    rets: dict[str, list] = {c: [] for c in codes}
    n = 0
    last_start = None
    for day, _ in base:
        if last_start and (M._d(day) - M._d(last_start)).days < step_days:
            continue
        end = add_years(day, years)
        if end > base[-1][0]:
            break
        row = {}
        for c in codes:
            s0 = M.value_on_or_after(navs[c], day)
            s1 = M.value_on_or_before(navs[c], end)
            if not s0 or not s1 or s1[0] <= s0[0] or (M._d(end) - M._d(s1[0])).days > 7 or (M._d(s0[0]) - M._d(day)).days > 7:
                row = None
                break
            row[c] = (s1[1] / s0[1]) ** (1 / years) - 1
        if row is None:
            continue
        last_start = day
        n += 1
        best = max(row, key=row.get)
        wins[best] += 1
        for c in codes:
            rets[c].append(row[c])
    if not n:
        return None
    return {"windows": n, "years": years,
            "best_pct": {c: round(wins[c] / n * 100, 1) for c in codes},
            "median": {c: round(statistics.median(rets[c]) * 100, 2) for c in codes},
            "worst": {c: round(min(rets[c]) * 100, 2) for c in codes}}


def _risk(s: list) -> dict:
    me = M.month_ends(s)
    rets = [me[i][1] / me[i - 1][1] - 1 for i in range(1, len(me))]
    if len(rets) < 12:
        return {}
    sd = statistics.pstdev(rets) * math.sqrt(12)
    return {"vol": round(sd * 100, 2), "worst_month": round(min(rets) * 100, 2), "best_month": round(max(rets) * 100, 2),
            "up_months": round(sum(1 for r in rets if r > 0) / len(rets) * 100, 1), "months": len(rets)}


def compare(codes: list[str]) -> dict:
    codes = list(dict.fromkeys(c.strip() for c in codes if c.strip()))[:4]
    if len(codes) < 2:
        raise D.FundError("Pick at least two funds to compare.")
    schemes, navs = {}, {}
    for c in codes:
        s = D.scheme(c)
        if not s:
            raise D.FundError(f"No scheme with code {c} in AMFI's list.")
        schemes[c] = s
        navs[c] = D.nav_history(c)
    win = common_window(navs)
    if not win:
        raise D.FundError("These funds have no NAV dates in common.")
    a, b = win
    cut = {c: _cut(navs[c], a, b) for c in codes}
    f0 = {c: cut[c][0][1] for c in codes}
    growth = []
    for day, _ in M.sample(cut[codes[0]], 7):
        row = {"date": day}
        for c in codes:
            v = M.value_on_or_before(cut[c], day)
            row[c] = round(10000 * v[1] / f0[c], 0) if v else None
        growth.append(row)
    yrs = (M._d(b) - M._d(a)).days / 365.25
    funds = []
    for c in codes:
        s, ser = schemes[c], cut[c]
        per = {}
        for label, y in (("1Y", 1), ("3Y", 3), ("5Y", 5)):
            r = M.period_return(ser, y, end=b) if y <= yrs + 0.02 else None
            per[label] = round(r["value"] * 100, 2) if r else None
        whole = M.cagr(ser[0][1], ser[-1][1], yrs) if yrs >= 1 else None
        dd = M.drawdowns(ser, top=1)
        worst = dd["top"][0] if dd["top"] else None
        try:
            ter = D.ter_for(s)
        except Exception:  # noqa: BLE001
            ter = None
        direct = is_direct_growth(s)
        funds.append({"code": c, "name": s["name"], "amc": s.get("amc"), "category": s.get("category"), "nav": s.get("nav"),
                      "nav_date": s.get("date"), "first_nav": navs[c][0][0] if navs[c] else None,
                      "periods": per, "whole": round(whole * 100, 2) if whole is not None else None,
                      "end_value": round(10000 * ser[-1][1] / ser[0][1], 0),
                      "worst_fall": worst, "risk": _risk(ser),
                      "ter": (ter or {}).get("direct" if "direct" in (s["name"] + " " + (s.get("plan") or "")).lower() else "regular"),
                      "ter_month": (ter or {}).get("month"), "direct_growth": direct})
    h2h = head_to_head(cut, 3) if yrs >= 3.5 else (head_to_head(cut, 1) if yrs >= 1.5 else None)
    ov = []
    views = {}
    for c in codes:
        try:
            h = P.holdings_for(schemes[c], [])
        except Exception:  # noqa: BLE001
            h = {}
        views[c] = h if h.get("status") == "ready" else None
    for i, x in enumerate(codes):
        for y in codes[i + 1:]:
            if views[x] and views[y]:
                o = P.overlap(views[x], views[y])
                if o:
                    ov.append({"a": x, "b": y, "pct": o["overlap_pct"], "common": o["common"]})
    return {"window": {"from": a, "to": b, "years": round(yrs, 2)}, "funds": funds, "growth": growth, "h2h": h2h, "overlap": ov,
            "holdings_pending": [c for c in codes if not views[c]]}
