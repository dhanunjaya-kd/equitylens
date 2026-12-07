"""What an IPO company does, before it lists, read from its Red Herring Prospectus (RHP) on NSE.

Every issue page on NSE links the RHP (nsearchives.nseindia.com/content/ipo/RHP_<SYMBOL>.zip). SEBI's ICDR rules make
the RHP open with a "Summary of the Offer Document" that states the company's primary business and the industry it
serves, and its "Terms of the Offer" carry the issue timetable. Nothing here is estimated; each field is kept only when
its check passes, otherwise the cell says why it is empty:

  about     first two sentences after "Summary of the primary business" ("Business overview"), or after the older
            "Primary business of our Company" / "Summary of our business" heading
  industry  a short name only: the subject of the industry report the RHP cites ("report titled ..."), trimmed
  mix       revenue shares in the "Segment reporting and revenue contribution" part of the summary: table rows with a
            stated % (the first % of each row = the first period column) kept only when 2–8 rows add up to 97–101%,
            or "Name (60% in FY26)" items that pass ipo_profile.business_mix's checks
  dates     "Finalisation of Basis of Allotment" and "Commencement of trading" from the indicative timetable, kept only
            when they fall within 10 days after the bid closing date; lock-ins are then counted from the allotment date
            and shown as expected until the stock lists
"""
from __future__ import annotations

import io
import re
import time
import zipfile
from datetime import date, datetime
from typing import Optional

from . import config

MAX_ZIP = 120 * 1024 * 1024
MAX_PAGES = 1200
TIME_BUDGET = 240           # seconds of PDF reading per issue, then stop with what was found

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_DATE = re.compile(r"(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,?\s*)?(?:(" + MONTHS + r")\s+(\d{1,2}),?\s*(20\d{2})|(\d{1,2})(?:st|nd|rd|th)?\s+(" + MONTHS + r"),?\s*(20\d{2}))", re.I)


