"""Where each fund house keeps its monthly portfolio files, and the holdings read from them (Funds & Bonds, Phase 2).

Every recipe below was found by opening the fund house's own disclosure page and watching how the page loads its
file list. Nothing is scraped from third parties: each holding comes from the fund house's own file, and the
file's address is shown on the fund page.

  house     how the file list is found                                         file
  PPFAS     the portfolio-disclosure page lists every month                   one .xls, all schemes
  Nippon    month-end file name NIMF-MONTHLY-PORTFOLIO-DD-Mon-YY.xls           one .xls, all schemes (a sheet each)
  Invesco   /api/CompleteMonthlyHoldings?year=YYYY&classification=equity       one .xlsx per scheme per month
  HDFC      cms.hdfcfund.com …/disclosures/monthfortportfolio (type=monthly)   one .xlsx per scheme
  SBI       POST /ajaxcall/CMS/GetSchemePortfolioSheets {PSYear, PSMonth}      "All Schemes Monthly Portfolio" .xlsx
  ICICI     POST apimf.icicipruamc.com/nms/v1/downloads/files (category)       one .zip of .xlsx (a file per scheme)
  ABSL      /postlogin/CustomApi/Resources/FactsheetAccordionById (portfolio)  one .zip per month
  UTI       /api/get-consolidate-portfolio-disclosure?year=YYYY&month=Month    one .zip per month
  Mirae     POST /AjaxService/GetDownloadsData {modulename: portfolio_tab1}    one .xlsx per scheme per month
  DSP       the portfolio-disclosures page (month-end files)                   one .zip per month
  Axis      file list needs a sign-in token and comes back encrypted          not used
  Kotak     site answers automated requests with a CAPTCHA                     not used (CAPTCHAs are never bypassed)
"""
from __future__ import annotations

import calendar
import io
import json
import re
import threading
import time
import zipfile
from datetime import date, datetime
from typing import Optional
from urllib.parse import quote, unquote

import requests

from .. import calendars, config, store
from . import holdings as H
from . import sectors as SECT

IST = calendars.IST
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept-Language": "en-IN,en;q=0.9"}
MONTH_NAMES = [calendar.month_name[i] for i in range(1, 13)]


class Unavailable(Exception):
    pass


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update(UA)
    return s


def _req(s: requests.Session, url: str, method: str = "GET", **kw) -> requests.Response:
    """A fund house's site sometimes drops a connection mid-way ("forcibly closed by the remote host"): try twice more."""
    timeout = kw.pop("timeout", config.REQUEST_TIMEOUT)
    for attempt in range(3):
        try:
            return s.request(method, url, timeout=timeout, **kw)
        except (requests.ConnectionError, requests.exceptions.ChunkedEncodingError):
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


