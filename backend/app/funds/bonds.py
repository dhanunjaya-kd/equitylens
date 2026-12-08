"""Bond Desk: government and company bonds that trade on NSE's cash market, with what each number means.

Source: NSE "Bonds traded in Capital Market" (api/liveBonds-traded-on-cm, type=gsec and type=bonds), kept 10 minutes.

Worked out here, only where the inputs are exact:
  * T-Bill yield     a T-Bill pays 100 at maturity and nothing before; the maturity date is in its symbol
                     (364D210127 = 364-day bill maturing 21-01-2027), so yield = (100 / price - 1) x 365 / days left
  * current yield    yearly coupon / price, for G-Secs, State loans (SDL) and company bonds
Not worked out: yield to maturity of coupon bonds. NSE's file gives no maturity day for G-Secs/SDLs (only the year in the
symbol) and no coupon frequency for company bonds, and a YTM built on a guess would look exact while not being so.
When NSE itself states a yield (bYield) it is shown as NSE's.
"""
from __future__ import annotations

import re
import threading
import time
from datetime import date, datetime
from typing import Optional

from .. import calendars, config, store

IST = calendars.IST
KEY = "BONDS::cm"
PATH = "/api/liveBonds-traded-on-cm"
REFERER = "https://www.nseindia.com/market-data/bonds-traded-in-capital-market"
_lock = threading.Lock()


def _num(v) -> Optional[float]:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace(",", "").strip()
    m = re.match(r"^(-?[\d.]+)\s*([KLC]r?)?$", s, re.I)
    if not m:
        return None
    x = float(m.group(1))
    mult = {"k": 1e3, "l": 1e5, "cr": 1e7, "c": 1e7}.get((m.group(2) or "").lower(), 1)
    return x * mult


def _date(s) -> Optional[date]:
    try:
        return datetime.strptime(str(s).strip(), "%d-%b-%Y").date()
    except (TypeError, ValueError):
        return None


def tbill_maturity(sym: str) -> Optional[tuple[int, date]]:
    """'364D210127' -> (364, 2027-01-21)."""
    m = re.match(r"^(\d{2,3})D(\d{2})(\d{2})(\d{2})$", sym or "")
    if not m:
        return None
    try:
        return int(m.group(1)), date(2000 + int(m.group(4)), int(m.group(3)), int(m.group(2)))
    except ValueError:
        return None


def coupon_year(sym: str) -> Optional[tuple[float, int]]:
    """'723GS2039' -> (7.23, 2039); '766RJ31' -> (7.66, 2031)."""
    m = re.match(r"^(\d)(\d{2})([A-Z]{2})(\d{2}|\d{4})$", sym or "")
    if not m:
        return None
    y = int(m.group(4))
    return float(f"{m.group(1)}.{m.group(2)}"), (2000 + y if y < 100 else y)


def parse_gsec(rows: list[dict], today: date) -> list[dict]:
    out = []
    for r in rows:
        ser, sym = r.get("series"), r.get("symbol") or ""
        price = _num(r.get("lastPrice")) or _num(r.get("closePrice"))
        vol = _num(r.get("quantityTraded")) or _num(r.get("totalTradedVolume")) or 0
        val = _num(r.get("totalTradedValue")) or 0
        base = {"symbol": sym, "isin": r.get("isinCode"), "issuer": (r.get("companyName") or "").strip().title(),
                "price": price, "prev": _num(r.get("previousClose")), "chg_pct": _num(r.get("pChange")), "face": _num(r.get("faceValue")) or 100,
                "qty": vol, "value": val, "high52": _num(r.get("yearHigh")), "low52": _num(r.get("yearLow"))}
        if ser == "TB":
            tm = tbill_maturity(sym)
            if not tm:
                continue
            days = (tm[1] - today).days
            y = round((100 / price - 1) * 365 / days * 100, 2) if price and days > 0 else None
            out.append({**base, "kind": "tbill", "issuer": "Government of India", "tenor": tm[0], "maturity": tm[1].isoformat(), "days_left": days,
                        "yield": y, "near": days < 30})          # a few days left: a 0.1 rupee price change moves the yield by whole percent
        elif ser in ("GS", "SG"):
            cy = coupon_year(sym)
            if not cy:
                continue
            out.append({**base, "kind": "gsec" if ser == "GS" else "sdl", "coupon": cy[0], "maturity_year": cy[1],
                        "current_yield": round(cy[0] / price * 100, 2) if price else None})
    return out


