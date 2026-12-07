"""Fund metrics from daily NAVs and a benchmark Total Return Index. Pure functions, no network: tested offline.

Every result carries the dates it was measured over, so the page can say exactly what each number covers.
A metric that does not have enough history returns None, never an estimate.
"""
from __future__ import annotations

import bisect
import math
from datetime import date, timedelta
from typing import Optional

Series = list[tuple[str, float]]          # [(iso date, value)], oldest first


def _d(s: str) -> date:
    return date.fromisoformat(s)


def value_on_or_before(series: Series, day: str) -> Optional[tuple[str, float]]:
    i = bisect.bisect_right(series, (day, float("inf"))) - 1
    return series[i] if i >= 0 else None


def value_on_or_after(series: Series, day: str) -> Optional[tuple[str, float]]:
    i = bisect.bisect_left(series, (day, float("-inf")))
    return series[i] if i < len(series) else None


def years_back(day: str, years: float) -> str:
    d = _d(day)
    try:
        return d.replace(year=d.year - int(years)).isoformat() if years == int(years) else (d - timedelta(days=round(365.25 * years))).isoformat()
    except ValueError:                                                   # 29 Feb
        return (d - timedelta(days=round(365.25 * years))).isoformat()


def cagr(v0: float, v1: float, years: float) -> Optional[float]:
    if not v0 or v0 <= 0 or v1 <= 0 or years <= 0:
        return None
    return (v1 / v0) ** (1 / years) - 1 if years >= 1 else v1 / v0 - 1


def period_return(series: Series, years: float, end: Optional[str] = None) -> Optional[dict]:
    """Return over the last `years` (CAGR when 1 year or longer, absolute when shorter). None if history is too short."""
    if not series:
        return None
    last = value_on_or_before(series, end) if end else series[-1]
    if not last:
        return None
    start_day = years_back(last[0], years)
    if series[0][0] > start_day:
        return None
    first = value_on_or_before(series, start_day)
    if not first:
        return None
    return {"value": cagr(first[1], last[1], years), "from": first[0], "to": last[0]}