def _ym(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def recent_month_ends(n: int = 4, today: Optional[date] = None) -> list[date]:
    return H.month_ends(n, today or datetime.now(IST).date())


def _month_of(*texts: str) -> Optional[str]:
    for t in texts:
        d = H.text_date(t or "")
        if d:
            return _ym(d)
    return None


# ------------------------------------------------------------------ one recipe per fund house: month -> files
# Each returns a list of {"month": "YYYY-MM", "url", "title"}; "per_scheme": True when each file holds one scheme.

def _ppfas(s, months):
    r = _req(s, "https://amc.ppfas.com/downloads/portfolio-disclosure/")
    out = []
    for l in H.file_links(r.text, r.url):
        name = l["url"].split("?")[0].rsplit("/", 1)[-1]
        if re.match(r"PPFAS_Monthly_Portfolio_Report_", name, re.I):
            out.append({"month": _month_of(name), "url": l["url"], "title": name})
    if not out:
        for d in months:
            u = H.fill_template("https://amc.ppfas.com/downloads/portfolio-disclosure/{YYYY}/PPFAS_Monthly_Portfolio_Report_{Month}_{DD}_{YYYY}.xls", d)
            out.append({"month": _ym(d), "url": u, "title": u.rsplit("/", 1)[-1], "guess": True})
    return out


def _nippon(s, months):
    out = []
    try:
        r = _req(s, "https://mf.nipponindiaim.com/investor-service/downloads/factsheet-portfolio-and-other-disclosures")
        for l in H.file_links(r.text, r.url):
            name = l["url"].rsplit("/", 1)[-1]
            if re.match(r"NIMF-MONTHLY-PORTFOLIO-", name, re.I):
                out.append({"month": _month_of(name), "url": l["url"], "title": name})
    except requests.RequestException:
        pass
    have = {x["month"] for x in out}
    for d in months:
        if _ym(d) not in have:
            for tpl in ("NIMF-MONTHLY-PORTFOLIO-{DD}-{Mon}-{YY}.xls", "NIMF-MONTHLY-PORTFOLIO-{DD}-{Month}-{YY}.xls"):
                out.append({"month": _ym(d), "url": "https://mf.nipponindiaim.com/InvestorServices/FactsheetsDocuments/" + H.fill_template(tpl, d),
                            "title": "monthly portfolio", "guess": True})
    return out


def _invesco(s, months):
    out = []
    for y in sorted({d.year for d in months}, reverse=True):
        r = _req(s, f"https://www.invescomutualfund.com/api/CompleteMonthlyHoldings?year={y}&classification=equity",
                 headers={"Accept": "application/json", "Referer": "https://www.invescomutualfund.com/literature-and-form?tab=Complete"})
        for row in r.json() or []:
            for i, mon in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")):
                u = (row.get(f"{mon}Url") or "").strip()
                if u:
                    if u.startswith("/"):
                        u = "https://www.invescomutualfund.com" + u
                    out.append({"month": f"{y}-{i + 1:02d}", "url": u, "title": row.get("Name") or "", "scheme": row.get("Name")})
    return out


def _hdfc(s, months):
    """The site POSTs a form (year, type=monthly, month=1..12) to monthfortportfolio for each month; a plain GET always
    answers with the newest month only."""
    base = "https://cms.hdfcfund.com/en/hdfc/api/v2/disclosures/monthfortportfolio"
    hdr = {"Accept": "application/json", "Origin": "https://www.hdfcfund.com", "Referer": "https://www.hdfcfund.com/"}
    out, have = [], set()

    def take(j):
        for f in ((j.get("data") or {}).get("files") or []):
            t = f.get("title") or ""
            u = (f.get("file") or {}).get("url")
            m = re.match(r"Monthly (.+?) - (\d{1,2} \w+ \d{4})", t)
            if u and m and (f.get("extension") or "xlsx").lower().startswith("xls"):
                mm = _month_of(m.group(2))
                if mm and (mm, u) not in have:
                    have.add((mm, u))
                    out.append({"month": mm, "url": u, "title": t, "scheme": m.group(1)})

    for d in months:
        try:
            j = _req(s, base, "POST", headers=hdr, files={"year": (None, str(d.year)), "type": (None, "monthly"),
                                                           "month": (None, str(d.month))}).json()
        except (requests.RequestException, ValueError):
            continue
        take(j)
    if not out:                                            # the newest month, as the page shows it on first load
        take(_req(s, base + "?year=0&type=monthly&month=0", headers=hdr).json())
    return out


def _tata(s, months):
    """One workbook a month (a sheet per scheme), linked from the portfolio page's own HTML."""
    r = _req(s, "https://www.tatamutualfund.com/schemes-related/portfolio", headers={"Accept": "text/html"})
    out, seen = [], set()
    for m in re.finditer(r"(?:https://www\.tatamutualfund\.com)?/system/files/[^\"'\\ ]*?Monthly%20Portfolio%20as%20on[^\"'\\ ]*?\.xlsx", r.text):
        u = m.group(0)
        u = u if u.startswith("http") else "https://www.tatamutualfund.com" + u
        name = unquote(u.rsplit("/", 1)[-1])
        mm = _month_of(re.sub(r"(\d+)(st|nd|rd|th)\b", r"\1", name))
        if mm and u not in seen:
            seen.add(u)
            out.append({"month": mm, "url": u, "title": name})
    return out


def _motilal(s, months):
    """The downloads page's own search API; the monthly file is 'Scheme Portfolio Details <Month> <Year>' (a sheet per
    scheme). The fortnightly reports hold debt schemes only and are skipped."""
    base = "https://www.motilaloswalmf.com"
    j = _req(s, base + "/content/aem-cloud-dept-backend-motilal-oswal/api/search-documents.json",
             params={"year": "", "category": "month end portfolio", "month": "", "type": "mf"},
             headers={"Accept": "application/json", "Referer": base + "/downloads/scheme-portfolio-details"}).json()
    out = []
    for d in j.get("results") or []:
        t, path = d.get("title") or "", d.get("path") or ""
        if not re.search(r"scheme portfolio details", t, re.I) or not path.lower().endswith((".xlsx", ".xls")):
            continue
        mm = _month_of(re.sub(r"(?i)^copy of\s+", "", t))
        if mm:
            out.append({"month": mm, "url": base + quote(path), "title": t})
    return out


def _quant(s, months):
    """The statutory-disclosures page asks displaydisclouser2 for one month (id = month number, tab = year) and gets a
    list of links, one .xlsx per scheme."""
    base = "https://quantmutual.com"
    out = []
    for d in months:
        try:
            j = _req(s, base + "/statutorydisclosures.aspx/displaydisclouser2", "POST",
                     headers={"Content-Type": "application/json; charset=utf-8", "Accept": "application/json",
                              "X-Requested-With": "XMLHttpRequest", "Referer": base + "/statutory-disclosures"},
                     data=json.dumps({"id": str(d.month), "cat": "MONTHLY PORTFOLIO - FUND - WISE", "tab": str(d.year)})).json()
        except (requests.RequestException, ValueError):
            continue
        for href, title in re.findall(r"href=['\"]([^'\"]+\.xlsx?)['\"][^>]*>([^<]+)", j.get("d") or ""):
            out.append({"month": _ym(d), "url": base + quote(href) if href.startswith("/") else href, "title": title.strip(),
                        "scheme": title.strip()})
    return out


def _franklin(s, months):
    """The reports page's literature JSON lists 'MONTHLY-PORTFOLIO-DSCLR' records (one workbook a month, a sheet per
    scheme). The record's link is a page route; the file itself is served under /download + that path."""
    base = "https://www.franklintempletonindia.com"
    j = _req(s, base + "/api/literature/v1/responseLitJson", params={"type": "report"},
             headers={"Accept": "application/json", "Referer": base + "/reports"}).json()
    out, seen, stack = [], set(), [j]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            if x.get("id") == "MONTHLY-PORTFOLIO-DSCLR" and x.get("literatureHref") and x.get("frkReferenceDate"):
                href = x["literatureHref"]
                if href not in seen and re.search(r"\.xlsx?$", href, re.I):
                    seen.add(href)
                    out.append({"month": x["frkReferenceDate"][:7], "url": base + "/download" + quote(href),
                                "title": x.get("dctermsTitle") or href.rsplit("/", 1)[-1]})
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)
    return sorted(out, key=lambda f: f["month"], reverse=True)


