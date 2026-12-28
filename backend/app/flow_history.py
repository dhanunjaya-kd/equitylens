"""Dated delivery history for Smart Money. No account state or inferred investor identity."""
from __future__ import annotations

import logging
import math
import threading
import time
from datetime import date, timedelta
from functools import lru_cache

from . import automation, config, delivery_basis, fiidii, flows, sectors, sessions, store, technicals, universe

WINDOW = 63 * 2 + 19  # 3M, equal prior period and 20 replay endpoints
CALENDAR = "FLOW::SESSIONS::IN"
_log = logging.getLogger(__name__)

# Editorial baskets, 2026-12-27. Deliberately independent of the exchange
# hierarchy. A stock can occur more than once. Never infer membership by name.
THEMES = {
    "Capital markets": "BSE MCX CDSL KFINTECH ANGELONE CAMS IEX MOTILALOFS NUVAMA 360ONE",
    "Electric vehicles": "OLECTRA JBMA TVSMOTOR SONACOMS TATAPOWER ATHERENERG BAJAJ-AUTO M&M EXIDEIND",
    "Defence": "BEL HAL BDL MAZDOCK COCHINSHIP GRSE PARAS DATAPATTNS ZENTEC",
    "Pharma CDMO": "LAURUSLABS DIVISLAB SYNGENE NEULANDLAB SAILIFE PIRAMALPHAR",
    "Electronics": "DIXON KAYNES AMBER SYRMA AVALON CYIENTDLM PGEL",
    "Railways": "RVNL IRFC IRCON TITAGARH RAILTEL RITES IRCTC BEML",
    "IT services": "TCS INFY WIPRO HCLTECH TECHM PERSISTENT COFORGE MPHASIS LTIM",
    "Clean energy": "NTPC TATAPOWER SUZLON IREDA NHPC ADANIGREEN WAAREEENER INOXWIND NTPCGREEN",
    "Banking": "HDFCBANK ICICIBANK KOTAKBANK SBIN BANKBARODA AXISBANK INDUSINDBK PNB CANBK FEDERALBNK",
    "Metals": "TATASTEEL JSWSTEEL HINDALCO VEDL HINDZINC NATIONALUM SAIL NMDC JINDALSTEL",
    "Consumption": "ITC HINDUNILVR TATACONSUM NESTLEIND BRITANNIA VBL MARICO DABUR TITAN TRENT",
    "Data centres": "ANANTRAJ NETWEB E2E TECHNOVIS LT",
    "Auto components": "SONACOMS BOSCHLTD MOTHERSON UNOMINDA EXIDEIND BHARATFORG TIINDIA",
    "Power equipment": "POWERINDIA ABB SIEMENS BHEL CGPOWER SUZLON INOXWIND",
}


def _calendar(end: date) -> list[str]:
    if config.DEMO:
        return sorted((end - timedelta(days=i)).isoformat() for i in range(225)
                      if (end - timedelta(days=i)).weekday() < 5)[-WINDOW:]
    saved = (store.get_company(CALENDAR) or (0, {}))[1].get("dates", [])
    if saved and saved[-1] == end.isoformat() and len(saved) >= WINDOW:
        return saved
    # Use the same index as sessions.latest, with a full year for replay.
    recent = (store.get_company("SESSION::IN") or (0, {}))[1].get("days", [])
    try:
        candles = technicals._yahoo(sessions.INDEX["IN"], "1y")
    except Exception:
        if not recent:
            raise
        candles = []
    # The short index feed can carry a settled session before the year-long feed.
    # Merge only overlapping calendars so a long offline period cannot hide a gap.
    dates = {b["t"][:10] for b in candles}
    if not dates or dates.intersection(recent):
        dates.update(recent)
    days = sorted(d for d in dates if d <= end.isoformat())[-WINDOW:]
    if not days or (saved and days[-1] < saved[-1]):
        raise ValueError("Incomplete session calendar")
    if saved and len(days) < WINDOW and set(saved).intersection(days):
        days = sorted(set(days + saved))[-WINDOW:]
    store.put_company(CALENDAR, {"dates": days})
    return days


def _observation(row, parts=None, previous_close=None):
    """Delivered rupees and daily return in ppm, plus evidence for action days."""
    close, dq = row.get("close"), row.get("dq")
    if not isinstance(dq, (int, float)) or not math.isfinite(dq) or dq < 0:
        return None
    prev, factor = delivery_basis.reference(row, parts, previous_close)
    if prev is None:
        return None
    move = round((close - prev) / prev * 1_000_000)
    if not move and close != prev:
        move = 1 if close > prev else -1
    point = (round(close * dq, 2), move)
    if factor != 1:
        return (*point, {"factor": factor, "basis": prev, "close": close, "delivered": dq})
    return point


def _read_day(iso, allow_download):
    return flows._bhav_day(date.fromisoformat(iso), online=allow_download) or {}


def _points(rows, events, prior):
    points = {}
    for sym, row in rows.items():
        parts = events.get(sym)
        previous_close = prior.get(sym, {}).get("close") if parts else None
        point = _observation(row, parts, previous_close)
        if point:
            points[sym] = point
        elif row.get("dq") is not None and row.get("prev"):
            points[sym] = (None, None, {"pending": True})
    return points