def parse_corp(rows: list[dict], today: date) -> list[dict]:
    out = []
    for r in rows:
        price = _num(r.get("ltP")) or _num(r.get("close"))
        face = _num(r.get("face_value"))
        cpn = _num(r.get("coupr"))
        mat = _date(r.get("maturity_date"))
        ny = _num(r.get("bYield"))
        out.append({"kind": "corp", "symbol": r.get("symbol"), "isin": r.get("isin"), "series": r.get("series"),
                    "issuer": issuer_of(r.get("symbol") or ""), "coupon": cpn, "face": face, "price": price,
                    "chg_pct": _num(r.get("per")), "qty": _num(r.get("qtycsv")) or _num(r.get("qty")) or 0,
                    "value": _num(r.get("trdValcsv")) or _num(r.get("trdVal")) or 0,
                    "maturity": mat.isoformat() if mat else None, "days_left": (mat - today).days if mat else None,
                    "rating": r.get("credit_rating"), "agency": r.get("rating_agency"),
                    "current_yield": round(cpn * face / 100 / price * 100, 2) if (cpn and face and price) else None,
                    "nse_yield": ny if ny else None})
    return out


def issuer_of(sym: str) -> str:
    """'871REC28' -> 'REC'. The short name NSE uses in the symbol; the full name is not in this file."""
    m = re.match(r"^\d{2,4}([A-Z&]+?)\d{2,4}[A-Z]*$", sym)
    return m.group(1) if m else sym


ALT = "https://www.nseindia.in"      # NSE's site was seen redirecting here (Dec 2026)


def _get(kind: str) -> dict:
    """NSE's usual address first (the app's shared cookie session); if that fails, NSE's .in address with a fresh session."""
    from .. import terminal as T
    try:
        return T._nse(PATH, {"type": kind}, f"bonds_{kind}", REFERER)
    except Exception as first:  # noqa: BLE001
        import requests
        s = requests.Session()
        s.headers.update(calendars._NSE_HEADERS)
        try:
            s.get(f"{ALT}/market-data/bonds-traded-in-capital-market", timeout=config.REQUEST_TIMEOUT)
            r = s.get(f"{ALT}{PATH}", params={"type": kind}, headers={"Referer": f"{ALT}/market-data/bonds-traded-in-capital-market"},
                      timeout=config.REQUEST_TIMEOUT)
            if r.status_code == 200 and r.text.lstrip().startswith("{"):
                return r.json()
            raise RuntimeError(f"{first}; {ALT} answered HTTP {r.status_code}")
        except requests.RequestException as e:
            raise RuntimeError(f"{first}; {ALT} not reachable: {type(e).__name__}") from e


# ------------------------------------------------------------------ yield to maturity of G-Secs and State loans
def _d360(a: date, b: date) -> int:
    """30/360 day count, the Indian G-Sec convention for accrued interest."""
    d1, d2 = min(a.day, 30), b.day
    if d1 == 30 and d2 == 31:
        d2 = 30
    return (b.year - a.year) * 360 + (b.month - a.month) * 30 + (d2 - d1)


def _months_back(d: date, m: int) -> date:
    y, mo = divmod(d.month - 1 - m, 12)
    y += d.year
    mo += 1
    for day_ in (d.day, 30, 29, 28):
        try:
            return date(y, mo, day_)
        except ValueError:
            continue
    return date(y, mo, 28)


def ytm(clean: float, coupon: float, maturity: date, settle: date) -> Optional[dict]:
    """Yield to maturity for a half-yearly coupon bond quoted per Rs 100 at a clean price (accrued interest added on top,
    as G-Sec trades settle). Returns the yield (% a year, half-yearly compounding) and the accrued interest used."""
    if not clean or clean <= 0 or maturity <= settle:
        return None
    k = 0
    while _months_back(maturity, 6 * (k + 1)) > settle:
        k += 1
    nxt = _months_back(maturity, 6 * k)                   # next coupon date on or after settlement
    prev = _months_back(maturity, 6 * (k + 1))
    n = k + 1                                              # coupons still to come
    half = coupon / 2
    accrued = half * _d360(prev, settle) / 180
    dirty = clean + accrued
    f = _d360(settle, nxt) / 180

    def price(y: float) -> float:
        r = 1 + y / 2
        return sum(half / r ** (f + i) for i in range(n)) + 100 / r ** (f + n - 1)

    lo, hi = -0.5, 2.0
    if not (price(hi) <= dirty <= price(lo)):
        return None
    for _ in range(100):
        mid = (lo + hi) / 2
        if price(mid) > dirty:
            lo = mid
        else:
            hi = mid
    return {"ytm": round((lo + hi) / 2 * 100, 2), "accrued": round(accrued, 4), "next_coupon": nxt.isoformat()}