def _sbi(s, months):
    out = []
    for d in months:
        r = _req(s, "https://www.sbimf.com/ajaxcall/CMS/GetSchemePortfolioSheets", "POST",
                 headers={"Content-Type": "application/json;charset=utf-8", "X-Requested-With": "XMLHttpRequest",
                          "Referer": "https://www.sbimf.com/portfolios"},
                 data=json.dumps({"FundId": 0, "PSYear": str(d.year), "PSMonth": MONTH_NAMES[d.month - 1], "PSFrequency": "Monthly"}))
        for l in H.file_links(r.text, "https://www.sbimf.com/"):
            if re.search(r"all-schemes-monthly-portfolio", l["url"], re.I):
                out.append({"month": _ym(d), "url": l["url"], "title": l["text"] or l["url"].rsplit("/", 1)[-1]})
                break
    return out


def _icici(s, months):
    hdr = {"Content-type": "application/json", "sourceUrl": "DOWNLOADS", "env": "api", "Origin": "https://www.icicipruamc.com",
           "Referer": "https://www.icicipruamc.com/media-center/downloads"}
    body = {"categoryId": "26a073d7-08d2-4a95-95fa-f83a4ee51e40", "schemeCategory": "", "userType": "Investor", "fileType": "All",
            "page": "1", "size": "8", "filter": [], "categoryName": "Monthly Portfolio Disclosures"}
    j = _req(s, "https://apimf.icicipruamc.com/nms/v1/downloads/files", "POST", headers=hdr, data=json.dumps(body)).json()
    out = []
    for f in (((j.get("success") or {}).get("data") or {}).get("files") or []):
        t = (f.get("title") or {}).get("text") or ""
        u = f.get("url") or ""
        if u and re.search(r"\.zip$|\.xlsx?$", u, re.I):
            out.append({"month": _month_of(t), "url": "https://www.icicipruamc.com/blob" + quote(u), "title": t})
    return out


def _absl(s, months):
    u = ("https://mutualfund.adityabirlacapital.com/postlogin/CustomApi/Resources/FactsheetAccordionById?"
         "id=3ccab227-9de5-4494-b78d-2b4f7c0c054a&ctype=%2Fsitecore%2Fcontent%2FRoot%2FBSL%2FLibrary%2FLists%2FFAQ%2FCustomer%20Types%2FIndividual&month=%20&year=0")
    j = _req(s, u, headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json",
                            "Referer": "https://mutualfund.adityabirlacapital.com/forms-and-downloads/portfolio"}).json()
    out = []
    for a in (j.get("AccordionList") or []):
        link, t = a.get("pdfUrl") or "", a.get("ResourceLink") or ""
        if re.search(r"monthly-portfolio/", link, re.I) and re.search(r"\.(zip|xlsx?)$", link, re.I) and re.search(r"monthly portfolio", t, re.I):
            # the CDN copy (abcscprod.azureedge.net) refuses some connections; the site serves the same file
            link = re.sub(r"^https?://[^/]+(/-/media/)", r"https://mutualfund.adityabirlacapital.com\1", link)
            out.append({"month": _month_of(t, link.rsplit("/", 1)[-1]), "url": link, "title": t})
    return out


def _uti(s, months):
    out = []
    for d in months:
        r = _req(s, f"https://www.utimf.com/api/get-consolidate-portfolio-disclosure?year={d.year}&month={MONTH_NAMES[d.month - 1]}",
                 headers={"Accept": "application/json", "Referer": "https://www.utimf.com/downloads/consolidate-all-portfolio-disclosure"})
        for row in (r.json() or {}).get("rows") or []:
            u = row.get("doc") or row.get("url")
            if u:
                out.append({"month": _ym(d), "url": u, "title": row.get("name") or ""})
    return out


def _mirae(s, months):
    r = _req(s, "https://www.miraeassetmf.co.in/AjaxService/GetDownloadsData", "POST",
             headers={"Content-Type": "application/json;charset=utf-8", "X-Requested-With": "XMLHttpRequest",
                      "Referer": "https://www.miraeassetmf.co.in/downloads/portfolios"},
             data=json.dumps({"request": {"modulename": "portfolio_tab1", "pgno": 1, "pgsize": 400}}))
    out = []
    for row in (r.json() or {}).get("Data") or []:
        t, u = row.get("Title") or "", row.get("URL") or ""
        m = re.search(r"as on (.+?) for (.+)$", t, re.I)
        if u and m:
            out.append({"month": _month_of(m.group(1)), "url": "https://www.miraeassetmf.co.in" + u if u.startswith("/") else u,
                        "title": t, "scheme": m.group(2).strip()})
    return out


