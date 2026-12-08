"""Phase 0 of Funds & Bonds: test every data source on five real funds before anything is built on it.

One click in Settings runs it in the background (under a minute). Each check records exactly what happened:
the address asked, the answer's status and size, how long it took and a few real rows as proof. Nothing is
filled in or guessed: a source that does not answer is reported as failed, with the reason.

The five test funds (Direct plan, Growth option):
  HDFC Flexi Cap · UTI Nifty 50 Index · Invesco India Midcap · Parag Parikh Flexi Cap · SBI Gold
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

KEY = "FUNDS::sourcecheck"
CHECK_VERSION = 15          # raise when a check changes: the Settings card then runs the check again by itself
IST = calendars.IST

AMFI_NAV_URLS = ("https://portal.amfiindia.com/spages/NAVAll.txt", "https://www.amfiindia.com/spages/NAVAll.txt")
AMFI_HISTORY_URL = "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx"
AMFI_TER_URL = "https://www.amfiindia.com/ter-of-mf-schemes"
AMFI_PORTFOLIO_URL = "https://www.amfiindia.com/online-center/portfolio-disclosure"
MFAPI_URL = "https://api.mfapi.in/mf/{code}"
NIFTY_TRI_URLS = ("https://www.niftyindices.com/Backpage/getTotalReturnIndexString",
                  "https://www.niftyindices.com/Backpage.aspx/getTotalReturnIndexString")
NIFTY_HIST_URLS = ("https://www.niftyindices.com/Backpage/getHistoricaldatatabletoString",
                   "https://www.niftyindices.com/Backpage.aspx/getHistoricaldatatabletoString")
AMFI_TER_MONTHS = "https://www.amfiindia.com/api/populate-ter-month"
AMFI_TER_DATA = "https://www.amfiindia.com/api/populate-te-rdata-revised"

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36", "Accept-Language": "en-IN,en;q=0.9"}

# name pattern, patterns that must NOT match, the index we test as its benchmark (None = no NSE index)
TEST_FUNDS = [
    {"id": "hdfc_flexi", "label": "HDFC Flexi Cap", "re": r"\bHDFC Flexi Cap\b", "not": r"", "index": "NIFTY 500"},
    {"id": "uti_nifty50", "label": "UTI Nifty 50 Index", "re": r"\bUTI\b.*\bNifty 50 Index\b", "not": r"Next|Equal|Value|Quality|Momentum",
     "index": "NIFTY 50"},
    {"id": "invesco_mid", "label": "Invesco India Midcap", "re": r"\bInvesco India Mid ?cap\b", "not": r"Large|Small", "index": "NIFTY MIDCAP 150"},
    {"id": "ppfas_flexi", "label": "Parag Parikh Flexi Cap", "re": r"\bParag Parikh Flexi Cap\b", "not": r"", "index": "NIFTY 500"},
    {"id": "sbi_gold", "label": "SBI Gold", "re": r"^SBI Gold Fund\b", "not": r"ETF", "index": None},
]

_state = {"running": False, "started": None}
_lock = threading.Lock()


# ------------------------------------------------------------------ parsing (pure, tested offline)
_DATE_FORMATS = ("%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y")


def parse_date(s: str) -> Optional[date]:
    s = (s or "").strip()
    for f in _DATE_FORMATS:
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            continue
    return None


def _num(s) -> Optional[float]:
    try:
        v = float(str(s).replace(",", "").strip())
        return v if v > 0 else None
    except (TypeError, ValueError):
        return None


def parse_navall(text: str) -> list[dict]:
    """AMFI's NAV text files. Four layouts are read:
         daily, old: Scheme Code;ISIN Growth;ISIN Reinvest;Scheme Name;Net Asset Value;Date
         daily, new: Scheme Code;ISIN Growth;ISIN Reinvest;Scheme Name;Plan;Option;Net Asset Value;Date
         history:    Scheme Code;NAV Name;Plan;Option;ISIN Growth;ISIN Reinvest;Net Asset Value;Date
         history, older: Scheme Code;Scheme Name;ISIN Growth;ISIN Reinvest;Net Asset Value;Repurchase;Sale;Date
    Lines without ';' are section headings: 'Open Ended Schemes(Equity Scheme - Mid Cap Fund)' gives the category,
    any other heading is the fund house."""
    out, category, amc = [], None, None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if ";" not in line:
            m = re.search(r"\((.+)\)\s*$", line)
            if "Schemes" in line and m:
                category = m.group(1).strip()
            else:
                amc = line
            continue
        p = [x.strip() for x in line.split(";")]
        if not p[0].isdigit():
            continue                                                     # the header row
        isin = re.compile(r"(IN[A-Z0-9]{10}|-)?")
        if len(p) >= 8 and not isin.fullmatch(p[1]) and isin.fullmatch(p[4]) and isin.fullmatch(p[5]):
            # NAV history download (2026): Scheme Code;NAV Name;Plan;Option;ISIN Growth;ISIN Reinvest;NAV;Date
            name, plan, option, nav, d = p[1], p[2], p[3], p[6], p[7]
            p = [p[0], p[4], p[5]]
        elif len(p) >= 8 and not isin.fullmatch(p[1]):
            # NAV history download (older): Scheme Code;Scheme Name;ISIN Growth;ISIN Reinvest;NAV;Repurchase;Sale;Date
            name, plan, option, nav, d = p[1], "", "", p[4], p[7]
            p = [p[0], p[2], p[3]]
        elif len(p) >= 8:
            name, plan, option, nav, d = p[3], p[4], p[5], p[6], p[7]
        elif len(p) >= 6:
            name, plan, option, nav, d = p[3], "", "", p[4], p[5]
        else:
            continue
        nv, dt = _num(nav), parse_date(d)
        if nv is None or dt is None:
            continue
        out.append({"code": p[0], "isin": p[1] if p[1] not in ("-", "") else None,
                    "isin_reinvest": p[2] if p[2] not in ("-", "") else None,
                    "name": name, "plan": plan, "option": option, "nav": nv, "date": dt.isoformat(),
                    "category": category, "amc": amc})
    return out


def is_direct_growth(r: dict) -> bool:
    text = f"{r['name']} {r.get('plan', '')} {r.get('option', '')}"
    return bool(re.search(r"\bdirect\b", text, re.I) and re.search(r"\bgrowth\b", text, re.I)
                and not re.search(r"IDCW|dividend|bonus|payout|reinvest", text, re.I))


def find_fund(rows: list[dict], spec: dict) -> Optional[dict]:
    """The Direct-Growth row of one test fund. Several hits -> the shortest name (the plain scheme, not a variant)."""
    hits = [r for r in rows if re.search(spec["re"], r["name"], re.I) and is_direct_growth(r)
            and not (spec["not"] and re.search(spec["not"], r["name"], re.I))]
    return min(hits, key=lambda r: len(r["name"])) if hits else None


def parse_mfapi(j: dict) -> dict:
    """mfapi.in scheme answer -> {name, points: [(iso date, nav)] oldest first}."""
    pts = []
    for x in (j or {}).get("data") or []:
        d, v = parse_date(x.get("date", "")), _num(x.get("nav"))
        if d and v:
            pts.append((d.isoformat(), v))
    pts.sort()
    return {"name": ((j or {}).get("meta") or {}).get("scheme_name"), "points": pts}


def parse_nifty_answer(body: str) -> list[dict]:
    """niftyindices answers a JSON list (2026), or {"d": "<the list as a string>"} (older)."""
    try:
        j = json.loads(body)
    except ValueError:
        return []
    if isinstance(j, dict):
        j = j.get("d")
        if isinstance(j, str):
            try:
                j = json.loads(j)
            except ValueError:
                return []
    return [x for x in j if isinstance(x, dict)] if isinstance(j, list) else []


def raw_lines(text: str, n: int = 6, width: int = 220) -> list[str]:
    """The first non-empty lines of an answer, shortened: proof of the format when parsing finds nothing."""
    out = []
    for line in (text or "").splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            out.append("RAW> " + line[:width])
        if len(out) >= n:
            break
    return out


def data_urls(text: str) -> list[str]:
    """Addresses in a web page or its script that look like the data call behind a table."""
    found = re.findall(r"""["'`]((?:https?://[\w.-]+)?/[\w./-]*(?:api|Api|API|ter|TER|Ter)[\w./?=&%-]*)["'`]""", text or "")
    seen, out = set(), []
    for u in found:
        if u not in seen and not u.endswith((".css", ".png", ".svg", ".ico", ".woff2")):
            seen.add(u)
            out.append(u)
    return out[:25]


# ------------------------------------------------------------------ one check = one record
def _check(cid: str, name: str, used_for: str, fn) -> dict:
    t0 = time.time()
    rec = {"id": cid, "name": name, "used_for": used_for, "status": "fail", "detail": "", "sample": [], "url": None}
    try:
        fn(rec)
    except Exception as e:  # noqa: BLE001 — every failure is reported, none stops the run
        rec["status"] = "fail"
        rec["detail"] = (rec["detail"] + " " if rec["detail"] else "") + f"Error: {type(e).__name__}: {e}"[:300]
    rec["ms"] = int((time.time() - t0) * 1000)
    return rec


def _get(url: str, **kw) -> requests.Response:
    return requests.get(url, headers={**UA, **kw.pop("headers", {})}, timeout=config.REQUEST_TIMEOUT, **kw)


def _nifty_post(urls, index: str, start: date, end: date) -> tuple[int, list[dict]]:
    """POST to niftyindices; the first address that returns rows wins. The raw answer of each try is kept."""
    s = requests.Session()
    s.headers.update(UA)
    try:
        s.get("https://www.niftyindices.com/reports/historical-data", timeout=config.REQUEST_TIMEOUT)   # cookies
    except requests.RequestException:
        pass
    cinfo = json.dumps({"name": index, "startDate": start.strftime("%d-%b-%Y"), "endDate": end.strftime("%d-%b-%Y"),
                        "indexName": index})
    raws, code = [], 0
    for url in urls:
        try:
            r = s.post(url, data=json.dumps({"cinfo": cinfo}), timeout=config.REQUEST_TIMEOUT,
                       headers={"Content-Type": "application/json; charset=UTF-8", "X-Requested-With": "XMLHttpRequest",
                                "Origin": "https://www.niftyindices.com", "Referer": "https://www.niftyindices.com/reports/historical-data"})
        except requests.RequestException as e:
            raws.append(f"{url}: {e}")
            continue
        code = r.status_code
        rows = parse_nifty_answer(r.text) if r.status_code == 200 else []
        raws.append(f"{url.split('/')[-2]}: HTTP {r.status_code}, {r.headers.get('Content-Type', '?')}, {len(r.content):,} bytes: "
                    + re.sub(r"\s+", " ", r.text[:200]))
        if rows:
            _nifty_raw[index] = " | ".join(raws)
            return code, rows
    _nifty_raw[index] = " | ".join(raws)
    return code, []


_nifty_raw: dict = {}


# ------------------------------------------------------------------ the run
def run() -> dict:
    today = datetime.now(IST).date()
    ctx: dict = {"nav_rows": [], "funds": {}}
    checks = []

    def amfi_nav(rec):
        last = None
        for url in AMFI_NAV_URLS:
            rec["url"] = url
            try:
                r = _get(url)
            except requests.RequestException as e:
                last = f"{url}: {e}"
                continue
            if r.status_code != 200 or ";" not in r.text[:5000]:
                last = f"{url}: HTTP {r.status_code}, {len(r.content):,} bytes"
                continue
            rows = parse_navall(r.text)
            ctx["nav_rows"] = rows
            newest = max((x["date"] for x in rows), default=None)
            found = {}
            for f in TEST_FUNDS:
                hit = find_fund(rows, f)
                if hit:
                    found[f["id"]] = hit
                    ctx["funds"][f["id"]] = hit
            rec["sample"] = [f"{h['name']} · code {h['code']} · NAV {h['nav']} on {h['date']}" for h in found.values()]
            missing = [f["label"] for f in TEST_FUNDS if f["id"] not in found]
            stale = [h["name"] for h in found.values() if (today - date.fromisoformat(h["date"])).days > 6]
            rec["detail"] = (f"{len(rows):,} scheme rows read, newest NAV date {newest}. "
                             f"Found {len(found)} of {len(TEST_FUNDS)} test funds (Direct, Growth).")
            if missing:
                rec["detail"] += " Not found: " + ", ".join(missing) + "."
            if stale:
                rec["detail"] += " NAV older than 6 days: " + ", ".join(stale) + "."
            rec["status"] = "pass" if not missing and not stale else "partial"
            return
        rec["detail"] = f"AMFI's NAV file did not answer. {last}"

    def mfapi(rec):
        if not ctx["funds"]:
            rec["detail"] = "Skipped: needs the scheme codes from AMFI's NAV file, which did not load."
            return
        ok, lines, agree, compared = 0, [], 0, 0
        for fid, h in ctx["funds"].items():
            rec["url"] = MFAPI_URL.format(code=h["code"])
            r = _get(rec["url"])
            if r.status_code != 200:
                lines.append(f"{h['name']}: HTTP {r.status_code}")
                continue
            got = parse_mfapi(r.json())
            pts = got["points"]
            if not pts:
                lines.append(f"{h['name']}: answered with no NAVs")
                continue
            ok += 1
            ctx.setdefault("history", {})[fid] = pts
            same_day = dict(pts).get(h["date"])
            check = "date not yet in history"
            if same_day is not None:
                compared += 1
                if abs(same_day - h["nav"]) < 0.00015:
                    agree += 1
                    check = "matches AMFI to 4 decimals"
                else:
                    check = f"DIFFERS from AMFI ({same_day} vs {h['nav']})"
            lines.append(f"{h['name']}: {len(pts):,} daily NAVs, {pts[0][0]} to {pts[-1][0]}; {h['date']} NAV {check}")
        rec["sample"] = lines
        rec["detail"] = (f"Full NAV history for {ok} of {len(ctx['funds'])} funds. Same-day NAV compared with AMFI for "
                         f"{compared} funds: {agree} identical.")
        rec["status"] = "pass" if ok == len(ctx["funds"]) and agree == compared and compared else ("partial" if ok else "fail")

    def amfi_history(rec):
        end = today - timedelta(days=1)
        start = end - timedelta(days=30)
        params = {"frmdt": start.strftime("%d-%b-%Y"), "todt": end.strftime("%d-%b-%Y")}
        rec["url"] = f"{AMFI_HISTORY_URL}?frmdt={params['frmdt']}&todt={params['todt']}"
        r = _get(AMFI_HISTORY_URL, params=params)
        rows = parse_navall(r.text) if r.status_code == 200 else []
        days = sorted({x["date"] for x in rows})
        rec["detail"] = f"HTTP {r.status_code}, {len(r.content):,} bytes, {len(rows):,} NAV rows over {len(days)} dates."
        if rows:
            rec["sample"] = [f"{x['name']} · {x['nav']} on {x['date']}" for x in rows[:3]]
        rec["status"] = "pass" if len(days) >= 10 else "fail"
        if rec["status"] == "fail":
            rec["sample"] = raw_lines(r.text, 8)
            rec["detail"] += " AMFI says the old history format was discontinued; the new site's address is wired in Phase 1 if mfapi fails."

    def ter(rec):
        """AMFI's TER page fills its table from JSON calls; the newest month with a full table is used."""
        from . import data
        rec["url"] = AMFI_TER_DATA
        t = data.ter_table(force=True)
        if not t:
            rec["detail"] = "No month with a full expense-ratio table came back."
            rec["sample"] = list(data.TER_DIAG)
            return
        lines, found = [], 0
        for f in TEST_FUNDS:
            hit = ctx["funds"].get(f["id"])
            row = data.ter_match(t["rows"], hit["name"]) if hit else None
            if row:
                found += 1
                lines.append(f"{f['label']}: Direct {row['direct']}% · Regular {row['regular']}% ({row['name']}, {row['date']})")
            else:
                lines.append(f"{f['label']}: no matching row")
        if found < len(TEST_FUNDS):                      # proof: the table's own names nearest to each missing fund
            for f in TEST_FUNDS:
                hit = ctx["funds"].get(f["id"])
                if hit and not data.ter_match(t["rows"], hit["name"]):
                    word = data._norm_name(hit["name"])[:8]
                    near = [v["name"] for k, v in t["rows"].items() if k.startswith(word)][:5]
                    lines.append(f"  near '{hit['name']}': " + (" | ".join(near) or "none"))
        rec["sample"] = lines + list(data.TER_DIAG)
        rec["detail"] = f"Month {t['month']}: {len(t['rows']):,} schemes. Test funds matched: {found} of {len(TEST_FUNDS)}."
        rec["status"] = "pass" if found == len(TEST_FUNDS) else ("partial" if found else "fail")

    def tri(rec):
        end = today - timedelta(days=1)
        start = end - timedelta(days=45)
        lines, ok = [], 0
        idx = sorted({f["index"] for f in TEST_FUNDS if f["index"]})
        for name in idx:
            rec["url"] = NIFTY_TRI_URLS[0]
            code, rows = _nifty_post(NIFTY_TRI_URLS, name, start, end)
            vals = [x for x in rows if any(k.lower().startswith("totalreturn") for k in x)]
            if vals:
                ok += 1
                k = next(k for k in vals[0] if k.lower().startswith("totalreturn"))
                lines.append(f"{name} TRI: {len(vals)} days, e.g. {vals[0].get('Date', '')} = {vals[0][k]}")
            else:
                lines.append(f"{name} TRI: no rows. RAW> {_nifty_raw.get(name, '')}")
        rec["sample"] = lines
        rec["detail"] = f"Total Return Index history for {ok} of {len(idx)} benchmarks. Invesco Midcap's own benchmark is BSE 150 MidCap TRI; the NSE mid cap index is the test stand-in."
        rec["status"] = "pass" if ok == len(idx) else ("partial" if ok else "fail")

    def deals(rec):
        from .. import flows
        if config.DEMO:
            rec["detail"] = "Demo mode is on, so NSE was not asked. Turn demo mode off to test this source."
            return
        d = flows.deals()
        rows = d.get("rows") or []
        mf = [r for r in rows if "MUTUAL FUND" in (r.get("client") or "").upper()]
        rec["url"] = "https://nsearchives.nseindia.com/content/equities/bulk.csv (and block.csv)"
        rec["detail"] = f"Latest day {d.get('date')}: {len(rows)} bulk/block deals, {len(mf)} by mutual fund houses."
        rec["sample"] = [f"{r['client']} {r['side']} {r['qty']:,.0f} {r['symbol']} at ₹{r['price']:,.2f} ({r['kind']})" for r in mf[:5]]
        rec["status"] = "pass" if rows else "fail"

    def gsec(rec):
        """NSE's 10-year G-sec index. Fixed-income indices are published as total return, so both calls are tried."""
        end = today - timedelta(days=1)
        start = end - timedelta(days=45)
        name = "NIFTY 10 YR BENCHMARK G-SEC"
        rec["url"] = NIFTY_HIST_URLS[0]
        code, rows = _nifty_post(NIFTY_HIST_URLS + NIFTY_TRI_URLS, name, start, end)
        rec["detail"] = f"{name}: {len(rows)} days."
        if rows:
            rec["sample"] = [", ".join(f"{k}={v}" for k, v in list(rows[0].items())[:8])]
        else:
            rec["sample"] = [f"RAW> {_nifty_raw.get(name, '')}"]
        rec["status"] = "pass" if rows else "fail"
        rec["detail"] += " Used for the Bond Desk yield history (CCIL data is not used without its permission)."

    checks.append(_check("amfi_nav", "AMFI daily NAV file", "Today's NAV for every scheme; scheme codes and categories", amfi_nav))
    checks.append(_check("mfapi", "mfapi.in NAV history", "Full daily NAV history (rolling returns, SIP Lab, drawdowns)", mfapi))
    checks.append(_check("amfi_history", "AMFI NAV history download", "Backup for NAV history (90 days per request)", amfi_history))
    checks.append(_check("ter", "AMFI expense ratios", "Direct and Regular expense ratios, cost in rupees", ter))
    checks.append(_check("tri", "niftyindices Total Return Index", "Benchmarks for every comparison", tri))
    checks.append(_check("deals", "NSE bulk and block deals", "Daily big-buy / big-sell alerts by fund houses", deals))
    checks.append(_check("gsec", "NSE 10-year G-sec index", "Bond Desk yield history", gsec))
    checks += holdings_checks()
    return {"version": CHECK_VERSION, "built": datetime.now(IST).strftime("%Y-%m-%d %H:%M"), "funds": [
        {"id": f["id"], "label": f["label"], **({k: ctx["funds"][f["id"]][k] for k in ("code", "name", "nav", "date", "category", "amc")}
                                               if f["id"] in ctx["funds"] else {"code": None})} for f in TEST_FUNDS],
        "checks": checks}


def _nse_ann(symbol: str) -> list:
    from .. import flows
    today = datetime.now(IST).date()
    text = flows._nse_text("https://www.nseindia.com/api/corporate-announcements",
                           {"index": "equities", "symbol": symbol, "from_date": (today - timedelta(days=200)).strftime("%d-%m-%Y"),
                            "to_date": today.strftime("%d-%m-%Y")},
                           headers={"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements"})
    got = json.loads(text) if text else []
    return got if isinstance(got, list) else (got.get("data") or [])


TEST_SCHEMES = {"ppfas": ["Parag Parikh Flexi Cap Fund"], "nippon": ["Nippon India Large Cap Fund"], "invesco": ["Invesco India Midcap Fund"],
                "hdfc": ["HDFC Flexi Cap Fund"], "sbi": ["SBI Large Cap Fund", "SBI Bluechip Fund"], "icici": ["ICICI Prudential Large Cap Fund"],
                "absl": ["Aditya Birla Sun Life Large Cap Fund", "Aditya Birla Sun Life Frontline Equity Fund"], "uti": ["UTI Flexi Cap Fund"],
                "mirae": ["Mirae Asset Large Cap Fund"], "dsp": ["DSP Flexi Cap Fund"], "tata": ["Tata Value Fund"], "motilal": ["Motilal Oswal Flexi Cap Fund"], "quant": ["quant Small Cap Fund"], "franklin": ["Franklin India Flexi Cap Fund"], "axis": [], "kotak": []}


REFERER_BONDS = "https://www.nseindia.com/market-data/bonds-traded-in-capital-market"


def holdings_checks() -> list[dict]:
    """Phase 2: one row per fund house — its file list, the newest month's file read, and one known scheme as proof."""
    from concurrent.futures import ThreadPoolExecutor
    from . import holdings as H
    from . import portfolios as P

    def one(h):
        t0 = time.time()
        hid = h["id"]
        rec = {"id": f"hold_{hid}", "name": f"Holdings — {h['label']}", "used_for": f"What {h['label']} funds hold, monthly buys and sells, Label Check",
               "status": "fail", "detail": "", "sample": [], "url": None}
        try:
            if hid in P.NOT_USED:
                rec["status"], rec["detail"] = "partial", P.NOT_USED[hid] + " Its funds show “holdings not available”."
                return rec
            sess = P._session()
            files = P.RECIPES[hid](sess, P.recent_month_ends(4))
            files = sorted([f for f in files if f.get("month")], key=lambda f: f["month"], reverse=True)
            months = sorted({f["month"] for f in files}, reverse=True)
            rec["sample"].append(f"{len(files)} monthly files listed; months {', '.join(months[:4]) or 'none'}")
            rec["sample"] += [f"  {f['month']} · {f['title'][:70]} · {f['url'][:150]}" for f in files[:3]]
            if not files:
                rec["detail"] = "The fund house's list answered but held no monthly portfolio files."
                return rec
            store.put_company(f"FUNDS::files::{hid}", {"files": files})
            blk = None
            for want in TEST_SCHEMES.get(hid) or []:
                for m in months[:2]:
                    blk, kept = P.month_holdings(hid, files, m, want, sess)
                    if blk:
                        break
                    if kept.get("error"):
                        rec["sample"].append(f"  {m}: {kept['error']}")
                if blk:
                    break
            if not blk:
                rec["status"] = "partial"
                rec["detail"] = f"Files listed for {months[0]}, but the test scheme ({', '.join(TEST_SCHEMES.get(hid) or [])}) was not found in them."
                return rec
            rows = blk["rows"]
            stocks = [r for r in rows if r["i"] and (r["i"].startswith("INE") or not r["i"].startswith("IN")) and r["q"] and r["p"] > 0
                      and not re.search(H.DERIV, (r["s"] or "") + " " + r["n"], re.I)]
            total = sum(r["p"] for r in rows if r["i"])
            rec["url"] = blk.get("url")
            rec["sample"].append(f"TEST {blk['scheme'][:80]} · as on {blk['as_of']} · {len(rows)} lines, {len(stocks)} stocks · securities {total:.2f}% of net assets")
            rec["sample"] += [f"  {r['n']} · {r['i']} · {r['ind']} · {r['q']:,.0f} shares · {r['p']:.2f}%" for r in sorted(stocks, key=lambda r: -r["p"])[:3]]
            good = len(stocks) >= 10 and 85 <= total <= 101
            rec["status"] = "pass" if good else "partial"
            rec["detail"] = (f"{months[0]}: {blk['scheme'][:60]} read — {len(stocks)} stocks, securities {total:.1f}% of net assets."
                             + ("" if good else " The total looks off, so this reading is checked again before use."))
        except Exception as e:  # noqa: BLE001
            rec["detail"] = f"Error: {type(e).__name__}: {str(e)[:200]}"
        finally:
            rec["ms"] = int((time.time() - t0) * 1000)
        return rec

    def caps():
        t0 = time.time()
        rec = {"id": "amfi_cap", "name": "AMFI large / mid / small cap list", "used_for": "Market-cap mix and Label Check",
               "status": "fail", "detail": "", "sample": [], "url": None}
        try:
            c = P.cap_list()
            if c:
                rec.update(status="pass", url=c["url"], detail=f"{len(c['ranks']):,} companies ranked, list for the six months to {c['period']}.")
                rec["sample"] = [f"{k} rank {v}" for k, v in sorted(c["ranks"].items(), key=lambda x: x[1])[:3]]
            else:
                rec["detail"] = "AMFI's half-yearly list did not download (tried .xlsx, .xls and .pdf for the last two periods)."
        except Exception as e:  # noqa: BLE001
            rec["detail"] = f"Error: {type(e).__name__}: {str(e)[:200]}"
        rec["ms"] = int((time.time() - t0) * 1000)
        return rec

    def mgr():
        t0 = time.time()
        rec = {"id": "kuvera_mgr", "name": "Fund manager names (Kuvera scheme file)", "used_for": "Fund managers and the other funds they run",
               "status": "fail", "detail": "", "sample": [], "url": None}
        try:
            from . import managers as MG
            k = MG.kuvera("INF879O01027", max_age=0)          # Parag Parikh Flexi Cap - Direct - Growth
            if k and k["managers"]:
                rec.update(status="pass", url=MG.KUVERA_URL.format(isin="INF879O01027"),
                           detail=f"{k['name']}: managers {', '.join(k['managers'])} (NAV date {k['nav_date']}).")
                rec["sample"] = [f"raw: {k['raw']}", f"risk: {k['risk']} · start {k['start']}"]
            else:
                rec["detail"] = "Kuvera's scheme file did not load or listed no manager."
        except Exception as e:  # noqa: BLE001
            rec["detail"] = f"Error: {type(e).__name__}: {str(e)[:200]}"
        rec["ms"] = int((time.time() - t0) * 1000)
        return rec

    def bnd():
        t0 = time.time()
        rec = {"id": "nse_bonds", "name": "NSE bonds traded in the cash market", "used_for": "Bond Desk: T-Bills, G-Secs, State loans, company bonds",
               "status": "fail", "detail": "", "sample": [], "url": REFERER_BONDS}
        try:
            from . import bonds as BD
            d = BD.desk(force=True)
            rows = d.get("rows") or []
            kinds = {k: sum(1 for r in rows if r["kind"] == k) for k in ("tbill", "gsec", "sdl", "corp")}
            if rows and kinds["tbill"] and kinds["corp"]:
                rec["status"] = "pass"
                rec["detail"] = f"{kinds['tbill']} T-Bills, {kinds['gsec']} G-Secs, {kinds['sdl']} State loans, {kinds['corp']} company bonds · NSE time {d.get('as_of')}."
                tb = sorted((r for r in rows if r["kind"] == "tbill" and r.get("yield") and r["days_left"] >= 30), key=lambda r: -(r.get("value") or 0))[:2]
                rec["sample"] = [f"{r['symbol']} price {r['price']} · {r['days_left']} days · yield {r['yield']}%" for r in tb]
                gs = [r for r in rows if r["kind"] in ("gsec", "sdl") and r.get("ytm") is not None][:2]
                rec["sample"] += [f"{r['symbol']} clean {r['price']} · matures {r['maturity']} (NSE quote) · YTM {r['ytm']}%" for r in gs]
                if not gs:
                    rec["sample"].append("G-Sec / SDL yield to maturity: NSE's quote data did not give maturity dates this time")
            else:
                rec["detail"] = d.get("error") or f"The list answered but looked incomplete: {kinds}."
        except Exception as e:  # noqa: BLE001
            rec["detail"] = f"Error: {type(e).__name__}: {str(e)[:200]}"
        rec["ms"] = int((time.time() - t0) * 1000)
        return rec

    with ThreadPoolExecutor(max_workers=6) as ex:
        out = list(ex.map(one, H.HOUSES))
    return out + [caps(), mgr(), bnd()]


def _worker() -> None:
    t0 = time.time()
    try:
        out = run()
        out["took_s"] = round(time.time() - t0, 1)
        store.put_company(KEY, out)
    finally:
        with _lock:
            _state["running"] = False


def start() -> dict:
    with _lock:
        if not _state["running"]:
            _state.update(running=True, started=time.time())
            threading.Thread(target=_worker, name="funds-sourcecheck", daemon=True).start()
    return status()


def status() -> dict:
    hit = store.get_company(KEY)
    return {"running": _state["running"], "started": _state["started"], "version": CHECK_VERSION, "result": hit[1] if hit else None}