def maturity_of(symbol: str, series: str, isin: Optional[str]) -> Optional[date]:
    """Exact maturity day from NSE's own quote data for the security; kept for good (it never changes)."""
    key = f"BONDS::mat::{isin or symbol}"
    hit = store.get_company(key)
    if hit and hit[1].get("d"):
        return date.fromisoformat(hit[1]["d"])
    import requests
    for host in ("https://www.nseindia.com", ALT):
        try:
            sess = requests.Session()
            sess.headers.update(calendars._NSE_HEADERS)
            sess.get(f"{host}/get-quotes/bonds?symbol={symbol}&series={series}", timeout=config.REQUEST_TIMEOUT)
            r = sess.get(f"{host}/api/NextApi/apiClient/GetQuoteApi", timeout=config.REQUEST_TIMEOUT,
                         params={"functionName": "getSymbolData", "marketType": "N", "series": series, "symbol": symbol},
                         headers={"Referer": f"{host}/get-quotes/bonds?symbol={symbol}&series={series}"})
            m = re.search(r'"maturityDate"\s*:\s*"(\d{1,2}-[A-Za-z]{3}-\d{4})', r.text or "")
            if r.status_code == 200 and m:
                d = datetime.strptime(m.group(1), "%d-%b-%Y").date()
                store.put_company(key, {"d": d.isoformat(), "src": host})
                return d
        except Exception:  # noqa: BLE001
            continue
    return None


def add_ytm(rows: list[dict], today: date, limit: int = 120) -> None:
    from concurrent.futures import ThreadPoolExecutor
    todo = [r for r in rows if r["kind"] in ("gsec", "sdl") and r.get("qty") and r.get("price") and r.get("coupon")][:limit]
    with ThreadPoolExecutor(max_workers=4) as ex:
        mats = list(ex.map(lambda r: maturity_of(r["symbol"], "GS" if r["kind"] == "gsec" else "SG", r.get("isin")), todo))
    for r, m in zip(todo, mats):
        if not m:
            continue
        r["maturity"] = m.isoformat()
        r["days_left"] = (m - today).days
        y = ytm(r["price"], r["coupon"], m, today)
        if y:
            r.update(ytm=y["ytm"], accrued=y["accrued"], next_coupon=y["next_coupon"])


def fetch() -> dict:
    today = datetime.now(IST).date()
    g = _get("gsec")
    c = _get("bonds")
    rows = parse_gsec(g.get("data") or [], today) + parse_corp(c.get("data") or [], today)
    try:
        add_ytm(rows, today, limit=60)
    except Exception:  # noqa: BLE001 - the list is still useful without yields
        pass
    return {"rows": rows, "as_of": g.get("timestamp") or g.get("timeStamp") or c.get("timeStamp"),
            "market": (g.get("marketStatus") or {}).get("marketStatusMessage"), "built": datetime.now(IST).strftime("%Y-%m-%d %H:%M")}


def desk(force: bool = False) -> dict:
    hit = store.get_company(KEY)
    if hit and not force and time.time() - hit[0] < 600:
        return hit[1]
    with _lock:
        hit = store.get_company(KEY)
        if hit and not force and time.time() - hit[0] < 600:
            return hit[1]
        try:
            out = fetch()
        except Exception as e:  # noqa: BLE001
            if hit:
                return {**hit[1], "stale": f"NSE did not answer just now ({str(e)[:120]}); showing the copy from {hit[1].get('built')}."}
            return {"rows": [], "error": f"NSE's bond list did not load: {str(e)[:200]}"}
        store.put_company(KEY, out)
        return out