def _dsp(s, months):
    r = _req(s, "https://www.dspim.com/mandatory-disclosures/portfolio-disclosures")
    out = []
    for l in H.file_links(r.text, r.url):
        name = l["url"].split("?")[0].rsplit("/", 1)[-1]
        if re.search(r"month[-_ ]?end", name, re.I) and not re.search(r"fof|debt|fortnight", name, re.I):
            out.append({"month": _month_of(name), "url": l["url"], "title": name})
    return out


RECIPES = {"ppfas": _ppfas, "nippon": _nippon, "invesco": _invesco, "hdfc": _hdfc, "sbi": _sbi, "icici": _icici,
           "absl": _absl, "uti": _uti, "mirae": _mirae, "dsp": _dsp, "tata": _tata, "motilal": _motilal, "quant": _quant, "franklin": _franklin}
PER_SCHEME = {"invesco", "hdfc", "mirae", "quant"}
NOT_USED = {"axis": "Axis MF's file list needs a sign-in token and comes back encrypted, so it is not read.",
            "kotak": "Kotak MF's website answers automated requests with a CAPTCHA page, and EquityLens never gets around CAPTCHAs.",
            "bandhan": "Bandhan MF lists its portfolio files only through an encrypted website service, so it is not read."}
BRANDS = [("ppfas", r"ppfas|parag parikh"), ("nippon", r"nippon"), ("invesco", r"invesco"), ("hdfc", r"^hdfc"), ("sbi", r"^sbi"),
          ("icici", r"icici"), ("absl", r"aditya birla"), ("uti", r"^uti"), ("mirae", r"mirae"), ("dsp", r"^dsp"),
          ("tata", r"^tata"), ("motilal", r"motilal"), ("quant", r"^quant"), ("franklin", r"franklin"), ("axis", r"^axis"), ("kotak", r"kotak"), ("bandhan", r"bandhan|^idfc")]


def house_of(amc: str) -> Optional[str]:
    a = (amc or "").lower().strip()
    return next((h for h, rx in BRANDS if re.search(rx, a)), None)


def house_label(h: str) -> str:
    return next((x["label"] for x in H.HOUSES if x["id"] == h), h)


# ------------------------------------------------------------------ scheme names
_PLAN = r"\b(direct|regular|plan|growth|option|idcw|dividend|payout|reinvest(ment)?|bonus|retail|institutional|formerly.*|erstwhile.*)\b"


def norm_scheme(name: str) -> str:
    n = (name or "").lower()
    n = re.sub(r"\(.*?\)", " ", n)
    n = re.sub(r"^\s*scheme\s*:\s*", "", n)
    parts = [x for x in re.split(r"\s+-\s+", n) if x.strip()]
    plan = r"\s*((direct|regular|growth|idcw|dividend|bonus|payout|reinvestment|option|plan|retail|institutional)\b[\s\w]*)$"
    n = " ".join(x for i, x in enumerate(parts) if i == 0 or not re.fullmatch(plan, x))
    n = n.replace("&", " and ").replace("large cap", "largecap").replace("mid cap", "midcap").replace("small cap", "smallcap") \
        .replace("flexi cap", "flexicap").replace("multi cap", "multicap").replace("blue chip", "bluechip")
    n = re.sub(_PLAN, " ", n)
    n = re.sub(r"\b(fund|scheme|the|an|open ended|nippon india|india)\b", " ", n)
    return re.sub(r"[^a-z0-9]+", " ", n).strip()


def _brand_words(h: str) -> set[str]:
    return {"ppfas": {"parag", "parikh", "ppfas"}, "nippon": {"nippon"}, "invesco": {"invesco"}, "hdfc": {"hdfc"}, "sbi": {"sbi"},
            "icici": {"icici", "prudential"}, "absl": {"aditya", "birla", "sun", "life"}, "uti": {"uti"}, "mirae": {"mirae", "asset"},
            "dsp": {"dsp"}, "tata": {"tata"}, "motilal": {"motilal", "oswal"}, "quant": {"quant"}, "franklin": {"franklin", "templeton", "india"}}.get(h, set())


def match_score(a: str, b: str, house: str = "") -> float:
    """How well two scheme names agree, ignoring plan words and the fund house's own name (1 = same words)."""
    skip = _brand_words(house)
    wa = set(norm_scheme(a).split()) - skip
    wb = set(norm_scheme(b).split()) - skip
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def best_block(blocks: list[dict], name: str, house: str) -> Optional[dict]:
    scored = sorted(((match_score(b["scheme"], name, house), len(b["holdings"]), b) for b in blocks), key=lambda x: (-x[0], -x[1]))
    if scored and scored[0][0] >= 0.75:
        return scored[0][2]
    return None


# ------------------------------------------------------------------ files -> holdings (kept per house and month)
_locks: dict[str, threading.Lock] = {}
_glock = threading.Lock()


def _lock(k: str) -> threading.Lock:
    with _glock:
        return _locks.setdefault(k, threading.Lock())


def _compact(b: dict) -> dict:
    rows = [{"n": x["name"][:90], "i": x["isin"], "ind": SECT.normalize(x["industry"])[:60], "q": x["qty"], "v": x["value"], "p": x["pct"],
             "s": (x["section"] or "")[:50]} for x in b["holdings"]]
    return {"scheme": b["scheme"][:120], "as_of": b["as_of"].isoformat() if b["as_of"] else None, "rows": rows}


