"""Fund data, fetched from the sources that passed the Phase 0 check and kept in the app's store.

  scheme list + today's NAV   AMFI NAVAll.txt                         refreshed every 6 hours
  daily NAV history           mfapi.in (built on AMFI)                refreshed when AMFI has a newer NAV
  benchmark TRI               niftyindices getTotalReturnIndexString  history once, then only new days
  expense ratios              AMFI TER JSON (latest complete month)   refreshed weekly
  fund-house big deals        NSE bulk/block deals already kept by Smart Money

Nothing is estimated. A missing piece is returned as None with the reason, and the page says "not available".
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import date, datetime, timedelta
from typing import Optional

import requests

from .. import calendars, config, store
from . import metrics as M
from .sourcecheck import (AMFI_NAV_URLS, AMFI_TER_DATA, AMFI_TER_MONTHS, MFAPI_URL, NIFTY_TRI_URLS, UA, is_direct_growth,
                          parse_date, parse_mfapi, parse_navall)

IST = calendars.IST
_locks: dict[str, threading.Lock] = {}
_glock = threading.Lock()


def _lock(key: str) -> threading.Lock:
    with _glock:
        return _locks.setdefault(key, threading.Lock())


def _today() -> date:
    return datetime.now(IST).date()


def _get(url: str, **kw) -> requests.Response:
    return requests.get(url, headers={**UA, **kw.pop("headers", {})}, timeout=config.REQUEST_TIMEOUT, **kw)


# ------------------------------------------------------------------ scheme list (AMFI)
MASTER = "FUNDS::master"


def master() -> dict:
    hit = store.get_company(MASTER)
    if hit and time.time() - hit[0] < 3600 and datetime.fromtimestamp(hit[0], IST).date() == _today():
        return hit[1]
    with _lock(MASTER):
        hit = store.get_company(MASTER)
        if hit and time.time() - hit[0] < 3600 and datetime.fromtimestamp(hit[0], IST).date() == _today():
            return hit[1]
        rows, err = [], None
        for url in AMFI_NAV_URLS:
            try:
                r = _get(url)
                if r.status_code == 200 and ";" in r.text[:5000]:
                    rows = parse_navall(r.text)
                    if rows:
                        break
            except requests.RequestException as e:
                err = str(e)
        if not rows:
            if hit:
                return hit[1]                                           # keep the last good list
            raise FundError(f"AMFI's NAV file did not load ({err or 'empty answer'}).")
        out = {"built": datetime.now(IST).strftime("%Y-%m-%d %H:%M"), "rows": [
            {k: r[k] for k in ("code", "isin", "name", "plan", "option", "nav", "date", "category", "amc")} for r in rows]}
        store.put_company(MASTER, out)
        return out


class FundError(Exception):
    pass


def scheme(code: str) -> Optional[dict]:
    return next((r for r in master()["rows"] if r["code"] == str(code)), None)


def search(q: str, limit: int = 25) -> list[dict]:
    words = [w for w in re.split(r"\s+", (q or "").lower().strip()) if w]
    if not words:
        return []
    if len(words) == 1 and words[0].isdigit():
        hit = scheme(words[0])
        return [hit] if hit else []
    rows = master()["rows"]

    def norm(s):
        return re.sub(r"\s+", " ", (s or "").lower().replace("mid cap", "midcap").replace("small cap", "smallcap")
                      .replace("large cap", "largecap").replace("flexi cap", "flexicap"))
    ws = [norm(w) for w in words]
    hits = [r for r in rows if all(w in norm(f"{r['name']} {r['amc']} {r['plan']} {r['option']}") for w in ws)]
    recent = (_today() - timedelta(days=15)).isoformat()
    hits.sort(key=lambda r: (not is_direct_growth(r), r["date"] < recent, len(r["name"])))
    return hits[:limit]


# ------------------------------------------------------------------ NAV history (mfapi)
def nav_history(code: str) -> list[tuple[str, float]]:
    key = f"FUNDS::nav::{code}"
    s = scheme(code)
    hit = store.get_company(key)
    if hit and hit[1]["points"] and (not s or hit[1]["points"][-1][0] >= s["date"]) and time.time() - hit[0] < 7 * 86400:
        return [tuple(p) for p in hit[1]["points"]]
    with _lock(key):
        try:
            r = _get(MFAPI_URL.format(code=code))
            pts = parse_mfapi(r.json())["points"] if r.status_code == 200 else []
        except (requests.RequestException, ValueError):
            pts = []
        if not pts:
            if hit:
                return [tuple(p) for p in hit[1]["points"]]
            raise FundError("The NAV history for this fund did not load. Try again in a minute.")
        if s and pts[-1][0] < s["date"]:                                 # AMFI already has a newer day: add it
            pts.append((s["date"], s["nav"]))
        store.put_company(key, {"points": pts})
        return pts


# ------------------------------------------------------------------ benchmark TRI (niftyindices)
def _tri_fetch(index: str, start: date, end: date) -> list[tuple[str, float]]:
    s = requests.Session()
    s.headers.update(UA)
    try:
        s.get("https://www.niftyindices.com/reports/historical-data", timeout=config.REQUEST_TIMEOUT)
    except requests.RequestException:
        pass
    cinfo = json.dumps({"name": index, "startDate": start.strftime("%d-%b-%Y"), "endDate": end.strftime("%d-%b-%Y"), "indexName": index})
    from .sourcecheck import parse_nifty_answer
    for url in NIFTY_TRI_URLS:
        try:
            r = s.post(url, data=json.dumps({"cinfo": cinfo}), timeout=config.REQUEST_TIMEOUT,
                       headers={"Content-Type": "application/json; charset=UTF-8", "X-Requested-With": "XMLHttpRequest",
                                "Origin": "https://www.niftyindices.com", "Referer": "https://www.niftyindices.com/reports/historical-data"})
        except requests.RequestException:
            continue
        rows = parse_nifty_answer(r.text) if r.status_code == 200 else []
        out = []
        for x in rows:
            k = next((k for k in x if k.lower().startswith("totalreturn")), None)
            d = parse_date(str(x.get("Date", "")).replace(" ", "-"))
            try:
                v = float(str(x.get(k)).replace(",", "")) if k else None
            except ValueError:
                v = None
            if d and v:
                out.append((d.isoformat(), v))
        if out:
            return sorted(out)
    return []


def tri(index: str) -> list[tuple[str, float]]:
    """Daily TRI since 2013. First call downloads year by year (cached for good); later calls add only new days."""
    key = f"FUNDS::tri::{index}"
    hit = store.get_company(key)
    pts = [tuple(p) for p in hit[1]["points"]] if hit else []
    today = _today()
    if pts and (time.time() - hit[0] < 6 * 3600 or pts[-1][0] >= (today - timedelta(days=1)).isoformat()):
        return pts
    with _lock(key):
        if not pts:
            got: dict = {}
            for y in range(2013, today.year + 1):
                for d, v in _tri_fetch(index, date(y, 1, 1), min(date(y, 12, 31), today)):
                    got[d] = v
            pts = sorted(got.items())
        else:
            got = dict(pts)
            for d, v in _tri_fetch(index, date.fromisoformat(pts[-1][0]) - timedelta(days=10), today):
                got[d] = v
            pts = sorted(got.items())
        if pts:
            store.put_company(key, {"points": pts})
        return pts


INDEX_FUND_NAMES = [(r"nifty next 50", "NIFTY NEXT 50"), (r"nifty midcap 150", "NIFTY MIDCAP 150"),
                    (r"nifty smallcap 250", "NIFTY SMALLCAP 250"), (r"nifty 500", "NIFTY 500"), (r"nifty 100", "NIFTY 100"),
                    (r"nifty 50(?! equal| value| quality| momentum| low)", "NIFTY 50")]
CATEGORY_INDEX = [(r"large & mid|large and mid", "NIFTY LARGEMIDCAP 250"), (r"large cap", "NIFTY 100"),
                  (r"mid cap", "NIFTY MIDCAP 150"), (r"small cap", "NIFTY SMALLCAP 250"),
                  (r"flexi cap|multi cap|elss|focused|value fund|contra|dividend yield", "NIFTY 500")]


def benchmark_for(s: dict) -> Optional[str]:
    """The NSE TRI used for comparisons. Equity categories only; the fund's own official benchmark may differ (said on the page)."""
    cat, name = (s.get("category") or "").lower(), (s.get("name") or "").lower()
    if "index fund" in cat or "etf" in cat or re.search(r"\bindex\b", name):
        for pat, idx in INDEX_FUND_NAMES:
            if re.search(pat, name):
                return idx
        return None
    if not cat.startswith("equity"):
        return None
    for pat, idx in CATEGORY_INDEX:
        if re.search(pat, cat):
            return idx
    return None


