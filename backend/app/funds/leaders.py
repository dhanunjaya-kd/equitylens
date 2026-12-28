"""Category leaders: every Direct-Growth fund in one SEBI category, ranked on the same dates.

  returns          1/3/5-year yearly returns, all ending on the same day (the latest NAV day most funds share)
  rank over time   every week of the last 3 years: each fund's trailing 3-year return, ranked within the category
                   that week -> median rank (as a percentile, 100 = best) and share of weeks in the top quarter.
                   One start date can flatter a fund; 150-odd weekly ranks can't.
  worst fall       deepest fall in the last 5 years
  beat the index   share of rolling 3-year stretches it beat its NSE Total Return Index (whole history)
  cost             Direct-plan expense ratio (AMFI table)
Built in the background (one NAV file per fund, from mfapi.in / AMFI), kept a day.
"""
from __future__ import annotations

import re
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Optional

from .. import calendars, store
from . import data as D
from . import metrics as M
from .sourcecheck import is_direct_growth

IST = calendars.IST
VIEW_V = 2
MIN_WEEKS = 52       # a fund needs a year of weekly 3-year returns before it is ranked
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def categories() -> list[dict]:
    rows = D.master()["rows"]
    recent = (D._today() - timedelta(days=15)).isoformat()
    n: dict[str, int] = {}
    for r in rows:
        if r.get("category") and is_direct_growth(r) and r["date"] >= recent:
            n[r["category"]] = n.get(r["category"], 0) + 1
    return sorted(({"category": c, "funds": k} for c, k in n.items() if k >= 2), key=lambda x: x["category"])


def members(category: str, match: str = "") -> list[dict]:
    rows = D.master()["rows"]
    recent = (D._today() - timedelta(days=15)).isoformat()
    out = [r for r in rows if r.get("category") == category and is_direct_growth(r) and r["date"] >= recent]
    if match:                                                  # e.g. index funds: only those on the same index
        try:
            rx = re.compile(match, re.I)
        except re.error:
            rx = re.compile(re.escape(match), re.I)
        out = [r for r in out if rx.search(r["name"])]
    return out


def rank_over_time(navs: dict[str, list], end: str, years: int = 3, weeks: int = 156) -> dict[str, dict]:
    stats: dict[str, list] = {c: [] for c in navs}
    d_end = M._d(end)
    for w in range(weeks, -1, -1):
        day = (d_end - timedelta(days=7 * w)).isoformat()
        back = M.years_back(day, years)
        row = {}
        for c, s in navs.items():
            if not s or s[0][0] > back:
                continue
            v1, v0 = M.value_on_or_before(s, day), M.value_on_or_before(s, back)
            if not v1 or not v0 or (M._d(day) - M._d(v1[0])).days > 7 or (M._d(back) - M._d(v0[0])).days > 7:
                continue
            row[c] = (v1[1] / v0[1]) ** (1 / years) - 1
        if len(row) < 3:
            continue
        order = sorted(row, key=row.get)                      # worst first
        n = len(order)
        for i, c in enumerate(order):
            stats[c].append(100 * i / (n - 1))
    out = {}
    for c, ps in stats.items():
        if 0 < len(ps) < MIN_WEEKS:
            out[c] = {"short": True, "weeks": len(ps)}             # too few weeks: a rank would rest on one short stretch
        elif ps:
            out[c] = {"median_rank": round(statistics.median(ps), 1), "top_q": round(sum(1 for p in ps if p >= 75) / len(ps) * 100, 1),
                      "bottom_q": round(sum(1 for p in ps if p <= 25) / len(ps) * 100, 1), "weeks": len(ps)}
    return out


def _one(r: dict) -> tuple[str, Optional[list], Optional[str]]:
    try:
        return r["code"], D.nav_history(r["code"]), None
    except Exception as e:  # noqa: BLE001
        return r["code"], None, type(e).__name__


def build(category: str, progress: dict, match: str = "") -> dict:
    mem = members(category, match)
    if len(mem) < 2:
        return {"status": "unavailable", "reason": "Fewer than two Direct-Growth funds are priced in this category."}
    progress.update(total=len(mem), done=0)
    navs, failed = {}, []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for code, nav, err in ex.map(_one, mem):
            progress["done"] += 1
            if nav:
                navs[code] = nav
            else:
                failed.append(code)
    ends = sorted(s[-1][0] for s in navs.values() if s)
    end = ends[len(ends) // 2] if ends else None                # the day most funds have a NAV for
    if not end:
        return {"status": "unavailable", "reason": "No NAV history loaded for this category."}
    bidx = D.benchmark_for(mem[0])
    bench = None
    if bidx:
        try:
            bench = D.tri(bidx) or None
        except Exception:  # noqa: BLE001
            bench = None
    ranks = rank_over_time(navs, end)
    five = M.years_back(end, 5)
    rows = []
    for r in mem:
        s = navs.get(r["code"])
        if not s:
            continue
        per = {}
        for label, y in (("1Y", 1), ("3Y", 3), ("5Y", 5)):
            p = M.period_return(s, y, end=end)
            per[label] = round(p["value"] * 100, 2) if p and abs((M._d(p["to"]) - M._d(end)).days) <= 7 else None
        last5 = [x for x in s if x[0] >= five]
        dd = M.drawdowns(last5, top=1) if len(last5) > 250 else {"top": []}
        roll = M.rolling(s, bench, 3) if bench else {"beat_pct": None, "compared": 0}
        try:
            t = D.ter_for(r)
        except Exception:  # noqa: BLE001
            t = None
        rows.append({"code": r["code"], "name": r["name"], "amc": r.get("amc"), "since": s[0][0], "periods": per,
                     "rank": ranks.get(r["code"]), "worst5": dd["top"][0]["depth"] if dd["top"] else None,
                     "beat": roll.get("beat_pct"), "beat_n": roll.get("compared"), "ter": (t or {}).get("direct")})
    return {"status": "ready", "category": category, "end": end, "funds": rows, "failed": failed,
            "bench": f"{bidx} TRI" if bidx and bench else None, "ranked": sum(1 for x in rows if x["rank"] and not x["rank"].get("short"))}


def leaders(category: str, match: str = "") -> dict:
    key = f"FUNDS::leaders::{category}" + (f"::{match}" if match else "")
    job_key = key
    hit = store.get_company(key)
    if (hit and hit[1].get("v") == VIEW_V and datetime.fromtimestamp(hit[0], IST).date() == D._today()
            and time.time() - hit[0] < (3600 if hit[1].get("status") == "ready" else 1800)):
        return hit[1]
    with _lock:
        job = _jobs.get(job_key)
        if job and job.get("running"):
            return {"status": "loading", **job["progress"]}
        prog = {"total": 0, "done": 0}
        _jobs[job_key] = {"running": True, "progress": prog}

    def work():
        try:
            res = build(category, prog, match)
        except Exception as e:  # noqa: BLE001
            res = {"status": "unavailable", "reason": f"{type(e).__name__}: {str(e)[:160]}"}
        res["built"] = datetime.now(IST).strftime("%Y-%m-%d %H:%M")
        res["v"] = VIEW_V
        store.put_company(key, res)
        _jobs[job_key] = {"running": False, "progress": prog}

    threading.Thread(target=work, name="fund-leaders", daemon=True).start()
    return {"status": "loading", **prog}


def short_cat(c: str) -> str:
    return re.sub(r"^.*?-\s*", "", c or "").strip()