def _download(s, url: str) -> bytes:
    for attempt in range(3):
        try:
            return _download_once(s, url)
        except (requests.ConnectionError, requests.exceptions.ChunkedEncodingError) as e:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
        except Exception as e:  # noqa: BLE001 - urllib3 drops mid-body come through as ProtocolError
            if attempt == 2 or "ProtocolError" not in type(e).__name__ + str(e)[:80]:
                raise
            time.sleep(2 * (attempt + 1))
    raise Unavailable("the file did not download")


def _download_once(s, url: str) -> bytes:
    r = _req(s, url, stream=True, timeout=max(config.REQUEST_TIMEOUT, 90))
    if r.status_code != 200:
        raise Unavailable(f"the file answered HTTP {r.status_code}")
    data = r.raw.read(H.MAX_FILE + 1, decode_content=True)
    if len(data) > H.MAX_FILE:
        raise Unavailable("the file is larger than 80 MB")
    if data[:15].lower().startswith((b"<!doctype", b"<html")) and b"<table" not in data[:400000].lower():
        raise Unavailable("the address returned a web page, not a spreadsheet")
    return data


def _read(content: bytes, want: Optional[str], house: str) -> list[dict]:
    """Scheme blocks from a file. For a zip of many workbooks, only members whose name looks like the wanted scheme
    are opened first (ICICI's zip holds 150 files); if none match, every member is read."""
    if want and content[:2] == b"PK":
        try:
            zf = zipfile.ZipFile(io.BytesIO(content))
            members = [n for n in zf.namelist() if re.search(r"\.(xlsx?|xlsm)$", n, re.I)]
        except zipfile.BadZipFile:
            members = []
        if members and not any(n.startswith("xl/") for n in zf.namelist()):  # noqa: F821 — zf exists when members is set
            scored = sorted(members, key=lambda n: -match_score(n.rsplit("/", 1)[-1].rsplit(".", 1)[0], want, house))
            top = [n for n in scored if match_score(n.rsplit("/", 1)[-1].rsplit(".", 1)[0], want, house) >= 0.5][:3]
            blocks = []
            for n in top:
                blocks += H.parse_book([(f"{n} › {sh}", g) for sh, g in H.grids_from_file(zf.read(n), n)])
            if best_block(blocks, want, house):
                return blocks
    return H.parse_book(H.grids_from_file(content))


def month_holdings(house: str, files: list[dict], month: str, want: str, s=None) -> tuple[Optional[dict], dict]:
    """The wanted scheme's block for one month, from the store or by downloading the month's file(s)."""
    key = f"FUNDS::hold::v{PARSE_V}::{house}::{month}"
    s = s or _session()
    with _lock(key):
        hit = store.get_company(key)
        kept = hit[1] if hit else {"schemes": {}, "files": {}, "read": []}
        for nm, blk in kept["schemes"].items():
            if match_score(blk["scheme"], want, house) >= 0.75:
                return blk, kept
        cands = [f for f in files if f["month"] == month]
        if house in PER_SCHEME:
            cands = sorted(cands, key=lambda f: -match_score(f.get("scheme") or f["title"], want, house))
            cands = [f for f in cands if match_score(f.get("scheme") or f["title"], want, house) >= 0.6][:2]
        else:
            cands = [f for f in cands if f["url"] not in kept["read"]][:2]
        err = None
        for f in cands:
            try:
                content = _download(s, f["url"])
                blocks = _read(content, want if house not in PER_SCHEME else None, house)
            except (requests.RequestException, Unavailable, zipfile.BadZipFile, ValueError, KeyError) as e:
                err = f"{type(e).__name__}: {e}"[:200]
                continue
            except Exception as e:  # noqa: BLE001 — a damaged workbook must not stop the page
                err = f"{type(e).__name__}: {e}"[:200]
                continue
            if house in PER_SCHEME and f.get("scheme") and blocks:
                # a file holds one scheme: the fund house's own list names it, whatever the title row inside says
                main = max(blocks, key=lambda b: len(b["holdings"]))
                if match_score(main["scheme"], f["scheme"], house) < 0.75:
                    main["scheme"] = f["scheme"]
                blocks = [main]
            for b in blocks:
                if b["holdings"]:
                    kept["schemes"][norm_scheme(b["scheme"])[:80] or b["sheet"][:80]] = _compact(b) | {"url": f["url"]}
            if house not in PER_SCHEME and not (content[:2] == b"PK" and want and len(blocks) < 6):
                kept["read"].append(f["url"])
            store.put_company(key, kept)
            for nm, blk in kept["schemes"].items():
                if match_score(blk["scheme"], want, house) >= 0.75:
                    return blk, kept
        kept["error"] = err
        return None, kept


def file_list(house: str) -> list[dict]:
    """The house's monthly files for the last few months (kept 12 hours)."""
    key = f"FUNDS::files::{house}"
    hit = store.get_company(key)
    if hit and time.time() - hit[0] < 12 * 3600 and hit[1].get("files"):
        return hit[1]["files"]
    with _lock(key):
        s = _session()
        files = RECIPES[house](s, recent_month_ends(4))
        files = [f for f in files if f.get("month")]
        files.sort(key=lambda f: f["month"], reverse=True)
        store.put_company(key, {"files": files})
        return files


