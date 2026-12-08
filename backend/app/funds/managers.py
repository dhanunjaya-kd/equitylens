"""Fund managers: who runs a fund, and how the other funds they run have done.

  manager names      Kuvera's public scheme file (api.kuvera.in, reached by ISIN through mf.captnemo.in)
  other funds        the same file for every direct-growth scheme of the same fund house (AMFI list)
  their returns      our own NAV history (mfapi.in, built on AMFI) and NSE total-return indices

What is NOT available, and is said so on the page instead of guessed:
  * the date each manager took over a fund. Returns therefore cover the fund's whole period, not only the manager's.
  * Kuvera's AUM figure, whose unit the file does not state.
"""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime
from typing import Optional

import requests

from .. import calendars, config, store
from . import data as D
from . import metrics as M
from .sourcecheck import UA, is_direct_growth

IST = calendars.IST
KUVERA_URL = "https://mf.captnemo.in/kuvera/{isin}"
VIEW_V = 1
_jobs: dict[str, dict] = {}
_jlock = threading.Lock()


def split_managers(text: Optional[str]) -> list[str]:
    """'Amit Ganatra; Dhruv Muchhal' -> ['Amit Ganatra', 'Dhruv Muchhal'] (also handles ',' '&' ' and ')."""
    if not text:
        return []
    parts = re.split(r";|,|&|\band\b|/", text)
    out = []
    for p in parts:
        n = re.sub(r"\s+", " ", re.sub(r"^(mr|ms|mrs|dr)\.?\s+", "", p.strip(), flags=re.I)).strip(" .")
        if len(n) > 2 and n.lower() not in {x.lower() for x in out}:
            out.append(n)
    return out


def name_key(n: str) -> str:
    return re.sub(r"[^a-z]", "", n.lower())


def parse_kuvera(j) -> Optional[dict]:
    x = j[0] if isinstance(j, list) and j else j
    if not isinstance(x, dict) or not x.get("ISIN"):
        return None
    return {"isin": x.get("ISIN"), "name": x.get("name"), "managers": split_managers(x.get("fund_manager")),
            "raw": x.get("fund_manager"), "category": x.get("fund_category"), "objective": x.get("investment_objective"),
            "risk": x.get("crisil_rating"), "start": x.get("start_date"),
            "turnover": x.get("portfolio_turnover"), "ter": x.get("expense_ratio"), "ter_date": x.get("expense_ratio_date"),
            "nav_date": (x.get("nav") or {}).get("date"), "detail": x.get("detail_info")}


def kuvera(isin: str, max_age: float = 3 * 86400) -> Optional[dict]:
    """One scheme's Kuvera file, kept 3 days. None when it cannot be read (the reason is kept with it)."""
    if not isin:
        return None
    key = f"FUNDS::kuvera::{isin}"
    hit = store.get_company(key)
    if hit and time.time() - hit[0] < max_age:
        return hit[1].get("row")
    row, err = None, None
    try:
        r = requests.get(KUVERA_URL.format(isin=isin), headers=UA, timeout=config.REQUEST_TIMEOUT)
        if r.status_code == 200:
            row = parse_kuvera(r.json())
        else:
            err = f"HTTP {r.status_code}"
    except (requests.RequestException, ValueError) as e:
        err = type(e).__name__
    if row is None and hit and hit[1].get("row"):
        return hit[1]["row"]                                   # keep the last good copy
    store.put_company(key, {"row": row, "err": err, "at": datetime.now(IST).strftime("%Y-%m-%d %H:%M")})
    return row


def _returns(code: str, bidx: Optional[str]) -> dict:
    try:
        nav = D.nav_history(code)
    except Exception:  # noqa: BLE001
        return {}
    bench = None
    if bidx:
        try:
            bench = D.tri(bidx) or None
        except Exception:  # noqa: BLE001
            bench = None
    out = {"since": nav[0][0] if nav else None}
    for label, y in (("1Y", 1), ("3Y", 3), ("5Y", 5)):
        f = M.period_return(nav, y)
        b = M.period_return(bench, y, end=f["to"]) if (bench and f) else None
        out[label] = {"fund": round(f["value"] * 100, 2) if f else None, "bench": round(b["value"] * 100, 2) if b else None}
    out["bench"] = f"{bidx} TRI" if bidx and bench else None
    return out