# ------------------------------------------------------------------ expense ratios (AMFI TER)
TER_KEY = "FUNDS::ter"


def _norm_name(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"\b(direct|regular|plan|growth|option|idcw|payout|reinvestment|dividend)\b", " ", s)
    s = s.replace("mid cap", "midcap").replace("small cap", "smallcap").replace("large cap", "largecap").replace("flexi cap", "flexicap")
    return re.sub(r"[^a-z0-9]", "", s)


TER_DIAG: list[str] = []        # what each month answered on the last download (shown by the data check)


def _ter_rows_from_excel(content: bytes) -> list[dict]:
    """The same table as an .xlsx (or an HTML table saved as .xls): rows as dicts keyed by the header row."""
    grid: list[list] = []
    if content[:2] == b"PK":
        import io
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        for ws in wb.worksheets:
            grid += [[c for c in row] for row in ws.iter_rows(values_only=True)]
    elif b"<table" in content[:200000].lower():
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(content, "lxml")
        grid = [[td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])] for tr in soup.find_all("tr")]
    head_i = next((i for i, r in enumerate(grid[:30]) if any(re.search(r"scheme.?name", str(c or ""), re.I) for c in r)), None)
    if head_i is None:
        return []
    head = [re.sub(r"\s+", " ", str(c or "")).strip() for c in grid[head_i]]
    return [dict(zip(head, r)) for r in grid[head_i + 1:] if r and any(r)]


