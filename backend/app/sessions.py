"""Which market session is the latest finished one? Scans run once per session, never on a clock.

A session counts only when the market really traded: the index's own daily candle for that day exists
(NIFTY 50 for India, S&P 500 for the US) and the day has settled (India 15:50 IST; a US day settles at
03:00 IST the next morning, after New York's 4 pm close in both daylight-saving states).

So on a Saturday, Sunday or exchange holiday there is no new candle, nothing new is due, and every scan keeps
the values from the last time it ran. No holiday list is typed in: the exchanges' own prices decide.

When the latest candle is missing, recheck every 20 minutes after the close and every three hours
after the first six hours. A delayed candle can still arrive after a presumed holiday.
"""
from __future__ import annotations

import datetime as dt
import threading
import time
from typing import Optional

from . import config, store

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
INDEX = {"IN": "^NSEI", "US": "^GSPC"}
SETTLE = {"IN": dt.time(15, 50), "US": dt.time(3, 0)}
RETRY_S = 20 * 60            # candle not posted yet: ask again after 20 minutes
GIVE_UP_H = 6                # ...for 6 hours after the settle time; after that the day was a holiday
_lock = threading.Lock()
_memo: dict = {}


def settle_at(market: str, day: dt.date) -> dt.datetime:
    """IST moment from which `day`'s final candle can be expected."""
    if market == "US":
        return dt.datetime.combine(day + dt.timedelta(days=1), SETTLE["US"], IST)
    return dt.datetime.combine(day, SETTLE["IN"], IST)


def expected(market: str, now: Optional[dt.datetime] = None) -> dt.date:
    """Latest weekday whose settle time has passed: the newest session there could be (a holiday may still remove it)."""
    now = now or dt.datetime.now(IST)
    day = now.astimezone(IST).date()
    for _ in range(10):
        if day.weekday() < 5 and settle_at(market, day) <= now:
            return day
        day -= dt.timedelta(days=1)
    return day


def _index_days(market: str) -> list[str]:
    from . import technicals
    bars, meta = technicals._yahoo(INDEX[market], "1mo", with_meta=True)
    bars = technicals.apply_meta(bars, meta)
    return [b["t"][:10] for b in bars]


_fetching: set = set()
FAIL_RETRY_S = 5 * 60        # Yahoo didn't answer: keep what is known and ask again in 5 minutes (never on every call)


def latest(market: str, now: Optional[dt.datetime] = None) -> Optional[str]:
    """ISO date of the latest finished session, from the index's real candles. None when it cannot be checked yet
    (offline before the first check). Demo mode: the weekday rule.
    Never makes a page wait: one thread asks Yahoo, every other caller gets the last known answer meanwhile,
    and a failed check is not repeated for 5 minutes."""
    market = market.upper()
    now = now or dt.datetime.now(IST)
    want = expected(market, now)
    if config.DEMO:
        return want.isoformat()
    key = f"SESSION::{market}"
    ts = now.timestamp()
    with _lock:
        saved = _memo.get(key)
        if saved is None:
            hit = store.get_company(key)
            saved = hit[1] if hit else {}
            _memo[key] = saved
        known = saved.get("session")
        if saved.get("for") == want.isoformat() and (
                (saved.get("final") and known == want.isoformat()) or ts < saved.get("recheck_at", 0)):
            return known
        if ts < saved.get("failed_until", 0) or key in _fetching:
            return known
        _fetching.add(key)
    try:
        try:
            days = [d for d in _index_days(market) if d <= want.isoformat()]
        except Exception:  # noqa: BLE001 - offline / rate-limited: keep what was known, try again later
            with _lock:
                _memo[key] = dict(saved, failed_until=ts + FAIL_RETRY_S)
            return known
        if not days or (known and known <= want.isoformat() and max(days) < known):
            with _lock:
                _memo[key] = dict(saved, failed_until=ts + FAIL_RETRY_S)
            return known
        found = max(days)
        late = now - settle_at(market, want)
        final = found == want.isoformat() or late >= dt.timedelta(hours=GIVE_UP_H)
        out = {"for": want.isoformat(), "session": found, "days": sorted(set(days)), "final": final, "checked": ts,
               "recheck_at": ts + (3 * 3600 if final else RETRY_S), "index": INDEX[market]}
        with _lock:
            _memo[key] = out
        store.put_company(key, out)
        return found
    finally:
        with _lock:
            _fetching.discard(key)


def fresh(market: str, saved_ts: Optional[float], now: Optional[dt.datetime] = None) -> bool:
    """Was something saved after the latest finished session closed? Then nothing newer exists to scan.
    Unknown session (offline, never checked) keeps what is saved."""
    if not saved_ts:
        return False
    s = latest(market, now)
    if s is None:
        return True
    return saved_ts >= settle_at(market.upper(), dt.date.fromisoformat(s)).timestamp()


def is_holiday_gap(market: str, now: Optional[dt.datetime] = None) -> bool:
    """The expected weekday turned out to have no session (exchange holiday)."""
    s = latest(market, now)
    return s is not None and s < expected(market.upper(), now).isoformat()


def describe(market: str, session: Optional[str]) -> str:
    if not session:
        return "not checked yet"
    d = dt.date.fromisoformat(session)
    return f"{d.strftime('%a %d %b')} close"
