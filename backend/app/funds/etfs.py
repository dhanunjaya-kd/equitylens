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


def _get_path(path: str, params: dict, raw: str) -> dict:
    from .. import terminal as T
    import requests
    try:
        return T._nse(path, params, raw, REFERER)
    except Exception as first:  # noqa: BLE001
        s = requests.Session()
        s.headers.update(calendars._NSE_HEADERS)
        try:
            s.get(f"{ALT}/market-data/exchange-traded-funds-etf", timeout=config.REQUEST_TIMEOUT)
            r = s.get(f"{ALT}{path}", params=params, headers={"Referer": f"{ALT}/market-data/exchange-traded-funds-etf"}, timeout=config.REQUEST_TIMEOUT)
        except requests.RequestException as e:
            raise RuntimeError(f"{first}; {ALT} not reachable: {type(e).__name__}") from e
        if r.status_code == 200 and r.text.lstrip().startswith("{"):
            return r.json()
        raise RuntimeError(f"{first}; {ALT} answered HTTP {r.status_code}")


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
    a = re.sub(r"^mutual fund\s*-\s*", "", a)
    a = re.sub(r"\(\s*\)", " ", a).strip()
    if a.startswith("(") and a.endswith(")"):
        a = a[1:-1]
    a = re.sub(rf"^{AMCS}\b\s*", "", a)
    a = re.sub(r"\b(exchange traded fund|etf|total return index|tri|index|junior bees|bees|s&p)\b", " ", a)
    a = re.sub(r"\s+", " ", a).strip(" -")
    return " ".join(w.upper() if w in ("bse", "psu", "it", "fmcg", "cpse", "nyse", "fang+", "us", "esg", "mnc") else w.capitalize() for w in a.split()) or (asset or "").strip()


def split_factor(cact: str) -> Optional[float]:
    """'FACE VALUE SPLIT (SUB-DIVISION) - FROM RS 10/- TO RE 1/-' -> 10 (one old unit became 10)."""
    m = re.search(r"from\s*rs?e?\.?\s*([\d.]+).*?to\s*rs?e?\.?\s*([\d.]+)", cact or "", re.I)
    if not m or not re.search(r"split|sub-?division|consolidat", cact or "", re.I):
        return None
    a, b = float(m.group(1)), float(m.group(2))
    return a / b if a and b else None


def _one_year(x: dict, close_date: Optional[str]) -> tuple:
    """NSE's 1-year price change. NSE writes 0 when it has no year-old price (checked: SBINIFTY50 has no date and 0),
    and does not adjust for unit splits (IVZINNIFTY shows -89.97% after a 10-for-1 split). Returns (change, note)."""
    c, since = x.get("perChange365d"), _d(x.get("date365dAgo"))
    if c in (None, "", "-") or not since:
        return None, None
    c = float(c)
    if c == 0:
        return None, "NSE has no 1-year figure"
    f, xd = split_factor(x.get("cAct")), _d(x.get("xDt"))
    if f and xd and since < xd <= (close_date or "9999"):
        return round(((1 + c / 100) * f - 1) * 100, 2), f"adjusted for a {f:g}-for-1 unit split on {xd}"
    if c < -60 and xd and xd > since:
        act = (x.get("cAct") or "").strip(" -")
        return None, f"not comparable: a corporate action on {xd}" + (f" ({act[:60].lower()})" if act else "")
    return c, None


