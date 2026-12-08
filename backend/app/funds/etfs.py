"""ETF Desk: every ETF that trades on NSE (NIFTYBEES, GOLDBEES, BANKBEES …).

  list          NSE's own ETF market watch (api/etf): price, previous close, the ETF's last published NAV and its date,
                volume, traded value, 52-week range, 30-day and 1-year price change. Kept 10 minutes.
  premium       previous close vs the NAV of that same day: how much above (+) or below (-) the holdings' value the
                ETF closed. Shown only when NSE's NAV date is the previous close's day. Today's live price is also
                compared with that NAV, marked as such, because today's market move is part of that gap.
  tracking      the ETF's 1-year price change vs the 1-year change of its index's Total Return Index over the same
                dates (niftyindices). A gap below zero is what costs and cash drag took. Only for ETFs whose
                underlying NSE names as an index EquityLens can read.
  liquidity     traded value today. NSE's list carries no buy/sell spread, so the spread is not shown.
"""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime, timedelta
from typing import Optional

from .. import calendars, config, store
from . import data as D
from . import metrics as M

IST = calendars.IST
KEY = "ETF::list"
PATH = "/api/etf"
REFERER = "https://www.nseindia.com/market-data/exchange-traded-funds-etf"
ALT = "https://www.nseindia.in"
_lock = threading.Lock()


def _num(v) -> Optional[float]:
    try:
        return float(str(v).replace(",", "")) if v not in (None, "", "-") else None
    except ValueError:
        return None


def _get() -> dict:
    from .. import terminal as T
    try:
        return T._nse(PATH, {}, "etf_list", REFERER)
    except Exception as first:  # noqa: BLE001
        import requests
        s = requests.Session()
        s.headers.update(calendars._NSE_HEADERS)
        try:
            s.get(f"{ALT}/market-data/exchange-traded-funds-etf", timeout=config.REQUEST_TIMEOUT)
            r = s.get(f"{ALT}{PATH}", headers={"Referer": f"{ALT}/market-data/exchange-traded-funds-etf"}, timeout=config.REQUEST_TIMEOUT)
        except requests.RequestException as e:
            raise RuntimeError(f"{first}; {ALT} not reachable: {type(e).__name__}") from e
        if r.status_code == 200 and r.text.lstrip().startswith("{"):
            return r.json()
        raise RuntimeError(f"{first}; {ALT} answered HTTP {r.status_code}")


def kind_of(asset: str) -> str:
    c = canon(asset)
    if c in ("Liquid / overnight", "Bharat Bond", "Government bonds"):
        return "debt"
    a = (asset or "").lower()
    if "gold" in a:
        return "gold"
    if "silver" in a:
        return "silver"
    if re.search(r"g-?sec|gilt|sdl|bond|liquid|money market|t-?bill|psu bond|bharat bond|crisil|debt|overnight|1d rate", a):
        return "debt"
    if re.search(r"nasdaq|s&p|hang seng|nyse|fang|global|us |msci|international|china|japan", a):
        return "global"
    return "equity"


AMCS = r"(nippon india|nippon|hdfc|icici prudential|icici|sbi|kotak|axis|mirae asset|mirae|motilal oswal|tata|uti|dsp|aditya birla sun life|absl|" \
       r"zerodha|groww|bandhan|edelweiss|baroda bnp paribas|bajaj finserv|invesco india|invesco|lic mf|lic|hsbc|quantum|navi|union|angel one|360 one|" \
       r"shriram|samco|whiteoak|franklin)"