class History:
    """One paced worker for all index choices. Publish immutable daily snapshots."""
    def __init__(self):
        self.lock = threading.Lock()
        self.days = ()
        self.actions_incomplete = False
        self.loading = False
        self.message = ""
        self.last_start = float("-inf")
        self.last_end = None
        self.online = False
        self.due = 0.0

    def _fill(self, end, online):
        message = ""
        retry = 900
        try:
            saved = (store.get_company(CALENDAR) or (0, {}))[1].get("dates", [])
            try:
                dates = _calendar(end) if online else saved
            except Exception:
                dates = saved
                message = "Session calendar unavailable. Showing saved history."
            events, incomplete = delivery_basis.action_window(dates, online)
            latest = []
            # Keep just a single prior file in memory. Re-evaluate cached raw
            # rows on each refresh, since new action records can change the basis.
            pending = None
            for i in range(len(dates) - 1, -1, -1):
                iso = dates[i]
                try:
                    rows = pending if pending is not None else _read_day(iso, online)
                    pending = None
                except Exception:
                    rows = {}
                    message = "Delivery update interrupted. Saved sessions are still available."
                if not rows:
                    if not latest and iso == dates[-1]:
                        message = message or f"Waiting for the delivery file for {iso}."
                        continue
                    message = message or f"History stops at a missing delivery file for {iso}."
                    break
                if events.get(iso) and i:
                    # Existing, unadjusted reference is checked against the actual
                    # previous session. Never infer an event from a large move.
                    try:
                        pending = _read_day(dates[i - 1], online)
                    except Exception:
                        pending = {}
                points = _points(rows, events.get(iso, {}), pending or {})
                if not any(pt[0] is not None for pt in points.values()):
                    message = f"No usable delivery records for {iso}."
                    break
                latest.append((iso, points))
                # Publish every verified day, never an artificial progress tick.
                with self.lock:
                    if len(latest) >= len(self.days):
                        self.days = tuple(reversed(latest))
                        self.actions_incomplete = incomplete
            if latest:
                with self.lock:
                    self.days = tuple(reversed(latest))
                    self.actions_incomplete = incomplete
            if len(latest) == WINDOW and latest[0][0] == end.isoformat():
                retry = 3600
        except Exception:
            _log.exception("Delivery history refresh failed")
            message = "Could not refresh delivery history. Try again shortly."
        finally:
            with self.lock:
                self.message = message
                self.due = time.monotonic() + retry
                self.loading = False

    def refresh(self, online, requested=False):
        now, end = time.monotonic(), sessions.expected("IN")
        if online and not config.DEMO:
            confirmed = sessions.latest("IN")
            if confirmed:
                end = date.fromisoformat(confirmed)
        with self.lock:
            same_session = self.last_end == end and self.online == online
            if self.loading or (same_session and now < (self.last_start + 30 if requested else self.due)):
                return
            self.loading = True
            self.message = ""
            self.last_start, self.last_end, self.online = now, end, online
        args = (end, online)
        if config.DEMO:
            self._fill(*args)
        else:
            threading.Thread(target=self._fill, args=args, daemon=True, name="delivery-history").start()


@lru_cache(maxsize=2)
def _history(db_path, demo):
    return History()


def build(days, listing, classes, sector_names, cash, demo=False):
    """Keep independent, date-aligned columns. Never replace gaps with zero."""
    dates = [d for d, _ in days]
    listing = {r["symbol"]: r for r in listing}
    baskets = {k: set(v.split()) for k, v in THEMES.items()}
    stocks = []
    for sym, row in listing.items():
        pairs = [values.get(sym) for _, values in days]
        if not any(pairs):
            continue
        cls = classes.get(sym, {})
        sector = cls.get("sector") or sector_names.get(sym) or row.get("industry")
        industry = cls.get("industry")
        themes = [name for name, symbols in baskets.items() if sym in symbols]
        if demo:
            # Use the same sample tickers and daily files as the rest of the app.
            industry = sector
            themes = [sector] if sector else []
        stocks.append({"symbol": sym, "name": row.get("name") or sym,
                       "sector": sector, "industry": industry, "themes": themes,
                       "events": {dates[i]: p[2] for i, p in enumerate(pairs) if p and len(p) > 2},
                       "value": [pair[0] if pair else None for pair in pairs],
                       "ppm": [pair[1] if pair else None for pair in pairs]})
    return {"dates": dates, "stocks": stocks, "listed": len(listing), "demo": demo,
            "cash": {kind: [((cash.get(d) or {}).get(kind) or {}).get("net") for d in dates]
                     for kind in ("fii", "dii")}}


def current(requested=False):
    hist = _history(str(config.DB_PATH), config.DEMO)
    auto = config.DEMO or automation.allowed("prices_in")
    hist.refresh(online=auto or requested, requested=requested)
    return hist, auto


def get(which: str, requested=False):
    key = which.upper()
    if key not in universe.LABELS:
        raise ValueError("Unknown stock universe")
    hist, auto = current(requested)
    listing, scope = universe.delivery_listing(key)
    if not config.DEMO and automation.allowed("classify_in"):
        sectors.start_fill([r["symbol"] for r in listing])
    classes, names, cash = sectors.classes(), sectors.sector_map(), fiidii.cash_history()
    # A worker may have published a snapshot while the membership list loaded.
    with hist.lock:
        days, loading, message = hist.days, hist.loading, hist.message
        incomplete = hist.actions_incomplete
    result = build(days, listing, classes, names, cash, config.DEMO)
    return dict(result, universe=key, loading=loading, message=message, automatic=auto, target=WINDOW,
                actions_incomplete=incomplete, scope=scope)