def parse(j: dict) -> dict:
    nav_date = j.get("navDate")
    close_date = _d(nav_date)
    rows = []
    for x in j.get("data") or []:
        c1y, note1y = _one_year(x, close_date)
        ltp, prev, nav = _num(x.get("ltP")), _num(x.get("prevClose")), _num(x.get("nav"))
        rows.append({"symbol": x.get("symbol"), "asset": canon(x.get("assets")), "asset_raw": (x.get("assets") or "").strip(), "kind": kind_of(x.get("assets")),
                     "price": ltp, "prev": prev, "chg_pct": _num(x.get("per")), "nav": nav,
                     "prem_prev": round((prev / nav - 1) * 100, 2) if prev and nav else None,
                     "prem_now": round((ltp / nav - 1) * 100, 2) if ltp and nav else None,
                     "qty": _num(x.get("qty")) or 0, "value": _num(x.get("trdVal")) or 0,
                     "hi52": _num(x.get("wkhi")), "lo52": _num(x.get("wklo")),
                     "chg_1y": c1y, "note_1y": note1y, "chg_30d": x.get("perChange30d"),
                     "split": split_factor(x.get("cAct")), "x_date": _d(x.get("xDt")),
                     "from_1y": x.get("date365dAgo"), "from_30d": x.get("date30dAgo")})
    return {"rows": rows, "nav_date": nav_date, "close_date": close_date, "as_of": j.get("timestamp"),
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
    """'05-Dec-2025' or NSE's ex-date form '31-JUL-26'."""
    for f in ("%d-%b-%Y", "%d-%b-%y"):
        try:
            return datetime.strptime((s or "").strip().title(), f).date().isoformat()
        except (TypeError, ValueError):
            continue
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


# ------------------------------------------------------------------ one ETF's year, drawn against what it should follow
HIST = "/api/historicalOR/cm/equity"


def closes(symbol: str, start: str, end: str) -> list[tuple[str, float]]:
    """Daily closes from NSE's own history, asked for 90 days at a time."""
    out: dict = {}
    a = datetime.fromisoformat(start).date()
    z = datetime.fromisoformat(end).date()
    while a <= z:
        b = min(a + timedelta(days=89), z)
        j = _get_path(HIST, {"symbol": symbol, "series": '["EQ"]', "from": a.strftime("%d-%m-%Y"), "to": b.strftime("%d-%m-%Y")}, "etf_hist")
        for x in j.get("data") or []:
            d, c = x.get("CH_TIMESTAMP"), _num(x.get("CH_CLOSING_PRICE"))
            if d and c:
                out[d[:10]] = c
        a = b + timedelta(days=1)
    return sorted(out.items())


def unsplit(pts: list, factor: Optional[float], xdate: Optional[str]) -> tuple:
    """Divide closes before a unit split by its factor so the line is continuous. Any jump left over (over 40% in a
    day) means an action we could not read, and the line is refused rather than drawn wrong."""
    if factor and xdate:
        pts = [(d, v / factor if d < xdate else v) for d, v in pts]
    for (_, a), (d, b) in zip(pts, pts[1:]):
        if a and (b / a > 1.4 or b / a < 0.6):
            return pts, f"price jumps {((b / a) - 1) * 100:+.0f}% on {d}: a unit split or other action NSE's list does not describe"
    return pts, None


def _rebase(pts: list, start: str) -> list:
    v0 = M.value_on_or_after(pts, start)
    return [(d, round(v / v0[1] * 100, 2)) for d, v in pts if d >= v0[0]] if v0 else []


def history(symbol: str) -> dict:
    """₹100 put in this ETF a year ago vs ₹100 in what it follows (its index's TRI, or gold/silver in rupees)."""
    sym = re.sub(r"[^A-Z0-9&\-]", "", (symbol or "").upper())
    key = f"ETF::hist::{sym}"
    hit = store.get_company(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    lst = desk()
    row = next((r for r in lst.get("rows", []) if r["symbol"] == sym), None)
    if not row:
        return {"status": "unavailable", "reason": f"{sym} is not in NSE's ETF list."}
    end = lst.get("close_date") or datetime.now(IST).date().isoformat()
    start = (datetime.fromisoformat(end).date() - timedelta(days=366)).isoformat()
    try:
        pts = closes(sym, start, end)
    except Exception as e:  # noqa: BLE001
        return {"status": "unavailable", "reason": f"NSE's price history did not load ({str(e)[:120]})."}
    if len(pts) < 60:
        return {"status": "unavailable", "reason": f"NSE has only {len(pts)} trading days for {sym} in the last year."}
    pts, broken = unsplit(pts, row.get("split"), row.get("x_date"))
    if broken:
        return {"status": "unavailable", "reason": broken}
    bench, bname = None, None
    if row["kind"] in ("gold", "silver"):
        from . import commodities as C
        it = next(i for i in C.ITEMS if i["id"] == row["kind"])
        try:
            fx = C._series(C.PM.daily("INR=X"))
            bench = []
            for d_, p in C._series(C.PM.daily(it["sym"])):
                f = M.value_on_or_before(fx, d_) if fx else None
                if f and (M._d(d_) - M._d(f[0])).days <= 5:
                    bench.append((d_, it["inr"](p, f[1])))
            bname = f"World {it['name'].lower()} price in ₹"
        except Exception:  # noqa: BLE001
            bench = None
    else:
        idx = index_for(row["asset_raw"])
        if idx:
            try:
                bench = D.tri(idx) or None
                bname = f"{idx} TRI"
            except Exception:  # noqa: BLE001
                bench = None
    s0 = pts[0][0]
    if bench:
        b0 = M.value_on_or_after(bench, s0)
        s0 = max(s0, b0[0]) if b0 else s0
    etf = dict(_rebase(pts, s0))
    ben = dict(_rebase([p for p in bench if p[0] <= pts[-1][0]], s0)) if bench else {}
    days = sorted(etf)
    line = [{"d": d, "etf": etf[d], "bench": ben.get(d) if ben else None} for d in days]
    # carry the benchmark forward over days it did not trade (world prices keep US holidays)
    last = None
    for p in line:
        if p["bench"] is None:
            p["bench"] = last
        last = p["bench"]
    res = {"status": "ready", "symbol": sym, "asset": row["asset"], "bench_name": bname, "from": days[0], "to": days[-1],
           "points": line, "split_note": f"Closes before {row['x_date']} divided by {row['split']:g} for the unit split." if row.get("split") and row.get("x_date") and row["x_date"] > days[0] else None,
           "built": datetime.now(IST).strftime("%Y-%m-%d %H:%M")}
    store.put_company(key, res)
    return res