def _ter_keep(rows: list[dict]) -> dict:
    """Scheme name -> Direct and Regular total TER, whatever the column names are (JSON: D_TER / R_TER; Excel: words)."""
    if not rows:
        return {}
    keys = list(rows[0].keys())
    name_k = next((k for k in keys if re.search(r"scheme.?name", k, re.I)), None)
    d_k = next((k for k in keys if k == "D_TER" or re.search(r"direct.*total.*ter", k, re.I)), None)
    r_k = next((k for k in keys if k == "R_TER" or re.search(r"regular.*total.*ter", k, re.I)), None)
    date_k = next((k for k in keys if re.search(r"ter.?date|^date$", k, re.I)), None)
    cat_k = next((k for k in keys if re.search(r"cat", k, re.I)), None)
    keep = {}
    for x in rows:
        k = _norm_name(str(x.get(name_k) or "")) if name_k else ""
        if k:
            keep[k] = {"name": x.get(name_k), "direct": _f(x.get(d_k)) if d_k else None, "regular": _f(x.get(r_k)) if r_k else None,
                       "date": str(x.get(date_k) or "")[:10] if date_k else None, "category": x.get(cat_k) if cat_k else None}
    return keep


def ter_table(force: bool = False) -> Optional[dict]:
    hit = store.get_company(TER_KEY)
    if hit and not force and time.time() - hit[0] < 7 * 86400:
        return hit[1]
    with _lock(TER_KEY):
        TER_DIAG.clear()
        today = _today()
        fys = [f"{today.year}-{today.year + 1}", f"{today.year - 1}-{today.year}"] if today.month >= 4 else \
              [f"{today.year - 1}-{today.year}", f"{today.year - 2}-{today.year - 1}"]
        h = {"Referer": "https://www.amfiindia.com/ter-of-mf-schemes", "Accept": "application/json, text/plain, */*"}
        months = []
        for fy in fys:
            try:
                got = _get(AMFI_TER_MONTHS, params={"year": fy}, headers=h).json()
                months += [m.get("MonthNumber") for m in got if isinstance(m, dict) and m.get("MonthNumber")]
                TER_DIAG.append(f"months for {fy}: {', '.join(str(m.get('MonthNumber')) for m in got if isinstance(m, dict))[:120]}")
            except (requests.RequestException, ValueError, AttributeError) as e:
                TER_DIAG.append(f"months for {fy}: {type(e).__name__}")
        for month in months[:4]:                         # newest first; a month that has only just begun has few rows
            params = {"MF_ID": "All", "Month": month, "strCat": "-1", "strType": "-1"}
            rows: list = []
            try:
                r = _get(AMFI_TER_DATA, params=params, headers=h)
                data = r.json()
                rows = data if isinstance(data, list) else (data.get("data") if isinstance(data, dict) else []) or []
                rows = [x for x in rows if isinstance(x, dict)]
                extra = f", keys {list(data.keys())[:8]}" if isinstance(data, dict) else ""
                TER_DIAG.append(f"{month} JSON: {len(rows)} rows{extra}")
            except (requests.RequestException, ValueError) as e:
                TER_DIAG.append(f"{month} JSON: {type(e).__name__}")
            if len(rows) < 500:                          # the JSON answer may hold only one page: ask for the whole table as Excel
                try:
                    r = _get(AMFI_TER_DATA, params={**params, "excel": "true"}, headers={**h, "Accept": "*/*"})
                    xr = _ter_rows_from_excel(r.content) if r.status_code == 200 else []
                    TER_DIAG.append(f"{month} Excel: HTTP {r.status_code}, {r.headers.get('Content-Type', '?')}, {len(r.content):,} bytes, {len(xr)} rows"
                                    + (f", columns {list(xr[0].keys())[:6]}" if xr else ""))
                    if len(xr) > len(rows):
                        rows = xr
                except Exception as e:  # noqa: BLE001
                    TER_DIAG.append(f"{month} Excel: {type(e).__name__}: {str(e)[:80]}")
            if len(rows) >= 500:
                out = {"month": month, "rows": _ter_keep(rows)}
                store.put_company(TER_KEY, out)
                return out
        return hit[1] if hit else None


