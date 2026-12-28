"""Scans and background jobs: every scan EquityLens runs, in one list (Settings -> Scans), each with Auto / Manual.

Mode
  * Auto (default): when the app starts (after 5 s) and every minute while it runs, each scan that is switched on
    and out of date is started. Heavy scans run ONE AT A TIME in the order of JOBS (the rest wait in the queue);
    light ones run alongside.
  * Manual: nothing starts by itself - not even from opening a page. A scan runs only when "Run now" / "Run all"
    is pressed (those go through the same queue).
  Any single scan can also be switched off (it then runs only when asked).

When each scan is out of date: ONCE PER MARKET SESSION (sessions.py)
  A scan is due only when a market session has finished since it last ran: NIFTY's (India) or the S&P 500's (US)
  own daily candle for that day exists and the day has settled (India 15:50 IST, US 03:00 IST next morning).
  So the first opening after a close runs it once; every later opening - the rest of the evening, Saturday,
  Sunday, an exchange holiday, the next morning and the market hours - shows the saved values and starts
  nothing. The next run comes after the next real close. News, breaking, Pre-market and FII / DII keep their
  own schedules (they are not scans).
  * Market prices (India / US), IPO lists, IPO 2-year history, US stock list: saved before the latest close.
  * Smart Money checks hourly for late reports and retries incomplete feeds every 15 minutes.
  * NSE classification: stocks in the price list whose NSE classification / issued shares are missing or due.
  * Top Picks scan (India: NIFTY 500; US: every listed stock with market cap >= config.US_MIN_CAP $ M): no
    scan has FINISHED since the latest close. A scan cut short by closing the app runs again on the next
    opening and goes quickly through the companies it already fetched (it resumes, it does not start over).
    Never while an entry backtest runs (both use screener.in).
  * Data checks: after each month end, outside market hours (jobs.py).
Nothing runs in demo mode.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta
from typing import Optional

from . import calendars, config, sessions, store

IST = calendars.IST
KEY = "AUTO::tasks"
VERSION = 4
LOOP_S = 60
FIRST_S = 5
_tick_lock = threading.RLock()
# In-process only. A restart can immediately resume unfinished work.
_attempts: dict[str, float] = {}
_RETRY_S = 15 * 60
_started = [False]
_light = {"us_list": False, "ipo": False, "smart_in": False}

# id, name, what it fills, heavy (one at a time), on by default
JOBS = [
    ("prices_in", "Market prices · India", "Market Movers, Scanners, Heatmap, Money flow", True, True),
    ("smart_in", "Smart Money · NSE", "Breadth, delivery, bulk and block deals, disclosures, surveillance", False, True),
    ("fno_in", "F&O watchlist", "Next-session setups", True, True),
    ("classify_in", "NSE classification and shares", "Money flow groups, Heatmap box sizes", False, True),
    ("ipo", "IPO lists (NSE, SEBI, Nasdaq)", "IPO pages, Home", False, True),
    ("ipo_hist_in", "IPO 2-year history · India", "IPO › Last 2 years, Lock-in calendar", True, True),
    ("scan_in", "Top Picks scan · NIFTY 500", "Top Picks, Screener, company scores", True, True),
    ("prices_us", f"Market prices · US (≥ ${config.US_MIN_CAP:g}M)", "US Market Movers, Scanners, Chart patterns, Heatmap, Money flow", True, True),
    ("us_list", "US stock list (Nasdaq)", "All US view, US market caps", False, True),
    ("ipo_hist_us", "IPO 2-year history · US", "US IPO › Last 2 years", True, True),
    ("scan_us", f"Top Picks scan · US stocks ≥ ${config.US_MIN_CAP:g}M", "US Top Picks, Screener, company scores", True, True),
    ("levels", "Data check · support and resistance zones", "Price map tested record", True, True),
    ("entry", "Data check · entry decision record", "Entry card tested record", True, True),
]
IDS = [j[0] for j in JOBS]
HEAVY = {j[0] for j in JOBS if j[3]}
TOGGLES = {j[0]: j[4] for j in JOBS if j[0] not in ("levels", "entry")}     # data checks keep their switch in jobs.py


# ------------------------------------------------------------------ settings
def settings() -> dict:
    hit = store.get_company(KEY)
    s = hit[1] if hit else {}
    en = s.get("enabled", {})
    out = {"v": VERSION, "mode": s.get("mode", "auto"), "enabled": {k: en.get(k, v) for k, v in TOGGLES.items()},
           "last": s.get("last", {}), "requested": list(s.get("requested", []))}
    if hit and s.get("v", 1) < VERSION:
        # Migrate profiles whose former public switches could leave data frozen.
        # Later authenticated operator choices are preserved.
        out.update(mode="auto", enabled=dict(TOGGLES))
        _save(out)
    return out


_status_memo: list = [0.0, None]


def _save(s: dict) -> None:
    store.put_company(KEY, s)
    _status_memo[1] = None


def mode() -> str:
    return settings()["mode"]


def set_mode(m: str) -> dict:
    if m not in ("auto", "manual"):
        raise KeyError(m)
    s = settings()
    s["mode"] = m
    _save(s)
    return status()


def enabled(task: str) -> bool:
    if task in ("levels", "entry"):
        from . import jobs
        return jobs.auto_settings()["enabled"][task]
    return settings()["enabled"].get(task, True)


def allowed(task: str) -> bool:
    """May this scan start by itself (from a page visit or the loop)? Auto mode and the scan switched on."""
    return mode() == "auto" and enabled(task)


def set_enabled(task: str, on: bool) -> dict:
    from . import jobs
    if task in jobs.JOBS:
        jobs.set_auto(task, on)
        return status()
    if task not in TOGGLES:
        raise KeyError(task)
    s = settings()
    s["enabled"][task] = bool(on)
    _save(s)
    return status()


# ------------------------------------------------------------------ schedules
def scan_due(market: str, now: datetime, done_ts: Optional[float]) -> bool:
    """Top Picks: no scan has finished since the latest finished market session closed."""
    return not sessions.fresh(market, done_ts, now)


def ipo_due(now: datetime, last_ts: float) -> bool:
    """IPO lists: loaded before the latest NSE close (live bids during the day: the IPO page's own Refresh)."""
    return not sessions.fresh("IN", last_ts or None, now)


def _since(market: str, now: datetime) -> str:
    return "done for the " + sessions.describe(market, sessions.latest(market, now))


def scan_done_ts(market: str) -> Optional[float]:
    return store.stamp(f"SCANDONE::{market}")


_sym_memo: dict = {}


def _price_symbols(market: str) -> list[str]:
    """Symbols in the saved price list, worked out once per save (the list is several MB)."""
    from . import movers
    key = movers._key(market)
    t = store.stamp(key)
    m = _sym_memo.get(key)
    if m and m[0] == t:
        return list(m[1])
    hit = store.get_company(key)
    syms = [r["symbol"] for r in (hit[1].get("rows", []) if hit else [])]
    _sym_memo[key] = (hit[0] if hit else None, syms)
    return list(syms)


def _ts(key: str) -> Optional[float]:
    return store.stamp(key)          # only the save time: never decode a big list for it


# ------------------------------------------------------------------ each scan: running / progress, due, start, last run
def _state(job: str) -> dict:
    """{"running", "done", "total", "started"} for one scan."""
    from . import ipo, jobs, movers, sectors, service
    if job == "fno_in":
        from . import fno_scanner
        with fno_scanner.lock:
            return dict(fno_scanner.state)
    if job.startswith("prices_"):
        st = movers.STATE[job[-2:].upper()]
        return {"running": st["running"], "done": st.get("done"), "total": st.get("total"), "started": st.get("started")}
    if job == "classify_in":
        st = sectors.STATE
        return {"running": st["running"], "done": st.get("done"), "total": st.get("total"), "started": st.get("started")}
    if job.startswith("ipo_hist_"):
        st = ipo.HIST_STATE[job[-2:].upper()]
        return {"running": st["running"], "done": st.get("done"), "total": st.get("total"), "started": st.get("started")}
    if job.startswith("scan_"):
        sc = service.SCAN
        run = sc["running"] and sc.get("market") == job[-2:].upper()
        return {"running": run, "done": sc.get("done") if run else None, "total": sc.get("total") if run else None,
                "started": sc.get("started_at") if run else None}
    if job in ("levels", "entry"):
        st = jobs.status(job)
        return {"running": st.get("running", False), "done": None, "total": None, "started": None}
    return {"running": _light.get(job, False), "done": None, "total": None, "started": None}


def _due(job: str, now: datetime, ts: float, s: dict) -> tuple[bool, str]:
    from . import ipo, jobs, movers, sectors, usuniverse
    if job == "smart_in":
        last, info = store.get_company("SMART::check") or (0, {})
        target = sessions.latest("IN", now)
        if info.get("session") != target or not sessions.fresh("IN", last, now):
            return True, "check the latest NSE session"
        if info.get("pending"):
            return True, "waiting for " + ", ".join(info["pending"])
        # Filings and corrections can arrive after the first evening download.
        if ts - last >= 3600:
            return True, "check for new disclosures"
        return False, _since("IN", now)
    if job == "fno_in":
        from . import fno_scanner
        saved = store.get_company(fno_scanner.KEY)
        day = sessions.latest("IN", now)
        due = not saved or bool(day and (saved[1].get("day") or "") < day)
        return (True, "new session") if due else (False, _since("IN", now))
    if job.startswith("prices_"):
        mk = job[-2:].upper()
        return (True, "a market close since the last load") if movers.is_stale(mk) else (False, _since(mk, now))
    if job == "classify_in":
        syms = _price_symbols("IN")
        if not syms:
            return False, "waits for India market prices"
        n = len(sectors.missing(syms))
        return (n > 0, f"{n} stocks to look up" if n else "all looked up")
    if job == "ipo":
        completed = store.stamp("IPO::completed")
        due = any(not sessions.fresh(m, completed, now) for m in ("IN", "US"))
        return (True, "new session or incomplete update") if due else (False, "up to date")
    if job.startswith("ipo_hist_"):
        mk = job[-2:].upper()
        t = _ts(f"IPO::HIST::{mk}")
        if not t:
            return True, "never built"
        return (True, "a market close since the last build") if not sessions.fresh(mk, t, now) else (False, _since(mk, now))
    if job == "us_list":
        t = _ts("USUNIV::listed")
        if not t:
            return True, "never loaded"
        return (True, "a US close since the last load") if not sessions.fresh("US", t, now) else (False, _since("US", now))
    if job.startswith("scan_"):
        if jobs.status("entry").get("running"):
            return False, "waits for the entry backtest (both use screener.in)"
        mk = job[-2:].upper()
        retry = store.stamp(f"SCANRETRY::{mk}")
        if retry and ts - retry < 30 * 60 and scan_due(mk, now, scan_done_ts(mk)):
            return False, "the stock list didn't load; trying again in a few minutes"
        d = scan_due(mk, now, scan_done_ts(mk))
        return (True, "a market close since the last finished scan") if d else (False, _since(mk, now))
    if job in ("levels", "entry"):
        d, why = jobs.due(job, now)
        if d and jobs._market_hours(now):
            return False, "waits for market hours to end"
        return d, why
    return False, ""


def _start(job: str, now: datetime, ts: float, s: dict) -> None:
    from . import ipo, jobs, movers, sectors, service, usuniverse
    if job == "smart_in":
        _light[job] = True
        threading.Thread(target=_smart_refresh, name="smart-money", daemon=True).start()
    elif job == "fno_in":
        from . import fno_scanner
        fno_scanner.status(start=True)
    elif job.startswith("prices_"):
        movers.refresh(job[-2:].upper())
    elif job == "classify_in":
        sectors.start_fill(_price_symbols("IN"))
    elif job == "ipo":
        _light["ipo"] = True
        threading.Thread(target=_ipo_refresh, daemon=True).start()
    elif job.startswith("ipo_hist_"):
        ipo.history(job[-2:].upper(), refresh=True, force=True)
    elif job == "us_list":
        def run():
            try:
                usuniverse.listed(refresh=True)
                usuniverse.nasdaq100(refresh=True)
            finally:
                _light["us_list"] = False
        _light["us_list"] = True
        threading.Thread(target=run, daemon=True).start()
    elif job.startswith("scan_"):
        m = job[-2:].upper()
        s["last"][job + "_started"] = ts
        if m == "IN":
            service.start_scan(market="IN", which="N500", record_done=True)
        else:
            service.start_scan(market="US", which="ALL", min_cap=config.US_MIN_CAP, record_done=True)
    elif job in ("levels", "entry"):
        jobs.start(job)


def _smart_refresh() -> None:
    """Do not wait for a page visit or for the heavy stock scans to finish."""
    from . import flow_history, flows
    try:
        day = sessions.latest("IN") or sessions.expected("IN").isoformat()
        pending = []
        for label, load in (("deals", flows.deals), ("delivery", flows.delivery),
                            ("surveillance", flows.surveillance), ("disclosures", lambda: flows.insiders_in(background=True))):
            try:
                result = load()
                stamp = result.get("date") or result.get("to")
                if (not stamp or stamp < day or result.get("pending") or result.get("saved")
                        or result.get("history_incomplete") or result.get("actions_incomplete")):
                    pending.append(label)
            except Exception:
                pending.append(label)
        if allowed("prices_in"):
            flow_history.current()
        store.put_company("SMART::check", {"session": day, "pending": pending})
        if not pending:
            store.put_company("SMART::completed", {"session": day})
    finally:
        _light["smart_in"] = False


def _ipo_refresh() -> None:
    from . import ipo
    try:
        success = True
        for fn in (ipo.india, ipo.us):
            try:
                rows = fn(refresh=True).get("sources", [])
                if not rows or not all(item.get("ok") for item in rows):
                    success = False
            except Exception:  # noqa: BLE001
                success = False
        if success:
            store.put_company("IPO::completed", {"ok": True})
    finally:
        _light["ipo"] = False


# ------------------------------------------------------------------ the loop
def tick(now: Optional[datetime] = None, ts: Optional[float] = None) -> list[str]:
    """Start what is wanted: asked for (Run now / Run all), or in Auto mode switched on and out of date.
    Heavy scans one at a time, in JOBS order. Returns what was started."""
    from . import desktop_updates
    with _tick_lock, desktop_updates.admit() as allowed:
        return _tick(now, ts) if allowed else []


def _tick(now, ts):
    now = now or datetime.now(IST)
    ts = ts or time.time()
    if config.DEMO:
        return []
    s = settings()
    auto = s["mode"] == "auto"
    started = []
    heavy_busy = any(_state(j)["running"] for j in HEAVY)
    for job in IDS:
        st = _state(job)
        if st["running"]:
            if job in s["requested"]:
                s["requested"].remove(job)
            continue
        asked = job in s["requested"]
        try:
            want = asked or (auto and enabled(job) and _due(job, now, ts, s)[0])
        except Exception:  # one unavailable market must not block the other
            continue
        if job.startswith("scan_") and asked and _state("entry")["running"]:
            want = False                               # stays queued until the entry backtest ends
        if not want:
            continue
        # A failed transfer must not monopolise the heavy queue. A manual
        # owner request can retry immediately. Keep reporting it as due.
        if not asked and job in _attempts and 0 <= ts - _attempts[job] < _RETRY_S:
            continue
        if job in HEAVY:
            if heavy_busy:
                continue                               # waits in the queue
            heavy_busy = True
        try:
            if job in HEAVY or job in _light:
                _attempts[job] = ts
            _start(job, now, ts, s)
            started.append(job)
        except Exception:  # noqa: BLE001 - one scan failing never stops the others
            pass
        if asked:
            s["requested"].remove(job)
    try:
        broker_reminder(now, s)
    except Exception:  # noqa: BLE001
        pass
    _save(s)
    return started


def score_holdings(market: str, symbols: list[str]) -> bool:
    """Only score unranked holdings when the automatic queue is idle."""
    from . import desktop_updates, service
    key = f"holdings_{market}"
    with _tick_lock, desktop_updates.admit() as admitted:
        if not admitted or market not in ("IN", "US") or not allowed(f"scan_{market.lower()}"):
            return False
        if any(_state(j)["running"] for j in HEAVY):
            return False
        now = time.time()
        if now - _attempts.get(key, 0) < _RETRY_S:
            return False
        _attempts[key] = now
        service.start_scan(market=market, symbols=symbols)
        return True


def broker_reminder(now: datetime, s: dict) -> Optional[str]:
    """Weekdays 08:45-10:00 IST, once a day: Telegram note for broker logins that have ended (when Telegram is set up)."""
    from . import alerts, brokers
    day = now.date().isoformat()
    if now.weekday() >= 5 or not ((8, 45) <= (now.hour, now.minute) <= (10, 0)) or s["last"].get("broker_remind") == day:
        return None
    ended = [b["name"] for b in brokers.status("") if b.get("token_time") and
             (b.get("error") or (b.get("valid_until") and b["valid_until"] < now.isoformat(timespec="minutes")))]
    s["last"]["broker_remind"] = day
    if not ended:
        return None
    try:
        alerts.send(f"🔗 <b>Broker login ended</b>: {', '.join(ended)}.\nOpen EquityLens → My Portfolio → Reconnect to keep holdings up to date.")
        return ", ".join(ended)
    except Exception:  # noqa: BLE001 - Telegram not set up: nothing to send
        return None


def run_now(job: str) -> dict:
    if job not in IDS:
        raise KeyError(job)
    s = settings()
    if job not in s["requested"]:
        s["requested"].append(job)
    _save(s)
    tick()
    return status()


def run_all() -> dict:
    s = settings()
    s["requested"] = [j for j in IDS if not _state(j)["running"]]
    _save(s)
    tick()
    return status()


def _loop() -> None:
    time.sleep(FIRST_S)
    while True:
        try:
            tick()
        except Exception:  # noqa: BLE001 - never stop the loop
            pass
        time.sleep(LOOP_S)


def start_background() -> None:
    if config.DEMO or _started[0]:
        return
    _started[0] = True
    threading.Thread(target=_loop, name="automation", daemon=True).start()


# ------------------------------------------------------------------ one list of everything
def status_cached(max_age: float = 3.0) -> dict:
    """status() shared for a few seconds: every open phone, tablet and tab asks for it."""
    if _status_memo[1] is not None and time.time() - _status_memo[0] < max_age:
        return _status_memo[1]
    st = status()
    _status_memo[0], _status_memo[1] = time.time(), st
    return st


def status() -> dict:
    now = datetime.now(IST)
    ts = time.time()
    s = settings()
    last_keys = {"fno_in": "FNO_SCANNER::v1", "prices_in": "MOVERS::v2::IN", "prices_us": "MOVERS::v2::US", "classify_in": "SECTORS::IN",
                 "ipo": "IPO::completed", "ipo_hist_in": "IPO::HIST::IN", "ipo_hist_us": "IPO::HIST::US", "us_list": "USUNIV::listed",
                 "smart_in": "SMART::completed"}
    rows = []
    for job, name, fills, heavy, _ in JOBS:
        st = _state(job)
        try:
            due, why = _due(job, now, ts, s)
        except Exception as e:  # noqa: BLE001
            due, why = False, f"could not check: {e}"[:120]
        last = _ts(last_keys[job]) if job in last_keys else (scan_done_ts(job[-2:].upper()) if job.startswith("scan_") else s["last"].get(job + "_started"))
        if job in ("levels", "entry"):
            from . import jobs
            last = None
            last_date = jobs.status(job).get("result_built")
        else:
            last_date = None
        eta = None
        if st["running"] and st.get("done") and st.get("total") and st.get("started"):
            el = ts - st["started"]
            eta = round(el / st["done"] * (st["total"] - st["done"])) if st["done"] else None
        queued = (job in s["requested"]) and not st["running"]
        rows.append({"id": job, "name": name, "fills": fills, "heavy": heavy, "enabled": enabled(job),
                     "running": st["running"], "progress": {"done": st.get("done"), "total": st.get("total")} if st["running"] else None,
                     "eta_s": eta, "queued": queued, "due": due, "why": why, "last": last, "last_date": last_date})
    run = [r for r in rows if r["running"]]
    done = sum((r["progress"] or {}).get("done") or 0 for r in run)
    total = sum((r["progress"] or {}).get("total") or 0 for r in run)
    always = [{"id": "news", "name": "News and breaking", "schedule": "every 5 minutes, all day", "last": _ts("NEWS::ITEMS")},
              {"id": "premarket", "name": "Pre-market board and NIFTY opening call", "schedule": "weekdays 08:20-09:15, every 9 minutes"},
              {"id": "fiidii", "name": "FII / DII figures", "schedule": "weekdays from 18:00, every 30 minutes", "last": _ts("FIIDII::CASH")}]
    return {"mode": s["mode"], "now": now.isoformat(timespec="minutes"), "tasks": rows, "always": always,
            "overall": {"running": len(run), "queued": sum(1 for r in rows if r["queued"]), "due": sum(1 for r in rows if r["due"] and r["enabled"]),
                        "done": done, "total": total, "pct": round(done / total * 100) if total else None,
                        "names": [r["name"] for r in run]}}
