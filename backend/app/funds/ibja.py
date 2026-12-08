"""India's own gold and silver prices: the IBJA benchmark (ibjarates.com), the rate RBI uses for Sovereign Gold Bonds.

IBJA rates include import duty and customs, and exclude GST (3%) and making charges. Gold is per 10 g, silver per kg.
The home page carries today's AM / PM rates and a table of the previous 30 days' AM and PM rates; both are read here.
"""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime
from typing import Optional

import requests

from .. import calendars, config, store

URL = "https://www.ibjarates.com/"
KEY = "IBJA::rates"
_lock = threading.Lock()
COLS = ["gold999", "gold995", "gold916", "gold750", "gold585", "silver999", "platinum999"]


def _n(s) -> Optional[float]:
    try:
        return float(str(s).replace(",", "").strip())
    except ValueError:
        return None


def parse(html: str) -> dict:
    now = {}
    for key, lab in (("gold999", "Gold999"), ("silver999", "Silver999")):
        for ses in ("AM", "PM"):
            m = re.search(rf'id="lbl{lab}_{ses}"[^>]*>\s*([\d,\.]*)\s*<', html)
            v = _n(m.group(1)) if m and m.group(1) else None
            if v:
                now.setdefault(key, {})[ses] = v
    hist = {}
    for ses, a, b in (("AM", 'id="tab-am"', 'id="tab-pm"'), ("PM", 'id="tab-pm"', None)):
        i = html.find(a)
        if i < 0:
            continue
        j = html.find(b, i) if b else i + 60000
        text = re.sub(r"<[^>]+>", " ", html[i:j if j > 0 else i + 60000])
        for m in re.finditer(r"(\d{2})/(\d{2})/(\d{4})((?:\s+[\d,]+){7})", text):
            d = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
            vals = [_n(x) for x in m.group(4).split()]
            hist.setdefault(d, {})[ses] = dict(zip(COLS, vals))
    return {"now": now, "hist": hist}


def rates(force: bool = False) -> Optional[dict]:
    hit = store.get_company(KEY)
    if hit and not force and time.time() - hit[0] < 1200:
        return hit[1]
    if config.DEMO:                                   # demo / tests: never go online
        return hit[1] if hit else None
    with _lock:
        try:
            r = requests.get(URL, timeout=config.REQUEST_TIMEOUT, headers={"User-Agent": calendars._UA, "Accept": "text/html"})
            r.raise_for_status()
            out = parse(r.text)
            if not out["now"] and not out["hist"]:
                raise ValueError("no rates on the page")
            out["read"] = datetime.now(calendars.IST).strftime("%Y-%m-%d %H:%M")
            # IBJA's page lists only the last few days: keep earlier published rates already saved, so the line grows.
            if hit and isinstance((hit[1] or {}).get("hist"), dict):
                keep = sorted(hit[1]["hist"])[-90:]
                out["hist"] = {**{d: hit[1]["hist"][d] for d in keep}, **out["hist"]}
            store.put_company(KEY, out)
            return out
        except Exception:  # noqa: BLE001
            return hit[1] if hit else None


def card(kind: str, today: str) -> Optional[dict]:
    """Latest IBJA price for 'gold' (999, ₹/10 g) or 'silver' (999, ₹/kg), the previous published rate, and the 30-day series."""
    r = rates()
    if not r:
        return None
    key = {"gold": "gold999", "silver": "silver999"}[kind]
    series = []
    for d in sorted(r["hist"]):
        x = r["hist"][d].get("PM") or r["hist"][d].get("AM") or {}
        if x.get(key):
            series.append((d, x[key]))
    now = r["now"].get(key) or {}
    latest, session, day = None, None, None
    if now:
        session = "PM" if now.get("PM") else "AM"
        latest = now[session]
        # today's figures are shown without a date; they are today's unless they equal the last dated row
        last_d = series[-1][0] if series else None
        same = last_d and r["hist"][last_d].get(session, {}).get(key) == latest
        day = last_d if same else today
    elif series:
        day, latest, session = series[-1][0], series[-1][1], "PM" if r["hist"][series[-1][0]].get("PM") else "AM"
    if not latest:
        return None
    prev = next(((d, v) for d, v in reversed(series) if d < day), None)
    if day not in [d for d, _ in series]:
        series.append((day, latest))
    return {"price": latest, "session": session, "date": day, "unit": "₹ per 10 g" if kind == "gold" else "₹ per kg",
            "purity": "999", "prev": prev[1] if prev else None, "prev_date": prev[0] if prev else None,
            "day": round((latest / prev[1] - 1) * 100, 2) if prev else None, "series": series[-30:], "read": r.get("read")}