# ------------------------------------------------------------------ text helpers (pure, tested)
def clean(text: str) -> str:
    t = (text or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = t.replace("–", "-").replace("—", "-").replace("\xa0", " ")
    t = re.sub(r"-\s*\n\s*(?=[a-z])", "", t)                 # words split over lines
    t = re.sub(r"[ \t]+", " ", t)
    return t


def _flat(s: str) -> str:
    s = re.sub(r"\(\s*Source:[^)]{0,120}\)", "", s, flags=re.I)
    s = re.sub(r"\(the\s+\"[^\"]{1,40}\"\)", "", s, flags=re.I)
    s = re.sub(r"\(\s*\"[^\"]{1,40}\"\s*\)", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return re.sub(r"\s+([.,;:])", r"\1", s)


def _is_toc(chunk: str) -> bool:
    """A table-of-contents hit: dotted leaders or a heading followed straight by a page number."""
    head = chunk[:220]
    return bool(re.search(r"\.{5,}|…{2,}", head)) or bool(re.match(r"\s*\.?\s*\d{1,4}\s*(?:\n|$)", head))


_SUB = re.compile(r"\n\s*(?:\(?[a-h]\)|[a-h]\.|\(?[ivx]{1,4}\)|\d{1,2}\.)\s+[A-Z]")
_END = re.compile(r"(?i)\n\s*(?:for further details|for details|for more details|see\s+\")")


def _rx(h: str) -> str:
    return h.replace(" ", r"\s+")


def _section(text: str, heads: list[str], limit: int = 2500) -> Optional[str]:
    """Body after the first real (non-contents) occurrence of any heading, up to the next sub-heading."""
    for h in heads:
        for m in re.finditer(_rx(h), text, re.I):
            body = text[m.end(): m.end() + limit + 400]
            if _is_toc(body):
                continue
            body = re.sub(r"^[\s:.\-]*(?:of (?:our|the) company)?[\s:.\-]*", "", body, flags=re.I)
            # the first line may be a sub-heading of its own ("a. Business Overview - Products and Services")
            body = re.sub(r"^(?:\(?[a-h][.)]\s*)?(?:business\s+overview|overview)[^\n]{0,60}\n", "", body, flags=re.I)
            cut = len(body)
            for rx in (_SUB, _END):
                n = rx.search(body, 40)
                if n:
                    cut = min(cut, n.start())
            out = body[:min(cut, limit)].strip()
            if len(re.findall(r"[A-Za-z]{3,}", out)) >= 8:
                return out
    return None


def _sentences(s: str, n: int, limit: int) -> Optional[str]:
    from .ipo_profile import first_sentences
    return first_sentences(_flat(s), n, limit)


ABOUT_HEADS = [r"summary of (?:the )?primary business(?: of (?:our|the) company)?",
               r"primary business of (?:our|the) company",
               r"summary of (?:our )?business\b"]
MIX_HEADS = [r"segment reporting and revenue contribution", r"revenue contribution",
             r"revenue (?:from operations )?(?:bifurcation|break-?up|split) by (?:segment|product|vertical|business)"]


def about(text: str) -> Optional[str]:
    s = _section(text, ABOUT_HEADS)
    a = _sentences(s, 2, 300) if s else None
    if a and len(a) >= 50 and re.search(r"(?i)\b(we|our|company|engaged|manufactur|provid|offer|operat)", a):
        return a
    return None


_TITLE = re.compile(r"(?i)report\s+(?:titled|entitled|named)\s*[\"“'‘]\s*([^\"”'’]{6,200}?)\s*[\"”'’]")
_TRIM = [r"^(?:an?\s+|the\s+)", r"^(?:independent\s+)?(?:industry|market|sector|strategic)\s+(?:report|assessment|research|overview|study|analysis)\s+(?:on|of|for)\s+",
         r"^(?:assessment|analysis|overview|study|report|review)\s+(?:on|of|for)\s+", r"^(?:the\s+)", r"^(?:global\s+and\s+)?",
         r"\s+(?:in|for)\s+(?:india|the\s+world|global\s+markets?)(?:\s+and\s+(?:global|overseas|key)(?:\s+markets?)?)?\s*$",
         r"\s+(?:industry|market|sector)(?:\s+(?:report|assessment|overview))?\s*$", r"^(?:indian\s+)", r"\s*\(.*\)\s*$", r"[\s,.;:-]+$"]


def industry(text: str) -> Optional[str]:
    """A short industry name: the subject of the industry report the RHP's "Industry Overview" is drawn from,
    e.g. report titled "Assessment of the Medical Devices Industry in India" -> "Medical Devices"."""
    for m in _TITLE.finditer(text):
        t = re.sub(r"\s+", " ", m.group(1)).strip()
        if not re.search(r"(?i)industry|market|sector|report|assessment|overview", t):
            continue
        for rx in _TRIM:
            t = re.sub(rx, "", t, flags=re.I).strip()
        if 3 <= len(t) <= 45 and len(t.split()) <= 6 and not re.search(r"(?i)prospectus|dated|private limited|ltd", t):
            return t[0].upper() + t[1:]
    return None


_PERIOD_RX = re.compile(r"(?i)(?:(?:three|six|nine) months? (?:period )?ended\s+(?:" + MONTHS + r")\s+\d{1,2},?\s*20\d{2}"
                        r"|fiscal(?: year)?\s*20\d{2}|FY\s?'?\d{2,4})")
_ROW_SKIP = re.compile(r"(?i)^(total|revenue from operations|particulars|segment|product|vertical|business|fiscal|three|six|nine|"
                       r"amount|%|in ₹|₹|rs\.?|\(₹|\(in)")


def mix_rows(sec: str) -> Optional[dict]:
    """Table rows "Label  1,234.56  85.20%  ..." -> first % of each row, kept only when they add up to 97–101%."""
    items = []
    for line in sec.split("\n"):
        line = line.strip()
        m = re.match(r"([A-Za-z][A-Za-z&/,'()+\- ]{1,60}?)\s+[\d(]", line)
        if not m:
            continue
        label = re.sub(r"\s+", " ", m.group(1)).strip(" -,(")
        if _ROW_SKIP.match(label) or len(label) < 3:
            continue
        p = re.findall(r"(\d{1,3}(?:\.\d+)?)\s*%", line[m.end() - 1:])
        if not p:
            continue
        v = float(p[0])
        if 0 < v <= 100:
            items.append((label, v))
    if not 2 <= len(items) <= 8:
        return None
    tot = sum(v for _, v in items)
    if not 97 <= tot <= 101:
        return None
    pm = _PERIOD_RX.search(sec)
    return {"items": [{"name": n, "pct": round(v, 2)} for n, v in items], "period": pm.group(0) if pm else None,
            "not_split": round(max(0.0, 100 - tot), 2), "how": "RHP segment table (first period column)"}


def mix(text: str) -> dict:
    sec = _section(text, MIX_HEADS, 2500)
    if not sec:
        return {"mix": None, "why": "the RHP summary has no revenue split by segment"}
    got = mix_rows(sec)
    if got:
        return {"mix": got, "why": None}
    from .ipo_profile import business_mix
    b = business_mix(_flat(sec))
    if b.get("ok"):
        return {"mix": dict(b["mix"], how="RHP segment section"), "why": None}
    return {"mix": None, "why": "the RHP's segment section gives no revenue shares that add up for one period"}


def _date_after(text: str, label: str, span: int = 260) -> Optional[date]:
    for m in re.finditer(label, text, re.I):
        d = _DATE.search(text[m.end(): m.end() + span])
        if d:
            mon, dd, yy = (d.group(1), d.group(2), d.group(3)) if d.group(1) else (d.group(5), d.group(4), d.group(6))
            try:
                return datetime.strptime(f"{mon} {dd} {yy}", "%B %d %Y").date()
            except ValueError:
                continue
    return None


def timetable(text: str, close: Optional[date]) -> dict:
    """Expected allotment and listing dates from the RHP's indicative timetable (checked against the closing date)."""
    allot = _date_after(text, r"finali[sz]ation of (?:the )?basis of allotment")
    listing = _date_after(text, r"commencement of trading")

    def ok(d):
        return d if (d and close and 0 <= (d - close).days <= 10) else None
    allot, listing = ok(allot), ok(listing)
    if allot and listing and listing < allot:
        allot = listing = None
    return {"allotment": allot.isoformat() if allot else None, "listing": listing.isoformat() if listing else None}


# ------------------------------------------------------------------ reading the PDF
def pdf_text(data: bytes, want=None) -> str:
    """Text of a PDF, page by page; stops early once want(text) is satisfied, or at the page/time budget."""
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(data))
    out, t0 = [], time.time()
    for i, pg in enumerate(r.pages):
        if i >= MAX_PAGES or time.time() - t0 > TIME_BUDGET:
            break
        try:
            out.append(pg.extract_text() or "")
        except Exception:  # noqa: BLE001 - one broken page must not lose the rest
            out.append("")
        if want and i % 10 == 9 and want(clean("\n".join(out))):
            break
    return clean("\n".join(out))


def pdf_from_zip(data: bytes) -> Optional[bytes]:
    """The RHP inside NSE's zip (the largest PDF in it), or the bytes themselves when NSE served a PDF."""
    if data[:4] == b"%PDF":
        return data
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return None
    pdfs = [i for i in z.infolist() if i.filename.lower().endswith(".pdf") and i.file_size < MAX_ZIP]
    if not pdfs:
        return None
    return z.read(max(pdfs, key=lambda i: i.file_size))


def keep_text(sym: str, text: str) -> None:
    """Save the opening of the RHP text (where the summary is) and the timetable lines, for checking the readers."""
    try:
        from .ipo import RAW_DIR
        parts = [text[:400_000]]
        for rx in (r"(?i)report\s+(?:titled|entitled)", r"(?i)commencement\s+of\s+trading"):
            for m in list(re.finditer(rx, text))[:3]:
                parts.append(text[max(0, m.start() - 1500): m.end() + 1500])
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        (RAW_DIR / f"rhp_{sym}.txt").write_text("\n\n=====\n\n".join(parts), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def read(text: str, close: Optional[date]) -> dict:
    a, ind, mx = about(text), industry(text), mix(text)
    return {"about": a, "about_why": None if a else "the RHP has no business summary in the usual form; open the RHP",
            "rhp_industry": ind, "mix": mx["mix"], "mix_why": mx["why"], **timetable(text, close)}


def fetch(rhp_url: str) -> bytes:
    from . import calendars
    last = None
    for attempt in range(2):
        try:
            r = calendars._nse_session().get(rhp_url, timeout=max(60, config.REQUEST_TIMEOUT), stream=True)
            if r.status_code == 404:
                raise FileNotFoundError("NSE has not published the RHP file yet")
            if r.status_code != 200:
                raise RuntimeError(f"NSE answered {r.status_code}")
            buf = io.BytesIO()
            for chunk in r.iter_content(1 << 16):
                buf.write(chunk)
                if buf.tell() > MAX_ZIP:
                    raise RuntimeError("RHP file too large")
            data = buf.getvalue()
            if data[:2] != b"PK" and data[:4] != b"%PDF":
                raise RuntimeError("NSE did not send the RHP file")
            return data
        except FileNotFoundError:
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            calendars._nse["s"] = None
    raise RuntimeError(f"RHP not downloadable: {str(last)[:80]}")


def profile(rhp_url: Optional[str], close: Optional[date], sym: str = "") -> dict:
    """One issue's RHP profile; every missing field carries its reason."""
    empty = {"about": None, "mix": None, "rhp_industry": None, "allotment": None, "listing": None}
    if not rhp_url:
        why = "NSE lists no RHP for this issue yet"
        return {**empty, "about_why": why, "mix_why": why, "rhp": None}
    try:
        pdf = pdf_from_zip(fetch(rhp_url))
        if not pdf:
            raise RuntimeError("the RHP file holds no PDF")
        text = pdf_text(pdf, lambda t: bool(about(t)) and bool(industry(t)) and bool(timetable(t, close)["listing"]))
        if sym:
            keep_text(sym, text)
        out = read(text, close)
    except Exception as e:  # noqa: BLE001
        why = f"RHP not readable right now ({str(e)[:70]}); open the RHP"
        return {**empty, "about_why": why, "mix_why": why, "rhp": rhp_url, "retry": True}
    return {**out, "rhp": rhp_url}
