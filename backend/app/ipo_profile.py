"""IPO table: what each company does, where its revenue comes from, its classification and its latest filing.

Nothing here is estimated. Each field is read from one source and shown only when it passes its check:
  about        the company profile on its research page (the same page the stock report reads), first two sentences
  business mix revenue shares the company page states in its key points, e.g. "Pumps (60% in FY25)" or a
               "Revenue mix: Pumps 60%, Valves 40%" line. Kept only when 1–8 parts, each 0–100%, one period, and the
               parts add up to at most 101%. Any share the source does not split is shown as "not split in the source".
  class        NSE's own four-level classification (macro, sector, industry, basic industry) when EquityLens has
               looked the stock up, else the four levels on the company page (it uses NSE's classification too)
  filing       newest NSE corporate announcement for the symbol; for an issue not listed yet, the newest document
               NSE lists for the issue (basis of allotment, anchor allocation, addendum, RHP; bidding parameters and
               forms are not filings)
Issues not listed yet have no company page and no NSE classification, so their about, business mix, industry and
expected allotment / listing dates come from the Red Herring Prospectus NSE links for the issue (see ipo_rhp).
Sector and basic industry stay empty until NSE classifies the stock at listing.
Profiles are built in the background, a few at a time, and saved: 7 days for the profile (an RHP not out yet: looked
for again after 6 hours), 6 hours for the filing.
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter
from datetime import datetime
from typing import Optional

from . import config, flows, store

PROFILE_TTL = 7 * 86400
RHP_RETRY = 6 * 3600          # an RHP not out yet, or not downloadable, is looked for again after 6 hours


def _pkey(sym: str, kind: str) -> str:
    return f"IPO::PROF::v1::{sym}" if kind == "listed" else f"IPO::RHP::v2::{sym}"


def _rhp_ttl(p) -> float:
    p = p if isinstance(p, dict) else {}
    return RHP_RETRY if (p.get("retry") or not p.get("rhp")) else PROFILE_TTL
FILING_TTL = 6 * 3600
NSE_ANN = "https://www.nseindia.com/api/corporate-announcements"
ANN_REFERER = {"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements"}

_q: list[tuple[str, str, str]] = []           # (symbol, kind, series) waiting
_queued: set[str] = set()
_busy: set[str] = set()
_qlock = threading.Lock()
_worker: list[Optional[threading.Thread]] = [None]
STATE = {"done": 0, "errors": 0}


# ------------------------------------------------------------------ parsing (pure, tested)
def first_sentences(text: str, n: int = 2, limit: int = 260) -> Optional[str]:
    t = re.sub(r"\s+", " ", (text or "")).strip()
    t = re.sub(r"\[\d+\]", "", t).strip()
    if not t:
        return None
    parts = re.split(r"(?<=[a-z0-9)\]][.!?])\s+(?=[A-Z])", t)
    out = " ".join(parts[:n]).strip()
    if len(out) > limit:
        cut = out[:limit].rsplit(" ", 1)[0]
        out = cut.rstrip(",;:") + "…"
    return out


_PERIOD = r"(?:(?:H1|H2|9M|Q[1-4])\s*)?FY\s?'?\d{2,4}"
_NAME = r"([A-Z][A-Za-z0-9&/,'.+\- ]{1,48}?)"
# "Pumps (60% in FY25)", "Pumps (~60% of revenue in FY25)", "Pumps (60%)"
_PAREN = re.compile(r"(?:^|[\s:;.,(])(?:[ivx]{1,4}\)|[a-h]\)|\d{1,2}[.)])?\s*" + _NAME +
                    r"\s*[:\-–]?\s*\(\s*(?:~|approx\.?\s*|about\s*)?(\d{1,3}(?:\.\d+)?)\s*%"
                    r"(?:\s*(?:of\s+(?:total\s+)?(?:revenues?|sales|income|topline))?\s*(?:in|for|during)?\s*(" + _PERIOD + r"))?[^)]{0,30}\)")
_HEAD = re.compile(r"(?i)(revenue\s+(?:mix|breakup|break-up|split|share|composition)|segment(?:al)?\s+(?:mix|breakup|revenue|split)|"
                   r"business\s+(?:mix|segments?)|product\s+mix|revenue\s+by\s+segment)\s*(?:\(?(" + _PERIOD + r")\)?)?\s*[:\-–]?")
_INLINE = re.compile(_NAME + r"\s*[:\-–]?\s*(?:~|approx\.?\s*)?(\d{1,3}(?:\.\d+)?)\s*%")
_JUNK = re.compile(r"(?i)^(the|and|of|in|for|with|from|to|its|it|company|revenue|revenues|sales|growth|cagr|yoy|margin|ebitda|share|total|"
                   r"approximately|approx|about|around|nearly|over|its revenue|which|this|that|q[1-4]|h1|9m|fy\d*)\b")
_BAD = re.compile(r"(?i)\b(growth|cagr|yoy|y-o-y|margin|ebitda|stake|holding|promoter|utili[sz]ation|capacity|market share|"
                  r"pledge|dividend|roe|roce|increase|decrease|grew|declined|interest|tax)\b")


def _clean_name(s: str) -> Optional[str]:
    s = re.sub(r"\s+", " ", s).strip(" ,.;:-–")
    s = re.sub(r"(?i)^(?:and|&)\s+", "", s)
    if len(s) < 2 or len(s) > 48 or _JUNK.match(s) or _BAD.search(s):
        return None
    return s


def _pack(items: list[tuple[str, float]], period: Optional[str], how: str) -> Optional[dict]:
    seen, out = set(), []
    for n, p in items:
        k = n.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append({"name": n, "pct": round(p, 1)})
    if not out or len(out) > 8 or any(not (0 < x["pct"] <= 100) for x in out):
        return None
    tot = sum(x["pct"] for x in out)
    if tot > 101:
        return None
    out.sort(key=lambda x: -x["pct"])
    single = len(out) == 1 and out[0]["pct"] >= 95
    rest = round(100 - tot, 1) if tot < 99 else 0
    return {"items": out, "period": (period or "").replace(" ", "").upper().replace("'", "") or None,
            "not_split": rest if rest > 0 else 0, "single": single, "how": how}


def business_mix(key_points: str) -> dict:
    """-> {"ok": True, "mix": {...}} or {"ok": False, "why": "..."}"""
    text = re.sub(r"\s+", " ", (key_points or "")).replace("’", "'")
    text = re.sub(r"\[\d+\]", " ", text)
    if not text.strip():
        return {"ok": False, "why": "the company page has no key points"}
    # 1) a "Revenue mix (FY25): A 60%, B 40%" block
    for m in _HEAD.finditer(text):
        seg = text[m.end(): m.end() + 420]
        period = m.group(2)
        if not period:
            pm = re.search(_PERIOD, seg[:80])
            period = pm.group(0) if pm else None
        items = []
        for im in _INLINE.finditer(seg):
            n = _clean_name(im.group(1))
            if n:
                items.append((n, float(im.group(2))))
            if sum(p for _, p in items) >= 99.5:
                break
        if len(items) >= 2:
            got = _pack(items, period, "revenue-mix line")
            if got:
                return {"ok": True, "mix": got}
    # 2) "Name (60% in FY25)" items; keep the period most of them share
    found = []
    for m in _PAREN.finditer(text):
        n = _clean_name(m.group(1))
        if not n:
            continue
        found.append((n, float(m.group(2)), (m.group(3) or "").replace(" ", "").upper() or None))
    if found:
        per = Counter(p for _, _, p in found if p).most_common(1)
        period = per[0][0] if per else None
        items = [(n, v) for n, v, p in found if (p == period or (p is None and not period))]
        got = _pack(items, period, "segment shares in the key points")
        if got:
            return {"ok": True, "mix": got}
        return {"ok": False, "why": "the revenue shares on the company page don't add up for one period"}
    return {"ok": False, "why": "the company page states no revenue split by business"}


def classification(sym: str, sector_path: list) -> Optional[dict]:
    try:
        from . import sectors
        c = sectors.classes().get(sym)
    except Exception:  # noqa: BLE001
        c = None
    if c and any(c.values()):
        return {**c, "source": "NSE"}
    sp = [x for x in (sector_path or []) if x]
    if len(sp) >= 2:
        sp = sp + [None] * (4 - len(sp))
        return {"macro": sp[0], "sector": sp[1], "industry": sp[2], "basic": sp[3], "source": "company page (NSE classification)"}
    return None


def parse_announcements(text: str) -> list[dict]:
    try:
        j = json.loads(text or "[]")
    except ValueError:
        return []
    rows = j.get("data", j) if isinstance(j, dict) else j
    out = []
    for r in rows if isinstance(rows, list) else []:
        subj = re.sub(r"\s+", " ", str(r.get("desc") or r.get("subject") or "")).strip()
        body = re.sub(r"\s+", " ", str(r.get("attchmntText") or "")).strip()
        raw = str(r.get("an_dt") or r.get("sort_date") or "").strip()
        when = None
        for fmt in ("%d-%b-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%d-%b-%Y"):
            try:
                when = datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue
        if not when or not (subj or body):
            continue
        out.append({"date": when.date().isoformat(), "time": when.isoformat(), "subject": subj or body[:80],
                    "text": first_sentences(body, 1, 160), "url": r.get("attchmntFile") or None, "source": "NSE announcement"})
    out.sort(key=lambda x: x["time"], reverse=True)
    return out


# ------------------------------------------------------------------ fetching
def _company(sym: str) -> tuple[Optional[dict], Optional[str]]:
    """Company page fields from the saved report when there is one, else one page read."""
    hit = store.get_company(sym)
    if hit and isinstance(hit[1], dict) and isinstance(hit[1].get("company"), dict):
        return hit[1]["company"], None
    from . import parser, scraper
    try:
        html, _ = scraper.fetch_company_html(sym)
    except scraper.NotFound:
        return None, "no company page yet (new listings get one within a few days)"
    except Exception as e:  # noqa: BLE001
        return None, f"company page not reachable: {str(e)[:80]}"
    return parser.parse_company(html, sym), None


def _profile(sym: str) -> dict:
    c, why = _company(sym)
    if not c:
        return {"about": None, "about_why": why, "mix": None, "mix_why": why, "cls": None}
    about = first_sentences(c.get("about") or "")
    mx = business_mix(c.get("key_points") or "")
    return {"about": about, "about_why": None if about else "the company page has no description",
            "mix": mx.get("mix"), "mix_why": mx.get("why"), "cls": classification(sym, c.get("sector_path") or []),
            "name": c.get("name")}


def _filing_listed(sym: str) -> dict:
    try:
        text = flows._nse_text(NSE_ANN, {"index": "equities", "symbol": sym}, headers=ANN_REFERER)
    except Exception as e:  # noqa: BLE001
        return {"filing": None, "filing_why": f"NSE announcements not reachable: {str(e)[:80]}"}
    rows = parse_announcements(text or "")
    return {"filing": rows[0] if rows else None, "filing_why": None if rows else "NSE lists no announcement for this symbol yet"}


def _filing_issue(sym: str, series: str) -> dict:
    from . import ipo
    try:
        d = ipo.detail(sym, series or "EQ")
    except Exception as e:  # noqa: BLE001
        return {"filing": None, "filing_why": str(e)[:100]}
    docs = [x for x in (d.get("docs") or []) if not NOT_A_FILING.search(x["title"])]
    if not docs:
        return {"filing": None, "filing_why": "NSE lists no document for this issue yet"}
    best = None
    for p in FILING_PREF:
        best = next((x for x in docs if re.search(p, x["title"], re.I)), None)
        if best:
            break
    best = best or docs[-1]
    return {"filing": {"date": None, "subject": best["title"], "text": None, "url": best["url"], "source": "NSE issue documents"},
            "filing_why": None}


# Issue documents that are forms or bidding parameters, not a filing about the company
NOT_A_FILING = re.compile(r"(?i)security parameters|pre[- ]?anchor|bidding cent|application forms?|ratios|basis of issue price")
FILING_PREF = (r"basis of allotment", r"anchor", r"addendum", r"corrigendum", r"red herring", r"prospectus")


def _issue_close(d: dict) -> Optional["date"]:
    from datetime import date as _d
    per = next((f["v"] for f in d.get("facts") or [] if f["k"] == "Issue Period"), "")
    m = re.findall(r"(\d{1,2}-[A-Za-z]{3}-\d{4})", per or "")
    try:
        return datetime.strptime(m[-1], "%d-%b-%Y").date() if m else None
    except ValueError:
        return None


def _rhp_issue(sym: str, series: str) -> dict:
    """Profile of a company not listed yet, from its RHP on NSE (see ipo_rhp)."""
    from . import ipo, ipo_rhp
    try:
        d = ipo.detail(sym, series or "EQ")
    except Exception as e:  # noqa: BLE001
        why = f"NSE issue page not reachable: {str(e)[:70]}"
        return {"about": None, "about_why": why, "mix": None, "mix_why": why, "retry": True}
    if not d.get("ok"):
        why = "NSE issue page not reachable right now"
        return {"about": None, "about_why": why, "mix": None, "mix_why": why, "retry": True}
    rhp = next((x["url"] for x in d.get("docs") or [] if re.search(r"(?i)red herring", x["title"])), None)
    close = _issue_close(d)
    out = ipo_rhp.profile(rhp, close, sym)
    start = out.get("allotment") or out.get("listing")
    out["lockins_expected"] = ipo.lockins(start, (series or "").upper() == "SME", None) if start else []
    out["lockin_why"] = None if start else "listing date not stated in the RHP timetable yet"
    out["src"] = "RHP"
    return out


def build(sym: str, kind: str, series: str = "EQ") -> dict:
    """One row's profile, from the saved copy when fresh."""
    now = time.time()
    pk, fk = _pkey(sym, kind), f"IPO::FILE::v2::{kind}::{sym}"
    hp, hf = store.get_company(pk), store.get_company(fk)
    if kind == "listed":
        prof = hp[1] if hp and now - hp[0] < PROFILE_TTL else None
        if prof is None:
            prof = _profile(sym)
            store.put_company(pk, prof)
    else:
        prof = hp[1] if hp and now - hp[0] < _rhp_ttl(hp[1]) else None
        if prof is None:
            prof = _rhp_issue(sym, series)
            store.put_company(pk, prof)
    fil = hf[1] if hf and now - hf[0] < FILING_TTL else None
    if fil is None:
        fil = _filing_listed(sym) if kind == "listed" else _filing_issue(sym, series)
        store.put_company(fk, fil)
    return {**prof, **fil, "symbol": sym, "kind": kind, "built": now}


