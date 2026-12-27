"""Dated delivery history for Smart Money. No account state or inferred investor identity."""
from __future__ import annotations

import logging
import math
import threading
import time
from datetime import date, timedelta
from functools import lru_cache

from . import automation, config, fiidii, flows, sectors, sessions, store, technicals, universe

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
    candles = technicals._yahoo(sessions.INDEX["IN"], "1y")
    days = sorted({b["t"][:10] for b in candles if b["t"][:10] <= end.isoformat()})[-WINDOW:]
    if not days or (saved and days[-1] < saved[-1]):
        raise ValueError("Incomplete session calendar")
    if saved and len(days) < WINDOW:
        days = sorted(set(days + saved))[-WINDOW:]
    store.put_company(CALENDAR, {"dates": days})
    return days


def _observation(row):
    """Pair of delivery value in rupees and daily return in parts per million.

    A genuine zero is valid. A flat close retains gross delivery for activity.
    """
    close, prev, dq = row.get("close"), row.get("prev"), row.get("dq")
    if any(x is None or not math.isfinite(x) for x in (close, prev, dq)):
        return None
    if close <= 0 or prev <= 0 or dq < 0:
        return None
    move = round((close - prev) / prev * 1_000_000)
    if not move and close != prev:
        move = 1 if close > prev else -1
    return round(close * dq), move


def _read_day(iso, allow_download):
    key = "BHAV::" + iso
    saved = store.get_company(key)
    rows = saved[1].get("rows") if saved else None
    if not rows and allow_download:
        # An empty holiday cache entry for a confirmed session may be a late file.
        rows = flows._bhav_day(date.fromisoformat(iso), retry_missing=True)
    return {sym: point for sym, row in (rows or {}).items() if (point := _observation(row)) is not None}


class History:
    """One paced worker for all index choices. Publish immutable daily snapshots."""
    def __init__(self):
        self.lock = threading.Lock()
        self.days = ()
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
            previous = dict(self.days)
            latest = []
            for iso in reversed(dates):
                try:
                    points = previous.get(iso) or _read_day(iso, online)
                except Exception:
                    points = {}
                    message = "Delivery update interrupted. Saved sessions are still available."
                if not points:
                    if not latest and iso == dates[-1]:
                        message = message or f"Waiting for the delivery file for {iso}."
                        continue
                    message = message or f"History stops at a missing delivery file for {iso}."
                    break  # never bridge a missing trading session
                latest.append((iso, points))
                # Avoid briefly replacing a full history with a single new day.
                if len(latest) in (1, 5, 10, 21, 42, 63, 126) and len(latest) >= len(self.days):
                    self.days = tuple(reversed(latest))
            if latest:
                self.days = tuple(reversed(latest))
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
        with self.lock:
            same_session = self.last_end == end and self.online == online
            if self.loading or (same_session and now < (self.last_start + 30 if requested else self.due)):
                return
            self.loading = True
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
    baskets = {k: set(v.split()) for k, v in THEMES.items()}
    stocks = []
    for sym, row in {r["symbol"]: r for r in listing}.items():
        pairs = [values.get(sym) for _, values in days]
        if not any(pairs):
            continue
        cls = classes.get(sym, {})
        sector = cls.get("sector") or sector_names.get(sym) or row.get("industry")
        industry = cls.get("industry") or cls.get("basic")
        themes = [name for name, symbols in baskets.items() if sym in symbols]
        if demo:
            # Use the same sample tickers and daily files as the rest of the app.
            industry = sector
            themes = [sector] if sector else []
        stocks.append({"symbol": sym, "name": row.get("name") or sym,
                       "sector": sector, "industry": industry, "themes": themes,
                       "value": [pair[0] if pair else None for pair in pairs],
                       "ppm": [pair[1] if pair else None for pair in pairs]})
    return {"dates": dates, "stocks": stocks, "listed": len(listing), "demo": demo,
            "cash": {kind: [((cash.get(d) or {}).get(kind) or {}).get("net") for d in dates]
                     for kind in ("fii", "dii")}}


def get(which: str, requested=False):
    key = which.upper()
    if key not in universe.LABELS:
        raise ValueError("Unknown stock universe")
    hist = _history(str(config.DB_PATH), config.DEMO)
    auto = config.DEMO or automation.allowed("prices_in")
    hist.refresh(online=auto or requested, requested=requested)
    listing = universe.index_list(key)
    if not config.DEMO and automation.allowed("classify_in"):
        sectors.start_fill([r["symbol"] for r in listing])
    classes, names, cash = sectors.classes(), sectors.sector_map(), fiidii.cash_history()
    # A worker may have published a snapshot while the membership list loaded.
    with hist.lock:
        days, loading, message = hist.days, hist.loading, hist.message
    result = build(days, listing, classes, names, cash, config.DEMO)
    return dict(result, universe=key, loading=loading, message=message, automatic=auto, target=WINDOW)