def rolling(series: Series, bench: Optional[Series], years: int, step_days: int = 7) -> dict:
    """Rolling `years` returns, sampled every `step_days`. Also the share of windows that beat the benchmark."""
    if not series or (_d(series[-1][0]) - _d(series[0][0])).days < years * 365:
        return {"years": years, "points": [], "count": 0}
    pts, beat, compared, vals = [], 0, 0, []
    start_end = _d(series[0][0]) + timedelta(days=round(365.25 * years))
    i = bisect.bisect_left(series, (start_end.isoformat(), float("-inf")))
    last_day = None
    while i < len(series):
        day, v = series[i]
        if last_day and (_d(day) - _d(last_day)).days < step_days and i != len(series) - 1:
            i += 1
            continue
        last_day = day
        f0 = value_on_or_before(series, years_back(day, years))
        r = cagr(f0[1], v, years) if f0 else None
        b = None
        if bench:
            b1, b0 = value_on_or_before(bench, day), value_on_or_before(bench, years_back(day, years))
            if b1 and b0 and b1[0] >= years_back(day, 0.02) and b0[0] >= years_back(years_back(day, years), 0.05):
                b = cagr(b0[1], b1[1], years)
        if r is not None:
            vals.append(r)
            pts.append({"date": day, "fund": round(r * 100, 2), "bench": round(b * 100, 2) if b is not None else None})
            if b is not None:
                compared += 1
                beat += r > b
        i += 1
    vals.sort()
    med = vals[len(vals) // 2] if vals else None
    return {"years": years, "points": pts, "count": len(vals), "min": round(vals[0] * 100, 2) if vals else None,
            "median": round(med * 100, 2) if med is not None else None, "max": round(vals[-1] * 100, 2) if vals else None,
            "beat_pct": round(100 * beat / compared, 1) if compared else None, "compared": compared,
            "from": pts[0]["date"] if pts else None, "to": pts[-1]["date"] if pts else None}


def drawdowns(series: Series, top: int = 5) -> dict:
    """Falls from a previous high: depth, peak date, bottom date, date it got back to the peak (None = not yet)."""
    eps, peak, peak_day, cur = [], None, None, None
    under = []
    for day, v in series:
        if peak is None or v >= peak:
            if cur:
                cur["recovered"] = day
                eps.append(cur)
                cur = None
            peak, peak_day = v, day
            under.append((day, 0.0))
            continue
        dd = v / peak - 1
        under.append((day, dd))
        if cur is None:
            cur = {"peak": peak_day, "bottom": day, "depth": dd, "recovered": None}
        elif dd < cur["depth"]:
            cur.update(bottom=day, depth=dd)
    if cur:
        eps.append(cur)
    eps.sort(key=lambda e: e["depth"])
    out = []
    for e in eps[:top]:
        out.append({"depth": round(e["depth"] * 100, 2), "peak": e["peak"], "bottom": e["bottom"], "recovered": e["recovered"],
                    "days_down": (_d(e["bottom"]) - _d(e["peak"])).days,
                    "days_to_recover": (_d(e["recovered"]) - _d(e["bottom"])).days if e["recovered"] else None})
    ulcer = math.sqrt(sum((d * 100) ** 2 for _, d in under) / len(under)) if under else None
    return {"top": out, "underwater": sample([(d, round(x * 100, 2)) for d, x in under], 7),
            "ulcer": round(ulcer, 2) if ulcer is not None else None, "current": round(under[-1][1] * 100, 2) if under else None}


def month_ends(series: Series) -> Series:
    out: dict = {}
    for day, v in series:
        out[day[:7]] = (day, v)
    return list(out.values())


def monthly_returns(series: Series) -> dict:
    me = month_ends(series)
    return {me[i][0][:7]: me[i][1] / me[i - 1][1] - 1 for i in range(1, len(me))}


def risk(series: Series, bench: Optional[Series], years: int = 5) -> Optional[dict]:
    """Volatility, Sortino, beta and up/down capture on monthly returns over the last `years` (or all history if shorter)."""
    if not series:
        return None
    start = years_back(series[-1][0], years)
    s = [x for x in series if x[0] >= start]
    fm = monthly_returns(s)
    keys = sorted(fm)[:-1] if s and s[-1][0][8:] < "25" else sorted(fm)        # drop a month still in progress
    if len(keys) < 12:
        return None
    f = [fm[k] for k in keys]
    mean = sum(f) / len(f)
    vol = math.sqrt(sum((x - mean) ** 2 for x in f) / (len(f) - 1)) * math.sqrt(12)
    downside = math.sqrt(sum(min(x, 0) ** 2 for x in f) / len(f)) * math.sqrt(12)
    ann = (math.prod(1 + x for x in f)) ** (12 / len(f)) - 1
    out = {"from": s[0][0], "to": s[-1][0], "months": len(f), "volatility": round(vol * 100, 2),
           "sortino": round(ann / downside, 2) if downside else None, "best_month": round(max(f) * 100, 2),
           "worst_month": round(min(f) * 100, 2), "positive_months": round(100 * sum(x > 0 for x in f) / len(f), 1)}
    if bench:
        bm = monthly_returns([x for x in bench if x[0] >= start])
        pairs = [(fm[k], bm[k]) for k in keys if k in bm]
        if len(pairs) >= 12:
            fs, bs = [p[0] for p in pairs], [p[1] for p in pairs]
            mb, mf = sum(bs) / len(bs), sum(fs) / len(fs)
            var = sum((b - mb) ** 2 for b in bs)
            out["beta"] = round(sum((a - mf) * (b - mb) for a, b in pairs) / var, 2) if var else None
            up = [(a, b) for a, b in pairs if b > 0]
            dn = [(a, b) for a, b in pairs if b < 0]

            def geo(xs):
                return math.prod(1 + x for x in xs) ** (12 / len(xs)) - 1 if xs else None
            if up and geo([b for _, b in up]):
                out["upside_capture"] = round(100 * geo([a for a, _ in up]) / geo([b for _, b in up]), 1)
            if dn and geo([b for _, b in dn]):
                out["downside_capture"] = round(100 * geo([a for a, _ in dn]) / geo([b for _, b in dn]), 1)
            out["months_compared"] = len(pairs)
            out["beat_months_pct"] = round(100 * sum(a > b for a, b in pairs) / len(pairs), 1)
    return out


def sample(series: list, step_days: int) -> list:
    """Every `step_days`, plus the last point: keeps charts light without changing any value."""
    out, last = [], None
    for i, (day, v) in enumerate(series):
        if last is None or (_d(day) - _d(last)).days >= step_days or i == len(series) - 1:
            out.append((day, v))
            last = day
    return out


def growth(series: Series, bench: Optional[Series], start: Optional[str] = None, amount: float = 10000) -> list[dict]:
    """₹10,000 invested on `start` (default: first common date), fund and benchmark, weekly points."""
    if not series:
        return []
    s0 = start or series[0][0]
    if bench:
        s0 = max(s0, bench[0][0])
    f0 = value_on_or_after(series, s0)
    b0 = value_on_or_before(bench, f0[0]) if bench and f0 else None
    if not f0:
        return []
    out = []
    for day, v in sample([x for x in series if x[0] >= f0[0]], 7):
        row = {"date": day, "fund": round(amount * v / f0[1], 0)}
        if b0:
            b = value_on_or_before(bench, day)
            row["bench"] = round(amount * b[1] / b0[1], 0) if b else None
        out.append(row)
    return out


def xirr(flows: list[tuple[str, float]]) -> Optional[float]:
    """Annual rate r where the dated cash flows add up to zero (money in negative, value today positive)."""
    if not flows or not any(a > 0 for _, a in flows) or not any(a < 0 for _, a in flows):
        return None
    t0 = _d(flows[0][0])
    ts = [((_d(d) - t0).days / 365.0, a) for d, a in flows]

    def npv(r):
        return sum(a / (1 + r) ** t for t, a in ts)
    lo, hi = -0.99, 10.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def sip(series: Series, amount: float, day: int, start: str, step_up: float = 0.0, end: Optional[str] = None) -> Optional[dict]:
    """A monthly SIP on the first NAV date on or after `day` of each month from `start`. `step_up` = yearly % rise."""
    if not series:
        return None
    end = end or series[-1][0]
    d = _d(start).replace(day=1)
    stop = _d(end)
    units, invested, flows, rows, n = 0.0, 0.0, [], [], 0
    while d <= stop:
        want = d.replace(day=min(day, 28)).isoformat()
        hit = value_on_or_after(series, want)
        if not hit or hit[0] > end or hit[0][:7] != want[:7]:          # no NAV in that month on or after the day
            d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
            continue
        amt = round(amount * (1 + step_up / 100) ** (n // 12), 2)
        u = amt / hit[1]
        units += u
        invested += amt
        flows.append((hit[0], -amt))
        rows.append({"date": hit[0], "nav": hit[1], "amount": amt, "units": round(u, 4)})
        n += 1
        d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    if not rows:
        return None
    last = value_on_or_before(series, end)
    value = units * last[1]
    flows.append((last[0], value))
    r = xirr(flows)
    return {"instalments": len(rows), "invested": round(invested, 2), "value": round(value, 2), "units": round(units, 4),
            "xirr": round(r * 100, 2) if r is not None else None, "first": rows[0]["date"], "valued_on": last[0],
            "nav_today": last[1], "rows": rows}