def _f(v) -> Optional[float]:
    try:
        return float(str(v).replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def ter_match(rows: dict, name: str) -> Optional[dict]:
    """AMFI's TER table names schemes a little differently from its NAV file. Exact normalised name first; then the
    closest name where one starts with the other (e.g. a trailing 'Fund' or plan words). Never a loose guess."""
    n = _norm_name(name)
    if not n:
        return None
    if n in rows:
        return rows[n]
    cands = [k for k in rows if (k.startswith(n) or n.startswith(k)) and abs(len(k) - len(n)) <= 12 and min(len(k), len(n)) >= 10]
    return rows[min(cands, key=lambda k: abs(len(k) - len(n)))] if cands else None


def ter_for(s: dict) -> Optional[dict]:
    t = ter_table()
    if not t:
        return None
    hit = ter_match(t["rows"], s["name"])
    return {**hit, "month": t["month"]} if hit else None


# ------------------------------------------------------------------ fund-house big deals (NSE, kept by Smart Money)
def house_deals(amc: Optional[str], days: int = 120) -> list[dict]:
    if not amc:
        return []
    brand = re.sub(r"[^A-Z0-9]", "", re.sub(r"\b(MUTUAL FUND|MF|ASSET MANAGEMENT.*)\b", "", amc.upper()))
    if len(brand) < 3:
        return []
    since = (_today() - timedelta(days=days)).isoformat()
    out = []
    for k in store.keys_like("DEALS::20%"):
        if k[7:] < since:
            continue
        hit = store.get_company(k)
        for r in (hit[1]["rows"] if hit else []):
            ck = re.sub(r"[^A-Z0-9]", "", (r.get("client") or "").upper())
            if ck.startswith(brand) and ("MUTUALFUND" in ck or ck.endswith("MF") or "MFA" in ck):
                out.append({k2: r.get(k2) for k2 in ("date", "symbol", "name", "client", "side", "qty", "price", "value", "kind")})
    seen, uniq = set(), []
    for r in sorted(out, key=lambda r: (r["date"], r["value"] or 0), reverse=True):
        key = (r["date"], r["symbol"], r["side"], r["qty"])
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    return uniq[:40]


# ------------------------------------------------------------------ the fund page
def fund_page(code: str) -> dict:
    s = scheme(code)
    if not s:
        raise FundError("No scheme with this code in AMFI's list.")
    nav = nav_history(code)
    bidx = benchmark_for(s)
    bench, bench_note = None, None
    if bidx:
        try:
            bench = tri(bidx) or None
        except Exception as e:  # noqa: BLE001
            bench_note = f"Benchmark data did not load: {e}"
        if bench is None and not bench_note:
            bench_note = "Benchmark data did not load."
    else:
        bench_note = "No NSE index is matched to this category yet, so there is no benchmark comparison."
    periods = {}
    for label, y in (("1M", 1 / 12), ("3M", 0.25), ("6M", 0.5), ("1Y", 1), ("3Y", 3), ("5Y", 5), ("7Y", 7), ("10Y", 10)):
        f = M.period_return(nav, y)
        b = M.period_return(bench, y, end=f["to"]) if (bench and f) else None
        periods[label] = {"fund": round(f["value"] * 100, 2) if f else None, "bench": round(b["value"] * 100, 2) if b else None,
                          "from": f["from"] if f else None, "to": f["to"] if f else None, "annualised": y >= 1}
    roll = {y: M.rolling(nav, bench, y) for y in (1, 3, 5)}
    index_fund = bool(re.search(r"index fund|etf", (s.get("category") or "").lower()) or re.search(r"\bindex\b", s["name"].lower()))
    tracking = None
    if index_fund and bench:
        diffs = sorted(p["fund"] - p["bench"] for p in roll[1]["points"] if p["bench"] is not None)
        if diffs:
            tracking = {"median": round(diffs[len(diffs) // 2], 2), "worst": round(diffs[0], 2), "best": round(diffs[-1], 2),
                        "periods": len(diffs), "from": roll[1]["from"], "to": roll[1]["to"]}
    dd = M.drawdowns(nav)
    rk = M.risk(nav, bench, 5)
    t = None
    try:
        t = ter_for(s)
    except Exception:  # noqa: BLE001
        t = None
    deals = []
    try:
        deals = house_deals(s.get("amc"))
    except Exception:  # noqa: BLE001
        deals = []
    since = nav[0][0] if nav else None
    return {"scheme": s, "direct_growth": is_direct_growth(s), "history": {"from": since, "to": nav[-1][0] if nav else None, "days": len(nav)},
            "benchmark": {"index": bidx, "name": f"{bidx} TRI" if bidx else None, "from": bench[0][0] if bench else None,
                          "note": bench_note},
            "periods": periods, "rolling": roll, "index_fund": index_fund, "tracking": tracking, "growth": M.growth(nav, bench), "drawdowns": dd, "risk": rk, "ter": t,
            "deals": deals, "built": datetime.now(IST).strftime("%Y-%m-%d %H:%M")}


def sip_for(code: str, amount: float, day: int, start: str, step_up: float) -> dict:
    s = scheme(code)
    if not s:
        raise FundError("No scheme with this code in AMFI's list.")
    nav = nav_history(code)
    out = {"fund": M.sip(nav, amount, day, start, step_up)}
    bidx = benchmark_for(s)
    if bidx:
        try:
            b = tri(bidx)
            if b and out["fund"]:
                out["bench"] = M.sip(b, amount, day, start, step_up, end=out["fund"]["valued_on"])
                out["bench_name"] = f"{bidx} TRI"
        except Exception:  # noqa: BLE001
            pass
    for k in ("fund", "bench"):
        if out.get(k):
            out[k]["rows"] = out[k]["rows"][-240:]
    return out