def house_funds(amc: str) -> list[dict]:
    """Direct-growth schemes of one fund house that AMFI still prices (NAV in the last 15 days)."""
    rows = D.master()["rows"]
    from datetime import timedelta
    recent = (D._today() - timedelta(days=15)).isoformat()
    return [r for r in rows if r.get("amc") == amc and is_direct_growth(r) and r["date"] >= recent and r.get("isin")]


def build(s: dict) -> dict:
    me = kuvera(s.get("isin"))
    if not me:
        return {"status": "unavailable", "reason": "Kuvera's scheme file for this fund did not load, so the manager names are not known here."}
    if not me["managers"]:
        return {"status": "unavailable", "reason": "Kuvera's scheme file lists no fund manager for this scheme."}
    keys = {name_key(m): m for m in me["managers"]}
    runs: dict[str, list] = {m: [] for m in me["managers"]}
    peers = house_funds(s["amc"])
    read, failed = 0, 0
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as ex:              # one small file per scheme; read six at a time
        files = list(ex.map(lambda r: me if r["isin"] == s.get("isin") else kuvera(r["isin"], max_age=7 * 86400), peers))
    for r, k in zip(peers, files):
        if not k:
            failed += 1
            continue
        read += 1
        for m in k["managers"]:
            hitname = keys.get(name_key(m))
            if hitname:
                runs[hitname].append(r)
    people = []
    for m, funds in runs.items():
        rows = []
        for r in sorted(funds, key=lambda x: x["name"]):
            bidx = D.benchmark_for(r)
            ret = _returns(r["code"], bidx)
            rows.append({"code": r["code"], "name": r["name"], "category": r.get("category"), "this": r["code"] == s["code"], **ret})
        with3 = [x for x in rows if x.get("3Y", {}).get("fund") is not None and x["3Y"].get("bench") is not None]
        beat3 = sum(1 for x in with3 if x["3Y"]["fund"] > x["3Y"]["bench"])
        people.append({"name": m, "funds": rows, "beat3": beat3, "with3": len(with3)})
    return {"status": "ready", "managers": me["managers"], "raw": me["raw"], "risk": me["risk"], "objective": me["objective"],
            "turnover": me["turnover"], "kuvera_ter": me["ter"], "kuvera_ter_date": me["ter_date"], "kuvera_nav_date": me["nav_date"],
            "people": people, "house_read": read, "house_failed": failed, "house_total": len(peers),
            "note": "Returns cover each fund's whole period. The date a manager took over a fund is not in the source, "
                    "so part of a long record may belong to an earlier manager."}


def managers_for(s: dict) -> dict:
    code = s["code"]
    key = f"FUNDS::managers::{code}"
    hit = store.get_company(key)
    if hit and hit[1].get("v") == VIEW_V and time.time() - hit[0] < (3 * 86400 if hit[1].get("status") == "ready" else 1800):
        return hit[1]
    with _jlock:
        job = _jobs.get(code)
        if job and job.get("running"):
            return {"status": "loading", "started": job["started"]}
        _jobs[code] = {"running": True, "started": time.time()}

    def work():
        try:
            res = build(s)
        except Exception as e:  # noqa: BLE001
            res = {"status": "unavailable", "reason": f"Reading the manager data failed: {type(e).__name__}: {str(e)[:160]}"}
        res["built"] = datetime.now(IST).strftime("%Y-%m-%d %H:%M")
        res["v"] = VIEW_V
        store.put_company(key, res)
        _jobs[code] = {"running": False}

    threading.Thread(target=work, name=f"managers-{code}", daemon=True).start()
    return {"status": "loading", "started": time.time()}