def canon(asset: str) -> str:
    """NSE writes the same underlying many ways ('Gold', 'Tata Gold Exchange Traded Fund', 'Nifty Midcap 150 TRI',
    'HDFC NIFTY Smallcap 250 ETF'). One name per underlying, so ETFs on the same thing sit together."""
    a = re.sub(r"\s+", " ", (asset or "").strip().lower())
    if "gold" in a:
        return "Gold"
    if "silver" in a:
        return "Silver"
    if re.search(r"1d rate|liquid|overnight|money market", a):
        return "Liquid / overnight"
    if "bharat bond" in a:
        return "Bharat Bond"
    if re.search(r"government securities|g-?sec|gilt", a):
        return "Government bonds"
    a = re.sub(rf"^{AMCS}\b\s*", "", a)
    a = re.sub(r"\b(exchange traded fund|etf|total return index|tri|index|junior bees|bees|s&p)\b", " ", a)
    a = re.sub(r"\s+", " ", a).strip(" -")
    return " ".join(w.upper() if w in ("bse", "psu", "it", "fmcg", "cpse", "nyse", "fang+", "us", "esg", "mnc") else w.capitalize() for w in a.split()) or (asset or "").strip()


def parse(j: dict) -> dict:
    nav_date = j.get("navDate")
    rows = []
    for x in j.get("data") or []:
        ltp, prev, nav = _num(x.get("ltP")), _num(x.get("prevClose")), _num(x.get("nav"))
        rows.append({"symbol": x.get("symbol"), "asset": canon(x.get("assets")), "asset_raw": (x.get("assets") or "").strip(), "kind": kind_of(x.get("assets")),
                     "price": ltp, "prev": prev, "chg_pct": _num(x.get("per")), "nav": nav,
                     "prem_prev": round((prev / nav - 1) * 100, 2) if prev and nav else None,
                     "prem_now": round((ltp / nav - 1) * 100, 2) if ltp and nav else None,
                     "qty": _num(x.get("qty")) or 0, "value": _num(x.get("trdVal")) or 0,
                     "hi52": _num(x.get("wkhi")), "lo52": _num(x.get("wklo")),
                     "chg_1y": x.get("perChange365d"), "chg_30d": x.get("perChange30d"),
                     "from_1y": x.get("date365dAgo"), "from_30d": x.get("date30dAgo")})
    return {"rows": rows, "nav_date": nav_date, "close_date": _d(nav_date), "as_of": j.get("timestamp"),
            "market": (j.get("marketStatus") or {}).get("marketStatusMessage"), "built": datetime.now(IST).strftime("%Y-%m-%d %H:%M")}


def desk(force: bool = False) -> dict:
    hit = store.get_company(KEY)
    if hit and not force and time.time() - hit[0] < 600:
        return hit[1]
    with _lock:
        try:
            out = parse(_get())
        except Exception as e:  # noqa: BLE001
            if hit:
                return {**hit[1], "stale": f"NSE did not answer just now ({str(e)[:120]}); showing the copy from {hit[1].get('built')}."}
            return {"rows": [], "error": f"NSE's ETF list did not load: {str(e)[:200]}"}
        store.put_company(KEY, out)
        return out


# ------------------------------------------------------------------ tracking against the index's Total Return Index
SPECIAL = {"Nifty": "NIFTY 50", "Nifty 50": "NIFTY 50", "Sensex": None, "BSE Sensex": None}


def index_for(asset: str) -> Optional[str]:
    """niftyindices name for an underlying NSE calls 'Nifty …'. BSE indices are not on niftyindices."""
    c = canon(asset)
    if c in SPECIAL:
        return SPECIAL[c]
    return c.upper() if c.lower().startswith("nifty ") else None


def _d(s: str) -> Optional[str]:
    try:
        return datetime.strptime((s or "").strip().title(), "%d-%b-%Y").date().isoformat()
    except (TypeError, ValueError):
        return None


def _end(series: list, close_date: Optional[str]):
    """NSE's 1-year change runs to the previous close (the NAV date); take the series' value on that same day."""
    if not close_date:
        return None
    v = M.value_on_or_before(series, close_date)
    return v if v and (M._d(close_date) - M._d(v[0])).days <= 3 else None


