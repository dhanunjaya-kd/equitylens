"""Corporate actions for delivery direction. Never modify traded value or raw history."""
from __future__ import annotations

import json
import math
import re
import time
from datetime import date
from fractions import Fraction

from . import calendars, config, flows, store

ACTIONS = "https://www.nseindia.com/api/corporates-corporateActions"
CACHE = "FLOW::EXDATES::1"
# Dated exchange notices also cover omissions in the corporate-actions feed.
# https://nsearchives.nseindia.com/content/circulars/FAOP78078.pdf
# https://nsearchives.nseindia.com/content/circulars/FAOP78133.pdf
NOTICES = {("2026-12-23", "BOSCHLTD"): {"split": 5, "bonus": 4}}

_BONUS = re.compile(r"\bbonus(?:\s+(?:issue|shares?|in|the|ratio|of))*\s*[-:]?\s*(\d+)\s*[:/]\s*(\d+)", re.I)
_UNIT = r"(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)"
_SPLIT = re.compile(r"\bfrom\s*" + _UNIT + r"(?:\s|/|-|per|equity|share|each|\.)*to\s*" + _UNIT, re.I)
_OTHER = re.compile(r"\b(?:de-?merger|amalgamation|scheme of arrangement|consolidation|rights?\s+issue)\b", re.I)


def parse_actions(text, start, end):
    """Return ISO date -> symbol -> event factors. Null means ambiguous, never assume 1."""
    rows = json.loads(text)
    if not isinstance(rows, list) or not rows:
        raise ValueError("No corporate action records")
    by_day = {}
    recognised = 0
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid corporate action record")
        day = calendars._nse_date(str(row.get("exDate") or ""))
        symbol = str(row.get("symbol") or "").strip().upper()
        subject = str(row.get("subject") or row.get("purpose") or "").strip()
        if not symbol or not day or not subject or not start <= day <= end:
            continue
        recognised += 1
        kinds = {}
        if re.search(r"\bbonus\b", subject, re.I):
            kinds["bonus"] = _BONUS.search(subject)
        if re.search(r"\bsplit\b|sub[- ]?division", subject, re.I):
            kinds["split"] = _SPLIT.search(subject)
        if _OTHER.search(subject):
            kinds["other"] = None
        for kind, match in kinds.items():
            parts = by_day.setdefault(day.isoformat(), {}).setdefault(symbol, {})
            value = None
            if match:
                a, b = map(Fraction, match.groups())
                if a > 0 and b > 0:
                    value = float(a / b + int(kind == "bonus"))
                    if value <= 1 or not math.isfinite(value):
                        value = None
            # Duplicate exchange rows do not multiply the same event twice.
            parts[kind] = value if parts.get(kind, value) == value else None
    if not recognised:
        raise ValueError("No dated corporate action records in range")
    return by_day


def action_window(dates, online):
    """One shared lookup per settled window, with dated cache fallback."""
    if config.DEMO or not dates:
        return {}, False
    hit = store.get_company(CACHE)
    saved = hit[1] if hit else {}
    start, end = min(dates), max(dates)
    covered = saved.get("start", "z") <= start and saved.get("end", "") >= end
    fresh = covered and time.time() - hit[0] < 86400
    if online and not fresh:
        try:
            lo, hi = date.fromisoformat(start), date.fromisoformat(end)
            # A short delivery refresh must not evict a longer overlapping window.
            if saved.get("end", "") >= start:
                lo = min(lo, date.fromisoformat(saved["start"]))
                hi = max(hi, date.fromisoformat(saved["end"]))
                if (hi - lo).days > 365:
                    lo, hi = date.fromisoformat(start), date.fromisoformat(end)
            text = flows._nse_text(ACTIONS, params={"index": "equities",
                                    "from_date": lo.strftime("%d-%m-%Y"), "to_date": hi.strftime("%d-%m-%Y")})
            events = parse_actions(text, lo, hi)
            saved = {"start": lo.isoformat(), "end": hi.isoformat(), "events": events}
            store.put_company(CACHE, saved)
            fresh = True
        except (ValueError, TypeError, OverflowError, flows.FlowError):
            pass  # Retain only dated evidence. A failed lookup never replaces the saved record.
    events = saved.get("events", {})
    for (day, sym), notice in NOTICES.items():
        if start <= day <= end:
            parts = events.setdefault(day, {}).setdefault(sym, {})
            for kind, value in notice.items():
                parts[kind] = value if parts.get(kind, value) == value else None
    return events, not fresh


def reference(row, parts=None, previous_close=None):
    """Comparable previous price and event factor. Do not infer splits from price gaps."""
    close, prev = row.get("close"), row.get("prev")
    if not all(isinstance(x, (int, float)) and math.isfinite(x) and x > 0 for x in (prev, close)):
        return None, None
    factor = 1
    if parts:
        if not all(parts.values()) or not previous_close or not math.isfinite(previous_close) or previous_close <= 0:
            return None, None
        factor = math.prod(parts.values())
        basis = previous_close / factor
        if math.isclose(prev, previous_close, abs_tol=0.001):
            prev = basis
        elif not math.isclose(prev, basis, abs_tol=0.01):
            return None, None
        # If the file already carries a rounded adjusted reference, use it once.
    # An exceptional discontinuity is not evidence of a particular action.
    # Quarantine until corroborated instead of manufacturing a factor or a direction.
    if abs(close - prev) > 0.30 * prev + 1e-8:
        return None, None
    return prev, factor