# ------------------------------------------------------------------ market-cap classes (AMFI's half-yearly list)
CAP_KEY = "FUNDS::amficap"


def _cap_candidates(today: date) -> list[tuple[str, date]]:
    out = []
    for y in (today.year, today.year - 1):
        for mo, dd in ((12, 31), (6, 30)):
            d = date(y, mo, dd)
            if d < today:
                out.append((f"AverageMarketCapitalization{dd}{calendar.month_abbr[mo]}{y}", d))
    return sorted(out, key=lambda x: x[1], reverse=True)


def parse_cap_text(text: str) -> dict:
    """AMFI's list as text ('Sr. No.  Company name  ISIN …', one company a row) -> {ISIN: rank}. A PDF's text can break
    a row over lines, so each ISIN takes the nearest serial number written before it in the same row."""
    ranks: dict[str, int] = {}
    last = 0
    for m in re.finditer(r"\bINE[A-Z0-9]{9}\b", text):
        isin = m.group(0)
        window = text[max(0, m.start() - 220):m.start()]
        nums = [int(x) for x in re.findall(r"(?:^|\n|\s)(\d{1,4})(?=\s)", window)]
        cand = [n for n in nums if last < n <= last + 3] or [n for n in nums if n == last + 1]
        if cand:
            last = cand[-1] if len(cand) == 1 else min(cand)
            ranks.setdefault(isin, last)
    return ranks


def cap_list() -> Optional[dict]:
    hit = store.get_company(CAP_KEY)
    if hit and time.time() - hit[0] < 7 * 86400 and hit[1].get("ranks"):
        return hit[1]
    s = _session()
    for stem, d in _cap_candidates(datetime.now(IST).date()):
        for ext in ("xlsx", "xls", "pdf"):
            url = f"https://portal.amfiindia.com/spages/{stem}.{ext}"
            try:
                r = _req(s, url, timeout=60)
            except requests.RequestException:
                continue
            if r.status_code != 200 or len(r.content) < 20000 or r.content[:15].lower().startswith((b"<!doctype", b"<html")):
                continue
            ranks = {}
            if ext == "pdf":
                try:
                    from pypdf import PdfReader
                    txt = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages)
                    ranks = parse_cap_text(txt)
                except Exception:  # noqa: BLE001
                    ranks = {}
            else:
                try:
                    for _, grid in H.grids_from_file(r.content):
                        for row in grid:
                            cells = [H._cell(c) for c in row]
                            isin = next((c for c in cells if re.fullmatch(r"INE[A-Z0-9]{9}", c)), None)
                            if isin and cells and cells[0].isdigit():
                                ranks.setdefault(isin, int(cells[0]))
                except Exception:  # noqa: BLE001
                    ranks = {}
            if len(ranks) > 500:
                out = {"ranks": ranks, "period": d.isoformat(), "url": url}
                store.put_company(CAP_KEY, out)
                return out
    return hit[1] if hit else None


def cap_class(rank: Optional[int]) -> str:
    if not rank:
        return "unlisted / not ranked"
    return "Large" if rank <= 100 else "Mid" if rank <= 250 else "Small"


# ------------------------------------------------------------------ SEBI's category rules (equity schemes)
RULES = [
    (r"large\s*&\s*mid|large and mid", [("large", 35, "Large caps"), ("mid", 35, "Mid caps")]),
    (r"large cap", [("large", 80, "Large caps")]),
    (r"mid cap", [("mid", 65, "Mid caps")]),
    (r"small cap", [("small", 65, "Small caps")]),
    (r"multi cap", [("large", 25, "Large caps"), ("mid", 25, "Mid caps"), ("small", 25, "Small caps")]),
    (r"flexi cap", [("equity", 65, "Shares")]),
    (r"elss", [("equity", 80, "Shares")]),
    (r"focused", [("equity", 65, "Shares")]),
    (r"value|contra|dividend yield", [("equity", 65, "Shares")]),
    (r"sectoral|thematic", [("equity", 80, "Shares")]),
]


def label_check(category: str, mix: dict, n_stocks: int) -> Optional[dict]:
    c = (category or "").lower()
    unranked = mix.get("unranked", 0.0)
    for rx, rules in RULES:
        if re.search(rx, c):
            checks = []
            for k, need, label in rules:
                v = mix.get(k, 0.0)
                ok = True if v >= need else None if (k != "equity" and v + unranked >= need) else False
                note = (f"{unranked:.1f}% is in companies not on AMFI's last list (mostly listed since it came out); "
                        "SEBI sizes those by market value, so this cannot be settled from the list alone") if ok is None else None
                if ok is False and need - v < 1.0:
                    # within a point: SEBI measures against total assets and the fund may rebalance mid-month
                    ok, note = None, (f"{v:.1f}% is within one point of the {need}% line. SEBI measures against total assets, not the "
                                      "net assets in this file, so a gap this small cannot be called a breach from the file alone")
                checks.append({"what": f"{label} at least {need}% of the fund", "need": need, "actual": round(v, 1), "ok": ok, "note": note})
            if re.search(r"focused", c):
                checks.append({"what": "At most 30 stocks", "need": 30, "actual": n_stocks, "ok": n_stocks <= 30})
            oks = [x["ok"] for x in checks]
            return {"category": category, "checks": checks, "ok": False if False in oks else None if None in oks else True}
    return None