def tracking(asset: str) -> dict:
    """1-year price change of each ETF on this index vs the index's TRI over the same dates."""
    idx = index_for(asset)
    if not idx:
        return {"status": "unavailable", "reason": "No NSE Total Return Index is matched to this underlying."}
    key = f"ETF::track::{idx}"
    hit = store.get_company(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    lst = desk()
    rows = [r for r in lst.get("rows", []) if index_for(r["asset"]) == idx and r.get("chg_1y") is not None and r.get("from_1y")]
    try:
        series = D.tri(idx)
    except Exception as e:  # noqa: BLE001
        return {"status": "unavailable", "reason": f"{idx} TRI did not load ({type(e).__name__})."}
    if not series:
        res = {"status": "unavailable", "reason": f"niftyindices has no Total Return Index named {idx}."}
        store.put_company(key, res)
        return res
    end = _end(series, lst.get("close_date"))
    if not end:
        return {"status": "unavailable", "reason": f"{idx} TRI has no value for NSE's last close ({lst.get('close_date')}) yet."}
    out = []
    for r in rows:
        start = _d(r["from_1y"])
        v0 = M.value_on_or_before(series, start) if start else None
        if not v0 or (M._d(start) - M._d(v0[0])).days > 7:
            continue
        tri1 = (end[1] / v0[1] - 1) * 100
        out.append({"symbol": r["symbol"], "etf_1y": round(r["chg_1y"], 2), "tri_1y": round(tri1, 2),
                    "gap": round(r["chg_1y"] - tri1, 2), "from": start, "to": end[0]})
    res = {"status": "ready", "index": f"{idx} TRI", "rows": sorted(out, key=lambda x: -x["gap"]), "built": datetime.now(IST).strftime("%Y-%m-%d %H:%M"),
           "note": "Both run from NSE's 1-year-ago date to the last close. A dividend paid out by the ETF is not in its price change, "
                   "so an ETF that paid one looks worse here than it was."}
    store.put_company(key, res)
    return res


# ------------------------------------------------------------------ gold / silver ETFs vs the world price in rupees
def metal(kind: str) -> dict:
    """1-year price change of each gold (or silver) ETF vs the international price x USD/INR over the same dates."""
    from . import commodities as C
    it = next((i for i in C.ITEMS if i["id"] == kind), None)
    if not it or kind not in ("gold", "silver"):
        return {"status": "unavailable", "reason": "Only gold and silver are compared."}
    key = f"ETF::metal::{kind}"
    hit = store.get_company(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    try:
        fx = C._series(C.PM.daily("INR=X"))
        px = C._series(C.PM.daily(it["sym"]))
    except Exception as e:  # noqa: BLE001
        return {"status": "unavailable", "reason": f"World price did not load ({type(e).__name__})."}
    rup = []
    for d_, p in px:
        f = M.value_on_or_before(fx, d_) if fx else None
        if f and (M._d(d_) - M._d(f[0])).days <= 5:
            rup.append((d_, it["inr"](p, f[1])))
    if len(rup) < 200:
        return {"status": "unavailable", "reason": "Not enough rupee price history."}
    lst = desk()
    end = _end(rup, lst.get("close_date"))
    if not end:
        return {"status": "unavailable", "reason": f"No world price for NSE's last close ({lst.get('close_date')}) yet."}
    out = []
    for r in lst.get("rows", []):
        if r["kind"] != kind or r.get("chg_1y") is None or not r.get("from_1y"):
            continue
        start = _d(r["from_1y"])
        v0 = M.value_on_or_before(rup, start) if start else None
        if not v0 or (M._d(start) - M._d(v0[0])).days > 7:
            continue
        w = (end[1] / v0[1] - 1) * 100
        out.append({"symbol": r["symbol"], "etf_1y": round(r["chg_1y"], 2), "world_1y": round(w, 2), "gap": round(r["chg_1y"] - w, 2),
                    "value": r["value"], "from": start, "to": end[0]})
    res = {"status": "ready", "kind": kind, "rows": sorted(out, key=lambda x: -x["value"]), "built": datetime.now(IST).strftime("%Y-%m-%d %H:%M"),
           "world_now": round(end[1], 0), "world_unit": it["inr_unit"], "world_date": end[0],
           "note": f"World price = {it['name']} futures (Yahoo) x USD/INR, before Indian import duty and GST. "
                   "A change in import duty, the rupee's daily timing and the ETF's costs all show up in the gap."}
    store.put_company(key, res)
    return res
