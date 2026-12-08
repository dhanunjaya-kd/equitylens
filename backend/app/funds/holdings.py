"""Fund holdings, read from each fund house's own monthly portfolio file (Phase 2 of Funds & Bonds).

SEBI makes every fund house publish each scheme's full portfolio within 10 days of month end, as a
spreadsheet on its own website. There is no common API (AMFI only links out to the fund houses), so:

  1. find the file   each fund house has a discovery recipe: a listing page to read links from, a URL template
                     for month-end files, or (for sites that build their page in the browser) the page's own
                     script files, searched for the address the page loads its list from
  2. read the file   one reader for the SEBI layout: a header row with the instrument name, ISIN, industry,
                     quantity, market value and "% to net assets", one block per scheme (sheet or section)

Everything here is reported with proof (address asked, answer size, first rows) by the data check before any
fund page relies on it. Nothing is guessed: a fund house whose file is not found shows "holdings not available".
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import date
from typing import Optional
from urllib.parse import urljoin, urlparse

# ------------------------------------------------------------------ reading a portfolio workbook
MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
_MONTH_RE = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def _num(v) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "").replace("%", "").replace("$", "").replace("#", "").replace("*", "").strip()
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").strip()
    try:
        x = float(s)
    except ValueError:
        return None
    return -x if neg else x


def grids_from_file(content: bytes, name: str = "") -> list[tuple[str, list[list]]]:
    """(sheet name, rows of cells) for .xlsx, .xls, an HTML table saved as .xls, or a .zip of any of these."""
    head = content[:8]
    out: list[tuple[str, list[list]]] = []
    if head[:2] == b"PK":
        try:
            zf = zipfile.ZipFile(io.BytesIO(content))
        except zipfile.BadZipFile:
            return out
        names = zf.namelist()
        if any(n.startswith("xl/") for n in names):          # an .xlsx is itself a zip
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            for ws in wb.worksheets:
                out.append((ws.title, [list(r) for r in ws.iter_rows(values_only=True)]))
            return out
        for n in names:                                       # a zip of workbooks
            if re.search(r"\.(xlsx?|xlsm)$", n, re.I):
                out += [(f"{n} › {s}", g) for s, g in grids_from_file(zf.read(n), n)]
        return out
    if head[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":     # old binary .xls
        import xlrd
        wb = xlrd.open_workbook(file_contents=content)
        for sh in wb.sheets():
            out.append((sh.name, [sh.row_values(i) for i in range(sh.nrows)]))
        return out
    low = content[:400000].lower()
    if b"<table" in low:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(content, "lxml")
        for i, t in enumerate(soup.find_all("table")):
            out.append((f"table {i + 1}", [[td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])] for tr in t.find_all("tr")]))
    return out


_COLS = {
    "name": r"name of (the )?instrument|instrument name|company.*name|issuer|name of (the )?(security|company|issuer)|security name|^name$|^company$|^instrument$",
    "isin": r"\bisin\b",
    "industry": r"industry|sector|rating",
    "qty": r"quantity|no\.? ?of (shares|units)|^qty",
    "value": r"market.*value|fair value|exposure|value.*(lakh|lac|crore|cr\b|rs)",
    "pct": r"%.*(net asset|nav|aum)|(net asset|nav).*%|% to|% of|percentage",
}


def _header_map(row: list) -> Optional[dict]:
    cells = [_cell(c).lower() for c in row]
    m: dict[str, int] = {}
    for key, rx in _COLS.items():
        # an "Industry" or "Sector" column wins over a "Rating" one (Quant prints RATING before INDUSTRY)
        for pat in ((r"industry|sector", rx) if key == "industry" else (rx,)):
            for i, c in enumerate(cells):
                if c and re.search(pat, c) and i not in m.values():
                    if key == "industry" and m.get("name") == i:
                        continue
                    m[key] = i
                    break
            if key in m:
                break
    return m if "name" in m and "pct" in m and ("isin" in m or "qty" in m or "value" in m) else None


def find_date(texts: list[str]) -> Optional[date]:
    for t in texts:
        d = text_date(t, want_day=True)
        if d:
            return d
    for t in texts:                                   # "PORTFOLIO STATEMENT AS ON : 46326" — an Excel day number
        m = re.search(r"as on\b.*?\b(4[4-9]\d{3})\b", t, re.I) or re.search(r"\b(4[5-9]\d{3})\s*$", t)
        if m:
            from datetime import timedelta
            return date(1899, 12, 30) + timedelta(days=int(m.group(1)))
    return None


def text_date(s: str, want_day: bool = False) -> Optional[date]:
    """A date written in a title or file name: 'as on October 31, 2026', '31-Oct-26', '30092026', 'Oct_2026'."""
    s = (s or "").lower().replace("_", " ").replace("-", " ").replace("%20", " ")
    import calendar
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s*" + _MONTH_RE + r"[\s,]*(\d{4}|\d{2})\b", s)
    if m:
        y = int(m.group(3)); y = y + 2000 if y < 100 else y
        mo = MONTHS[m.group(2)[:3]]
        try:
            return date(y, mo, int(m.group(1)))
        except ValueError:
            pass
    m = re.search(_MONTH_RE + r"\s*(\d{1,2})(?:st|nd|rd|th)?[\s,]+(\d{4})", s)
    if m:
        try:
            return date(int(m.group(3)), MONTHS[m.group(1)[:3]], int(m.group(2)))
        except ValueError:
            pass
    m = re.search(r"(?<!\d)(\d{2})[\s./]?(\d{2})[\s./]?(20\d{2})(?!\d)", s)
    if m and 1 <= int(m.group(2)) <= 12 and 1 <= int(m.group(1)) <= 31:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            pass
    m = re.search(r"\b(20\d{2})[\s./](\d{2})[\s./](\d{2})\b", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    if not want_day:
        m = re.search(_MONTH_RE + r"\s*,?\s*(\d{4}|\d{2})\b", s)
        if m:
            y = int(m.group(2)); y = y + 2000 if y < 100 else y
            mo = MONTHS[m.group(1)[:3]]
            return date(y, mo, calendar.monthrange(y, mo)[1])
    return None


def _scheme_title(rows: list[list], upto: int, sheet: str) -> str:
    """The scheme's name: a line above the table saying 'Scheme Name: …' or the nearest line naming a Fund."""
    lines = [" ".join(dict.fromkeys(_cell(c) for c in r if _cell(c))) for r in rows[max(0, upto - 12):upto]]
    lines = [ln for ln in lines if not re.match(r"\s*(sub\s*)?total\b", ln, re.I)]
    for ln in reversed(lines):
        m = re.search(r"scheme(?: name)?\s*:\s*(.+)", ln, re.I) or re.search(r"scheme name\s*[:\-]?\s*(.+)", ln, re.I)
        if m and len(m.group(1)) > 4:
            return re.sub(r"\.\s*$", "", m.group(1).strip())
    for ln in reversed(lines):
        if re.match(r"\W*an?\s+(open|close|interval)[\s-]*ended\b", ln, re.I) \
                or re.search(r"^[*•]|^this product|risk-?o-?meter|investors should consult", ln.strip(), re.I):
            continue                                          # the scheme's SEBI description line, not its name (ABSL)
        if re.search(r"\b(fund|plan|etf|fof|scheme)\b", ln, re.I) and not re.search(r"^(portfolio|monthly portfolio statement|\d)", ln, re.I) \
                and len(ln) < 220 and not re.search(r"mutual fund$", ln.strip(), re.I):
            ln = re.sub(r"^[A-Z]{2,6}\d{2,4}\s+", "", ln)          # a fund house's internal code in front: "RLMF112 …"
            code = (sheet or "").split("›")[-1].strip()          # a zip member's sheet comes as "file.xls › CODE"
            if len(code) >= 3:
                ln = re.sub(rf"^{re.escape(code)}\s+", "", ln, flags=re.I)  # the sheet's own code in front (ABSL "BSLFEF …")
            ln = re.sub(r"\s+[A-Z]{2,4}\d{2,4}(\s+\d{4,6})?\s*$", "", ln)  # … or behind: "… Fund MI002 46326"
            return re.sub(r"\s*\(an open.*$", "", ln, flags=re.I).strip()
    return sheet