# ------------------------------------------------------------------ the holdings section of a fund page
def _norm_co(n: str) -> str:
    n = (n or "").upper().replace("&", " AND ")
    n = re.sub(r"\b(LTD|LIMITED|THE|CO|COMPANY|CORPORATION|CORP|OF|INDIA|INDIAN|INC|PLC|AND)\b\.?", " ", n)
    return re.sub(r"[^A-Z0-9]", "", n)


def build(scheme: dict, deals: list[dict]) -> dict:
    house = house_of(scheme.get("amc"))
    out = {"house": house, "house_label": house_label(house) if house else scheme.get("amc"), "status": "unavailable"}
    if not house:
        out["reason"] = "This fund house's monthly portfolio file is not read yet (EquityLens reads PPFAS, Nippon, Invesco, HDFC, SBI, ICICI, Aditya Birla, UTI, Mirae, DSP, Tata, Motilal Oswal, Quant and Franklin Templeton)."
        return out
    if house in NOT_USED:
        out["reason"] = NOT_USED[house]
        return out
    try:
        files = file_list(house)
    except Exception as e:  # noqa: BLE001
        out["reason"] = f"The fund house's file list did not load ({type(e).__name__})."
        return out
    if not files:
        out["reason"] = "The fund house's page listed no monthly portfolio files."
        return out
    months = sorted({f["month"] for f in files}, reverse=True)
    s = _session()
    cur, cur_month = None, None
    for m in months[:2]:
        cur, kept = month_holdings(house, files, m, scheme["name"], s)
        if cur:
            cur_month = m
            break
    if not cur:
        out["reason"] = (f"{house_label(house)}'s newest files were read but no scheme in them matched this fund's name."
                         + (f" ({kept.get('error')})" if kept.get("error") else ""))
        out["months_seen"] = months[:3]
        return out
    prev, prev_month = None, None
    for m in [x for x in months if x < cur_month][:2]:
        prev, _ = month_holdings(house, files, m, scheme["name"], s)
        if prev:
            prev_month = m
            break
    return summarise(scheme, cur, prev, cur_month, prev_month, deals) | {"house": house, "house_label": house_label(house)}


def match_deals(stocks: list[dict], deals: list[dict]) -> list[dict]:
    """NSE names the fund house in a bulk/block deal, not the scheme: mark the deals in stocks this scheme holds."""
    by_name = {_norm_co(r["n"]): r for r in stocks}
    out = []
    for d in deals or []:
        k = _norm_co(d.get("name") or "")
        r = by_name.get(k) or next((v for kk, v in by_name.items() if k and (kk.startswith(k) or k.startswith(kk)) and min(len(k), len(kk)) >= 6), None)
        out.append({**d, "in_fund": bool(r), "fund_pct": r["p"] if r else None})
    return out