def _run() -> None:
    while True:
        with _qlock:
            if not _q:
                _worker[0] = None
                return
            sym, kind, series = _q.pop(0)
            _queued.discard(f"{kind}:{sym}")
            _busy.add(f"{kind}:{sym}")
        try:
            build(sym, kind, series)
            STATE["done"] += 1
            time.sleep(0.8)             # gentle on the sources and on a busy laptop
        except Exception:  # noqa: BLE001
            STATE["errors"] += 1
        finally:
            with _qlock:
                _busy.discard(f"{kind}:{sym}")


def _enqueue(items: list[tuple[str, str, str]]) -> None:
    with _qlock:
        for it in items:
            k = f"{it[1]}:{it[0]}"
            if k not in _queued and k not in _busy:
                _q.append(it)
                _queued.add(k)
        if _q and not _worker[0]:
            _worker[0] = threading.Thread(target=_run, daemon=True, name="ipo-profiles")
            _worker[0].start()


def get(listed: list[str], issues: list[tuple[str, str]]) -> dict:
    """Saved profiles for the asked rows; the missing or stale ones are queued (answer says which are pending)."""
    if config.DEMO:
        return {"profiles": {}, "pending": [], "demo": True}
    now = time.time()
    out, todo = {}, []
    want = [(s, "listed", "EQ") for s in listed] + [(s, "issue", ser or "EQ") for s, ser in issues]
    for sym, kind, ser in want:
        sym = re.sub(r"[^A-Z0-9&\-]", "", (sym or "").upper())
        if not sym:
            continue
        pk, fk = _pkey(sym, kind), f"IPO::FILE::v2::{kind}::{sym}"
        hp, hf = store.get_company(pk), store.get_company(fk)
        prof_ok = hp and now - hp[0] < (PROFILE_TTL if kind == "listed" else _rhp_ttl(hp[1]))
        fil_ok = hf and now - hf[0] < FILING_TTL
        if prof_ok and fil_ok:
            out[sym] = build(sym, kind, ser)
        else:
            if hp or hf:      # show the older copy meanwhile
                prof = hp[1] if hp else ({} if kind == "listed" else
                                         {"about_why": "reading the RHP from NSE…", "mix_why": "reading the RHP from NSE…"})
                out[sym] = {**prof, **(hf[1] if hf else {}), "symbol": sym, "kind": kind, "stale": True}
            todo.append((sym, kind, ser))
    _enqueue(todo)
    with _qlock:
        pending = sorted({s for s, _, _ in todo})
    return {"profiles": out, "pending": pending, "queue": len(_q)}