DERIV = r"derivative|futures?\b|options?\b|hedg|arbitrage position"


def _is_stock(x: dict) -> bool:
    """A share holding: Indian equity ISIN (INE…) or a foreign one, a share count, a positive weight, not a derivative."""
    i = x["isin"]
    return bool(i) and (i.startswith("INE") or not i.startswith("IN")) and bool(x["qty"]) and x["pct"] > 0 \
        and not re.search(DERIV, x["section"] + " " + x["name"], re.I)


def parse_book(grids: list[tuple[str, list[list]]]) -> list[dict]:
    """Every scheme block in a workbook: its name, date, holdings and the share of net assets they add to."""
    out = []
    for sheet, rows in grids:
        heads = [i for i, r in enumerate(rows) if _header_map(r)]
        for k, hi in enumerate(heads):
            cols = _header_map(rows[hi])
            end = heads[k + 1] if k + 1 < len(heads) else len(rows)
            top = [" ".join(dict.fromkeys(_cell(c) for c in r if _cell(c))) for r in rows[max(0, hi - 12):hi]]
            items, section = [], ""
            for r in rows[hi + 1:end]:
                name = _cell(r[cols["name"]]) if cols["name"] < len(r) else ""
                pct = _num(r[cols["pct"]]) if cols["pct"] < len(r) else None
                isin = _cell(r[cols["isin"]]).upper() if "isin" in cols and cols["isin"] < len(r) else ""
                if not re.match(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$", isin):
                    # some files (UTI) print the ISIN a column or two away from its heading: take the one ISIN-shaped cell
                    found = [c for c in (_cell(x).upper() for x in r) if re.match(r"^IN[A-Z0-9]{9}[0-9]$", c)]
                    if len(found) == 1:
                        isin = found[0]
                if not name:
                    continue
                if pct is None or (not isin and re.search(r"equity related|listed|awaiting|^\(?[a-z]\)|sub ?total|^total|instruments$", name, re.I)):
                    if len(name) < 90:
                        section = name                      # a section line: "Equity & Equity related", "Debt Instruments"
                    continue
                if re.search(r"^(sub ?total|total|grand total|net assets|net current assets)\b", name, re.I) and not isin:
                    continue
                name = re.sub(r"^(EQ|PREF|DEB|NCD|CP|CD|TB|GS|FUT|WAR|ETF|MF)\s*-\s*", "", name)
                items.append({"name": name, "isin": isin if re.match(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$", isin) else "",
                              "industry": _cell(r[cols["industry"]]) if "industry" in cols and cols["industry"] < len(r) else "",
                              "qty": _num(r[cols["qty"]]) if "qty" in cols and cols["qty"] < len(r) else None,
                              "value": _num(r[cols["value"]]) if "value" in cols and cols["value"] < len(r) else None,
                              "pct": pct, "section": section})
            if not items:
                continue
            s = sum(x["pct"] for x in items if x["isin"])
            scale = 100.0 if 0 < s <= 1.5 else 1.0             # some files write 5.23% as 0.0523
            for x in items:
                x["pct"] = round(x["pct"] * scale, 4)
            title = _scheme_title(rows, hi, sheet)
            if title == sheet and out and out[-1]["sheet"] == sheet and k > 0:
                out[-1]["holdings"] += items                 # a second table of the same scheme (e.g. derivatives)
                out[-1]["stocks"] = [x for x in out[-1]["holdings"] if _is_stock(x)]
                continue
            out.append({"sheet": sheet, "scheme": title, "as_of": find_date(top),
                        "header": [_cell(c) for c in rows[hi]], "holdings": items,
                        "stocks": [x for x in items if _is_stock(x)]})
    return out


def scheme_block(blocks: list[dict], pattern: str, avoid: str = r"") -> Optional[dict]:
    """The block for one scheme, by a name pattern; the one with most holdings if several match."""
    hits = [b for b in blocks if re.search(pattern, b["scheme"] + " " + b["sheet"], re.I)
            and not (avoid and re.search(avoid, b["scheme"], re.I))]
    return max(hits, key=lambda b: len(b["holdings"])) if hits else None


# ------------------------------------------------------------------ finding the file
FILE_RE = re.compile(r"""["'(=\s]((?:https?:)?[^"'()\s<>]*?\.(?:xlsx|xls|xlsm|zip)(?:\?[^"'()\s<>]*)?)["')\s>]""", re.I)


def file_links(html: str, base: str) -> list[dict]:
    """Spreadsheet/zip links on a page (in <a> tags or anywhere in its text and inline data), with their link text."""
    found: dict[str, str] = {}
    for m in re.finditer(r"<a\b[^>]*href\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", html, re.I | re.S):
        href, text = m.group(1), re.sub(r"<[^>]+>|\s+", " ", m.group(2)).strip()
        if re.search(r"\.(xlsx|xls|xlsm|zip)(\?|$)", href, re.I):
            found[urljoin(base, href.replace("&amp;", "&"))] = text
    for m in FILE_RE.finditer(html.replace("\\/", "/")):
        u = urljoin(base, m.group(1).replace("&amp;", "&"))
        found.setdefault(u, "")
    return [{"url": u, "text": t} for u, t in found.items()]


def page_links(html: str, base: str, pattern: str = r"portfolio|disclosure|download") -> list[str]:
    host = urlparse(base).netloc
    out = []
    for m in re.finditer(r"<a\b[^>]*href\s*=\s*[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", html, re.I | re.S):
        u = urljoin(base, m.group(1).replace("&amp;", "&"))
        text = re.sub(r"<[^>]+>|\s+", " ", m.group(2))
        if urlparse(u).netloc == host and re.search(pattern, u + " " + text, re.I) and not re.search(r"\.(pdf|xlsx?|zip|jpg|png)(\?|$)", u, re.I):
            out.append(u)
    return list(dict.fromkeys(out))


def data_paths(html: str, base: str) -> list[str]:
    """Addresses a page keeps in data-path / data-url attributes (some pages load their tables from these)."""
    return list(dict.fromkeys(urljoin(base, m.group(1).replace("&amp;", "&")) for m in
                              re.finditer(r"data-(?:path|url|src|api)\s*=\s*[\"']([^\"']+)[\"']", html, re.I) if re.search(r"portfolio", m.group(1), re.I)))


def script_srcs(html: str, base: str) -> list[str]:
    return list(dict.fromkeys(urljoin(base, m.group(1)) for m in re.finditer(r"<script\b[^>]*src\s*=\s*[\"']([^\"']+)[\"']", html, re.I)))


def api_hints(text: str) -> list[str]:
    """Addresses inside a page's scripts that look like where it loads its portfolio list from."""
    hits = set()
    for m in re.finditer(r"""["'`]((?:https?://[^"'`\s]+)?/[A-Za-z0-9_\-./{}$]*?(?:api|Api|API|service|Service|json|portfolio|Portfolio)[A-Za-z0-9_\-./{}$?=&]*)["'`]""", text):
        u = m.group(1)
        if re.search(r"portfolio|disclos|download|document|file|statutory", u, re.I) and len(u) < 200:
            hits.add(u)
    return sorted(hits)[:25]


def is_monthly(link: dict) -> bool:
    s = (link["url"].split("?")[0].rsplit("/", 1)[-1].replace("%20", " ") + " " + link["text"]).lower()
    return "portfolio" in s and not re.search(r"fortnight|half[\s_-]?year|debt[\s_-]?scheme|riskometer|risk[\s_-]?param|sif|"
                                              r"15th|\b15[\s_-]|top[\s_-]?10|aum|factsheet|ter\b|overlap|weekly|advisory", s)


def newest(links: list[dict]) -> list[dict]:
    """Monthly-portfolio links, newest first, each with the month its name says (links without a readable date last)."""
    rows = []
    for l in links:
        if not is_monthly(l):
            continue
        d = text_date(l["text"]) or text_date(l["url"].rsplit("/", 1)[-1]) or text_date(l["url"])
        rows.append({**l, "month": d.isoformat()[:7] if d else None})
    return sorted(rows, key=lambda x: (x["month"] or "", "monthly" in (x["url"] + x["text"]).lower()), reverse=True)


def month_ends(n: int = 4, today: Optional[date] = None) -> list[date]:
    """The last n month-ends before today (newest first)."""
    import calendar
    t = today or date.today()
    y, m = t.year, t.month
    out = []
    for _ in range(n):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        out.append(date(y, m, calendar.monthrange(y, m)[1]))
    return out


def fill_template(tpl: str, d: date) -> str:
    full = d.strftime("%B")
    return (tpl.replace("{YYYY}", f"{d.year}").replace("{YY}", f"{d.year % 100:02d}").replace("{MM}", f"{d.month:02d}")
            .replace("{DD}", f"{d.day:02d}").replace("{Month}", full).replace("{Mon}", full[:3]).replace("{MONTH}", full.upper())
            .replace("{month}", full.lower()).replace("{mon}", full[:3].lower()))


# Each fund house: where its monthly portfolio file can be found, and one well-known scheme to prove the reading.
HOUSES = [
    {"id": "ppfas", "label": "PPFAS (Parag Parikh)", "amc": "PPFAS Mutual Fund", "test": r"Parag Parikh Flexi Cap",
     "pages": ["https://amc.ppfas.com/downloads/portfolio-disclosure/", "https://amc.ppfas.com/downloads/factsheet/"],
     "templates": ["https://amc.ppfas.com/downloads/portfolio-disclosure/{YYYY}/PPFAS_Monthly_Portfolio_Report_{Month}_{DD}_{YYYY}.xls"]},
    {"id": "nippon", "label": "Nippon India", "amc": "Nippon India Mutual Fund", "test": r"Nippon India Large Cap",
     "pages": ["https://mf.nipponindiaim.com/investor-service/downloads/factsheet-portfolio-and-other-disclosures"],
     "templates": ["https://mf.nipponindiaim.com/InvestorServices/FactsheetsDocuments/NIMF-MONTHLY-PORTFOLIO-{DD}-{Mon}-{YY}.xls",
                   "https://mf.nipponindiaim.com/InvestorServices/FactsheetsDocuments/NIMF-MONTHLY-PORTFOLIO-{DD}-{Month}-{YY}.xls"]},
    {"id": "invesco", "label": "Invesco India", "amc": "Invesco Mutual Fund", "test": r"Invesco India Mid ?cap",
     "pages": ["https://invescomutualfund.com/literature-and-form?tab=Complete", "https://invescomutualfund.com/about-us?tab=Financials",
               "https://invescomutualfund.com/"],
     "apis": ["https://invescomutualfund.com/api/PortfolioStatement?year=0", "https://invescomutualfund.com/api/PortfolioStatement?year=2026",
              "https://invescomutualfund.com/api/MonthlyDisclosures"]},
    {"id": "hdfc", "label": "HDFC", "amc": "HDFC Mutual Fund", "test": r"HDFC Flexi Cap", "nse": "HDFCAMC",
     "templates": [],
     "pages": ["https://www.hdfcfund.com/statutory-disclosure/portfolio/monthly-portfolio", "https://www.hdfcfund.com/statutory-disclosure"]},
    {"id": "sbi", "label": "SBI", "amc": "SBI Mutual Fund", "test": r"SBI (Large ?cap|Blue ?chip)",
     "pages": ["https://www.sbimf.com/portfolios"],
     "apis": [{"url": "https://www.sbimf.com/ajaxcall/CMS/GetRecentPortfolios", "json": ""},
              {"url": "https://www.sbimf.com/ajaxcall/CMS/GetSchemePortfolioSheets", "json": {"FundId": "", "PSYear": "", "PSMonth": "", "PSFrequency": "Monthly"}}]},
    {"id": "icici", "label": "ICICI Prudential", "amc": "ICICI Prudential Mutual Fund", "test": r"ICICI Prudential (Large ?cap|Blue ?chip)",
     "nse": ["ICICIAMC", "ICICIPRAMC"],
     "pages": ["https://www.icicipruamc.com/downloads/others/monthly-portfolio-disclosures", "https://www.icicipruamc.com/downloads",
               "https://www.icicipruamc.com/statutory-disclosures"]},
    {"id": "kotak", "label": "Kotak", "amc": "Kotak Mahindra Mutual Fund", "test": r"Kotak Flexi ?cap",
     "pages": ["https://www.kotakmf.com/Information/portfolios", "https://www.kotakmf.com/Information/statutory-disclosure"],
     "note": "Kotak's site answers automated requests with a CAPTCHA page; EquityLens does not get around CAPTCHAs, so Kotak holdings stay unavailable unless another public copy exists."},
    {"id": "absl", "label": "Aditya Birla Sun Life", "amc": "Aditya Birla Sun Life Mutual Fund", "test": r"Aditya Birla Sun Life (Large ?cap|Frontline)",
     "nse": "ABSLAMC",
     "pages": ["https://mutualfund.adityabirlacapital.com/forms-and-downloads/portfolio", "https://mutualfund.adityabirlacapital.com/resources/monthly-portfolio"]},
    {"id": "axis", "label": "Axis", "amc": "Axis Mutual Fund", "test": r"Axis (Large ?cap|Blue ?chip)",
     "nse": "AXISAMC", "pages": ["https://www.axismf.com/statutory-disclosures", "https://www.axismf.com/statutory-disclosures/portfolios"],
     "templates": ["https://www.axismf.com/cms/sites/default/files/Statutory/Monthly%20Portfolio-{DD}%20{MM}%20{YY}.xlsx",
                   "https://transact.axismf.com/cms/sites/default/files/Statutory/Monthly%20Portfolio-{DD}%20{MM}%20{YY}.xlsx"]},
    {"id": "uti", "label": "UTI", "amc": "UTI Mutual Fund", "test": r"UTI Flexi ?Cap", "nse": "UTIAMC",
     "pages": ["https://www.utimf.com/downloads/consolidate-all-portfolio-disclosure", "https://www.utimf.com/downloads/portfolio-disclosure",
               "https://www.utimf.com/downloads"],
     "apis": ["https://www.utimf.com/api/page/consolidate-all-portfolio-disclosure", "https://www.utimf.com/api/page/portfolio-disclosure",
              "https://www.utimf.com/api/page/forms-and-downloads-downloads"]},
    {"id": "mirae", "label": "Mirae Asset", "amc": "Mirae Asset Mutual Fund", "test": r"Mirae Asset Large Cap", "nse": "MIRAEAMC",
     "pages": ["https://www.miraeassetmf.co.in/downloads/portfolios", "https://www.miraeassetmf.co.in/downloads/statutory-disclosure/portfolios"]},
    {"id": "dsp", "label": "DSP", "amc": "DSP Mutual Fund", "test": r"DSP Flexi ?Cap",
     "pages": ["https://www.dspim.com/mandatory-disclosures/portfolio-disclosures", "https://www.dspim.com/downloads"]},
    {"id": "tata", "label": "Tata", "amc": "Tata Mutual Fund", "test": r"Tata Value",
     "pages": ["https://www.tatamutualfund.com/schemes-related/portfolio"]},
    {"id": "motilal", "label": "Motilal Oswal", "amc": "Motilal Oswal Mutual Fund", "test": r"Motilal Oswal Flexi ?cap",
     "pages": ["https://www.motilaloswalmf.com/downloads/scheme-portfolio-details"]},
    {"id": "quant", "label": "Quant", "amc": "quant Mutual Fund", "test": r"quant Small Cap",
     "pages": ["https://quantmutual.com/statutory-disclosures"]},
    {"id": "franklin", "label": "Franklin Templeton", "amc": "Franklin Templeton Mutual Fund", "test": r"Franklin India Flexi Cap",
     "pages": ["https://www.franklintempletonindia.com/reports"]},
]


# ------------------------------------------------------------------ the data check for one fund house (runs on the user's machine)
MAX_FILE = 80 * 1024 * 1024


def _short(u: str, n: int = 140) -> str:
    return u if len(u) <= n else u[:n] + "…"


BROWSER = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Sec-Fetch-Dest": "document",
           "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Site": "none", "Upgrade-Insecure-Requests": "1"}


def _site(u: str) -> str:
    return ".".join(urlparse(u).netloc.split(".")[-2:])


def js_context(text: str, limit: int = 6) -> list[str]:
    """Short pieces of a script around the calls that load portfolio lists (to learn the address and its parameters)."""
    out = []
    for m in re.finditer(r"ajaxcall[^\s\"']*|\$\.(?:ajax|get|post)\(|fetch\(|axios\.[a-z]+\(|url\s*:|MONTHS_BY_YEAR|RECENT_PORTFOLIOS", text):
        lo, hi = max(0, m.start() - 160), min(len(text), m.end() + 260)
        piece = text[lo:hi]
        if re.search(r"portfolio", piece, re.I):
            out.append(re.sub(r"\s+", " ", piece))
        if len(out) >= limit:
            break
    return out


def _read_file(get, cand: dict, proof: list) -> tuple[Optional[bytes], str]:
    try:
        r = get(cand["url"], stream=True)
        content = r.raw.read(MAX_FILE + 1, decode_content=True) if r.status_code == 200 else b""
    except Exception as e:  # noqa: BLE001
        return None, type(e).__name__
    proof.append(f"FILE {_short(cand['url'], 110)} → HTTP {r.status_code}, {r.headers.get('Content-Type', '?')}, {len(content):,} bytes, starts {content[:8]!r}")
    if not content:
        return None, "empty"
    if len(content) > MAX_FILE:
        return None, "too large"
    return content, ""


def check_house(h: dict, get, nse_get=None, today: Optional[date] = None) -> dict:
    """Find this fund house's newest monthly portfolio file, read it and prove it with its test scheme.
    `get(url, **kw)` is requests.get with browser headers; `nse_get(symbol)` returns NSE announcements (or None)."""
    proof: list[str] = []
    rec = {"id": f"hold_{h['id']}", "house": h["label"], "status": "fail", "detail": "", "sample": proof, "url": None}
    if h.get("note"):
        proof.append(h["note"])
    links: list[dict] = []
    seen: set[str] = set()
    queue = list(h.get("pages", []))
    hints: list[str] = []
    contexts: list[str] = []
    js_done: set[str] = set()

    def read_js(src: str):
        if src in js_done or len(js_done) >= 30:
            return
        js_done.add(src)
        try:
            js = get(src, headers={"Accept": "*/*"})
        except Exception:  # noqa: BLE001
            return
        if js.status_code == 200:
            hints.extend(api_hints(js.text))
            got = js_context(js.text, 4)
            contexts.extend(got)
            if not got and re.search(r"portfolio", src, re.I):           # a small script named after portfolios: show its start
                contexts.append(f"[{_short(src, 80)}] " + re.sub(r"\s+", " ", js.text[:1400]))

    while queue and len(seen) < 8:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        try:
            r = get(url, headers=BROWSER)
        except Exception as e:  # noqa: BLE001
            proof.append(f"PAGE {_short(url)} → {type(e).__name__}")
            continue
        html = r.text if r.status_code == 200 else ""
        base = r.url or url
        fl = file_links(html, base)
        links += fl
        proof.append(f"PAGE {_short(url)} → HTTP {r.status_code}, {len(r.content):,} bytes, {len(fl)} spreadsheet links"
                     + (f", {sum(1 for x in fl if is_monthly(x))} look like monthly portfolios" if fl else ""))
        if html and len(seen) <= 2:
            queue += [u for u in page_links(html, base, r"portfolio") if u not in seen][:4]
        for dp in data_paths(html, base)[:4]:
            try:
                r2 = get(dp, headers={"Accept": "application/json, text/plain, */*", "X-Requested-With": "XMLHttpRequest", "Referer": base})
                fl2 = file_links(r2.text, dp)
                links += fl2
                proof.append(f"DATA {_short(dp)} → HTTP {r2.status_code}, {len(r2.content):,} bytes, {len(fl2)} spreadsheet links: {r2.text[:300]!r}")
            except Exception as e:  # noqa: BLE001
                proof.append(f"DATA {_short(dp)} → {type(e).__name__}")
        if html and not any(is_monthly(x) for x in fl):           # page built in the browser: look in its scripts
            hints += api_hints(html)
            contexts += js_context(html, 3)
            srcs = [x for x in script_srcs(html, base) if _site(x) == _site(base)][:25]
            for src in srcs:
                read_js(src)
            if srcs:
                proof.append(f"  scripts read: {len(srcs)}")
    for hnt in list(dict.fromkeys(hints)):                         # scripts the page names in its own code (e.g. /Content/Service/Portfolios.js)
        if re.search(r"\.js(\?|$)", hnt) and re.search(r"portfolio", hnt, re.I):
            read_js(urljoin(h["pages"][0], hnt))
    for api in h.get("apis", []):
        u, body = (api, None) if isinstance(api, str) else (api["url"], api.get("json", ""))
        hdr = {"Accept": "application/json, text/html, */*", "X-Requested-With": "XMLHttpRequest", "Referer": h["pages"][0]}
        try:
            if body is None:
                r = get(u, headers=hdr)
            else:
                r = get(u, method="POST", headers={**hdr, "Content-Type": "application/json;charset=utf-8"},
                        data=body if isinstance(body, str) else json.dumps(body))
            fl = file_links(r.text, u)
            links += fl
            proof.append(f"API {'POST ' if body is not None else ''}{_short(u)} {'' if not body else body} → HTTP {r.status_code}, "
                         f"{r.headers.get('Content-Type', '?')}, {len(r.content):,} bytes, {len(fl)} spreadsheet links: {r.text[:600]!r}")
        except Exception as e:  # noqa: BLE001
            proof.append(f"API {_short(u)} → {type(e).__name__}")
    for tpl in h.get("templates", []):
        for d in month_ends(3, today):
            u = fill_template(tpl, d)
            try:
                r = get(u, stream=True)
                size = int(r.headers.get("Content-Length") or 0)
                ctype = r.headers.get("Content-Type", "")
                r.close()
            except Exception as e:  # noqa: BLE001
                proof.append(f"TRY {_short(u)} → {type(e).__name__}")
                continue
            ok = r.status_code == 200 and "html" not in ctype.lower()
            proof.append(f"TRY {_short(u)} → HTTP {r.status_code}, {ctype or '?'}, {size:,} bytes")
            if ok:
                links.append({"url": u, "text": f"monthly portfolio {d:%d %B %Y}"})
                break
    if hints:
        proof.append("Addresses in the page scripts: " + " | ".join(dict.fromkeys(hints))[:1500])
    for c in list(dict.fromkeys(contexts))[:8]:
        proof.append("SCRIPT … " + c[:420] + " …")
    if nse_get and h.get("nse"):
        for sym in h["nse"] if isinstance(h["nse"], list) else [h["nse"]]:
            try:
                got = nse_get(sym) or []
                port = [x for x in got if re.search(r"portfolio", str(x.get("desc", "")) + str(x.get("attchmntText", "")) + str(x.get("attchmntFile", "")), re.I)]
                proof.append(f"NSE filings {sym}: {len(got)} announcements, {len(port)} about portfolios"
                             + "".join(f"; {x.get('an_dt') or x.get('sort_date')}: {x.get('attchmntFile')}" for x in port[:3]))
            except Exception as e:  # noqa: BLE001
                proof.append(f"NSE filings {sym}: {type(e).__name__}")
    cands = newest(links)
    if links and not cands:
        proof.append("Spreadsheet links seen (none named as a monthly portfolio): " + " | ".join(_short(x["url"], 90) for x in links[:8]))
    if not cands:
        rec["detail"] = "No monthly portfolio file found yet. The proof lists what each page answered and, for pages built in the browser, addresses found in their scripts."
        return rec
    proof.append("Newest files: " + " | ".join(f"{c['month'] or '?'} {_short(c['url'], 110)}" for c in cands[:6]))
    words = [w for w in re.findall(r"[a-z]{4,}", h["test"].lower()) if w not in ("fund", "india")]
    uniq = list({c["url"]: c for c in cands}.values())
    order = sorted(uniq[:12], key=lambda c: (c["month"] or "", sum(w in (c["url"] + c["text"]).lower().replace("%20", " ") for w in words),
                                             bool(re.search(r"month[\s_-]?end|monthly", (c["url"] + c["text"]).lower()))), reverse=True)
    rec["url"] = order[0]["url"]
    month = order[0]["month"]
    read_any, b, blocks = False, None, []
    for cand in order[:5]:                                         # some houses post one file per scheme or per category
        content, err = _read_file(get, cand, proof)
        if content is None:
            continue
        try:
            grids = grids_from_file(content, cand["url"])
            blocks = parse_book(grids)
        except Exception as e:  # noqa: BLE001
            proof.append(f"  could not read: {type(e).__name__}: {str(e)[:120]}")
            continue
        read_any = True
        proof.append(f"READ {len(grids)} sheets, {len(blocks)} scheme tables. First schemes: " + " | ".join(x['scheme'][:60] for x in blocks[:6]))
        b = scheme_block(blocks, h["test"])
        if b:
            rec["url"], month = cand["url"], cand["month"]
            break
        if not blocks and grids:
            proof.extend(f"  {grids[0][0]} row {i}: " + " | ".join(_cell(c) for c in row if _cell(c))[:200] for i, row in enumerate(grids[0][1][:10]))
    if not b:
        rec["status"] = "partial"
        rec["detail"] = (f"Read the {month} file(s) but did not find the test scheme ({h['test']})." if read_any
                         else f"Found the {month} file but could not download or read it.")
        return rec
    stocks = b["stocks"]
    total = sum(x["pct"] for x in b["holdings"] if x["isin"])
    eq = sum(x["pct"] for x in stocks)
    top = sorted(stocks, key=lambda x: -x["pct"])[:3]
    proof.append(f"TEST {b['scheme'][:80]} · as on {b['as_of']} · {len(b['holdings'])} lines, {len(stocks)} stocks ({eq:.2f}%) · "
                 f"all securities add to {total:.2f}% of net assets")
    proof.append("Header: " + " | ".join(x for x in b["header"] if x)[:220])
    proof += [f"  {x['name']} · {x['isin']} · {x['industry']} · {x['qty']:,.0f} shares · {x['pct']:.2f}%" for x in top]
    good = len(stocks) >= 10 and 85 <= total <= 101
    rec["status"] = "pass" if good else "partial"
    rec["detail"] = (f"{month} file: {len(blocks)} schemes read. {b['scheme'][:70]}: {len(stocks)} stocks ({eq:.1f}%), "
                     f"all securities {total:.1f}% of net assets." + ("" if good else " The total looks off, so this reading is not used yet."))
    return rec