def summarise(scheme: dict, cur: dict, prev: Optional[dict], cur_month: str, prev_month: Optional[str], deals: list[dict]) -> dict:
    rows = cur["rows"]
    caps = None
    try:
        caps = cap_list()
    except Exception:  # noqa: BLE001
        caps = None
    ranks = (caps or {}).get("ranks") or {}
    stocks = [r for r in rows if r["i"] and (r["i"].startswith("INE") or not r["i"].startswith("IN")) and r["q"] and r["p"] > 0
              and not re.search(H.DERIV, (r["s"] or "") + " " + r["n"], re.I)]
    foreign = [r for r in stocks if not r["i"].startswith("IN")]
    total_sec = sum(r["p"] for r in rows if r["i"])
    eq = sum(r["p"] for r in stocks)
    other = round(100 - eq, 2)
    sectors: dict[str, float] = {}
    for r in stocks:
        k = (r["ind"] or "Not given").strip() or "Not given"
        sectors[k] = sectors.get(k, 0) + r["p"]
    sec = sorted(({"name": k, "pct": round(v, 2)} for k, v in sectors.items()), key=lambda x: -x["pct"])
    if len(sec) > 9:
        rest = sum(x["pct"] for x in sec[9:])
        sec = sec[:9] + [{"name": f"Other ({len(sectors) - 9} sectors)", "pct": round(rest, 2)}]
    mix = {"large": 0.0, "mid": 0.0, "small": 0.0, "foreign": 0.0, "unranked": 0.0}
    for r in stocks:
        if not r["i"].startswith("IN"):
            mix["foreign"] += r["p"]
        elif not ranks:
            continue
        else:
            c = cap_class(ranks.get(r["i"]))
            mix[{"Large": "large", "Mid": "mid", "Small": "small"}.get(c, "unranked")] += r["p"]
    mix = {k: round(v, 2) for k, v in mix.items()}
    mix["equity"] = round(eq, 2)
    top = sorted(stocks, key=lambda r: -r["p"])[:10]
    top_rows = [{"name": r["n"], "isin": r["i"], "industry": r["ind"], "pct": r["p"], "qty": r["q"], "value_lakh": r["v"],
                 "cap": cap_class(ranks.get(r["i"])) if ranks and r["i"].startswith("IN") else ("Foreign" if not r["i"].startswith("IN") else None)}
                for r in top]
    changes = None
    if prev:
        pv = {r["i"]: r for r in prev["rows"] if r["i"] and r["q"]}
        cv = {r["i"]: r for r in stocks}
        new = [cv[i] for i in cv if i not in pv]
        gone = [pv[i] for i in pv if i not in cv and (i.startswith("INE") or not i.startswith("IN"))
                and not re.search(H.DERIV, (pv[i]["s"] or "") + " " + pv[i]["n"], re.I) and pv[i]["p"] > 0]
        moved = [(cv[i], pv[i]) for i in cv if i in pv and cv[i]["q"] != pv[i]["q"]]
        add = sorted(((c, p) for c, p in moved if c["q"] > p["q"]), key=lambda x: -(x[0]["p"] - x[1]["p"]))
        cut = sorted(((c, p) for c, p in moved if c["q"] < p["q"]), key=lambda x: (x[0]["p"] - x[1]["p"]))

        def row(c, p):
            return {"name": (c or p)["n"], "isin": (c or p)["i"], "qty_now": c["q"] if c else 0, "qty_before": p["q"] if p else 0,
                    "pct_now": c["p"] if c else 0, "pct_before": p["p"] if p else 0,
                    "change_pct": round(((c["q"] if c else 0) / p["q"] - 1) * 100, 1) if p and p["q"] else None}
        changes = {"new": [row(c, None) for c in sorted(new, key=lambda r: -r["p"])][:12],
                   "exited": [row(None, p) for p in sorted(gone, key=lambda r: -r["p"])][:12],
                   "added": [row(c, p) for c, p in add][:12], "trimmed": [row(c, p) for c, p in cut][:12],
                   "counts": {"new": len(new), "exited": len(gone), "added": len(add), "trimmed": len(cut)}}
    matched = match_deals(stocks, deals)
    lc = label_check(scheme.get("category") or "", mix, len(stocks))
    if lc and not ranks:
        lc["checks"] = [c for c in lc["checks"] if "Shares" in c["what"] or "stocks" in c["what"]]
        lc["note"] = "AMFI's large/mid/small list did not load, so only the equity share is checked."
        lc["ok"] = all(c["ok"] for c in lc["checks"]) if lc["checks"] else None
    return {"status": "ready", "month": cur_month, "as_of": cur.get("as_of"), "scheme_in_file": cur["scheme"], "source_url": cur.get("url"),
            "prev_month": prev_month, "prev_as_of": prev.get("as_of") if prev else None,
            "counts": {"lines": len(rows), "stocks": len(stocks), "foreign": len(foreign)},
            "totals": {"securities": round(total_sec, 2), "equity": round(eq, 2), "other": other},
            "top10": top_rows, "top10_pct": round(sum(r["p"] for r in top), 2), "sectors": sec, "mix": mix,
            "cap_source": {"period": caps.get("period"), "url": caps.get("url")} if caps else None,
            "changes": changes, "deals": matched, "label": lc,
            "all": [{"i": r["i"], "n": r["n"][:60], "p": r["p"], "ind": (r["ind"] or "")[:40]} for r in sorted(stocks, key=lambda r: -r["p"])]}


# ------------------------------------------------------------------ background loading (the page asks, then polls)
_jobs: dict[str, dict] = {}
PARSE_V = 4         # bump when the file reader changes, so files read by an older reader are read again
VIEW_V = 6          # bump when the fund-page view changes, so saved views are worked out again


def holdings_for(scheme: dict, deals: list[dict]) -> dict:
    code = scheme["code"]
    key = f"FUNDS::holdview::{code}"
    hit = store.get_company(key)
    if hit and hit[1].get("v") == VIEW_V and time.time() - hit[0] < (12 * 3600 if hit[1].get("status") == "ready" else 1800):
        view = dict(hit[1])
        if view.get("status") == "ready":
            view["deals"] = match_deals([{"n": r["n"], "p": r["p"]} for r in view.get("all") or []], deals)
        return view
    job = _jobs.get(code)
    if job and job.get("running"):
        return {"status": "loading", "started": job["started"]}
    _jobs[code] = {"running": True, "started": time.time()}

    def work():
        try:
            res = build(scheme, deals)
        except Exception as e:  # noqa: BLE001
            res = {"status": "unavailable", "reason": f"Reading the holdings failed: {type(e).__name__}: {str(e)[:160]}"}
        res["built"] = datetime.now(IST).strftime("%Y-%m-%d %H:%M")
        res["v"] = VIEW_V
        store.put_company(key, res)
        _jobs[code] = {"running": False}

    threading.Thread(target=work, name=f"holdings-{code}", daemon=True).start()
    return {"status": "loading", "started": time.time()}


def overlap(a: dict, b: dict) -> Optional[dict]:
    """Common holdings of two funds: overlap = sum over shared stocks of the smaller weight (by ISIN)."""
    if a.get("status") != "ready" or b.get("status") != "ready":
        return None
    wa = {r["i"]: r for r in a.get("all") or []}
    wb = {r["i"]: r for r in b.get("all") or []}
    common = [{"isin": i, "name": wa[i]["n"], "a": wa[i]["p"], "b": wb[i]["p"], "min": min(wa[i]["p"], wb[i]["p"])}
              for i in wa if i in wb]
    common.sort(key=lambda x: -x["min"])
    return {"overlap_pct": round(sum(x["min"] for x in common), 2), "common": len(common), "a_stocks": len(wa), "b_stocks": len(wb),
            "rows": common[:25], "a_month": a.get("month"), "b_month": b.get("month")}
