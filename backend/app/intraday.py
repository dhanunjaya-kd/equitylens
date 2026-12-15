"""Experimental NIFTY research. Never place orders or infer direction from a pre-open estimate."""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone

from . import config, store

IST = timezone(timedelta(hours=5, minutes=30))
VERSION = "range-1"
# Minutes from 09:15. The final outcome uses the close of the bar ending at 15:20.
CHECKS = tuple(range(30, 346, 15))
LOG = logging.getLogger(__name__)


def time_at(offset):
    return "%02d:%02d" % divmod(555 + offset, 60)


def minutes(now):
    return now.hour * 60 + now.minute - 555


def assess(view, now):
    """Use only the most recently elapsed quarter-hour, discarding newer partial windows."""
    elapsed = minutes(now)
    mark = elapsed // 15 * 15
    empty = {"version": VERSION, "direction": "skip", "tests": []}
    if now.weekday() >= 5 or elapsed < 0 or elapsed >= 375:
        return dict(empty, reason="Outside the regular weekday window.")
    if elapsed < 30:
        return dict(empty, reason="Wait for the opening range and the next three bars at 09:45 IST.")
    if mark not in CHECKS:
        return dict(empty, reason="No further full test window today.")
    result = dict(empty, at=time_at(mark), start=time_at(mark+5), end=time_at(mark+20), offset=mark)
    n = mark // 5
    series = view["bars"]
    if len(series) < n or view.get("state") == "Delayed or incomplete feed":
        return dict(result, reason="Delayed or missing bars. No direction recorded.")
    last, earlier = series[n-1], series[n-4]
    high, low, op = view["high"], view["low"], view["open"]
    if min(earlier, last, op, low) <= 0 or high <= low:
        return dict(result, reason="The price range is unusable.")
    delta = 100 * (last / earlier - 1)
    change = 100 * (last / op - 1)
    signals = [1 if last > high else -1 if last < low else 0,
               (last > earlier) - (last < earlier), (last > op) - (last < op)]
    result.update(price=last, high=high, low=low, session_open=op, prior=earlier,
                  tests=[{"label": "Opening range", "value": ["Inside", "Above", "Below"][signals[0]], "sign": signals[0]},
                         {"label": "Last 15 minutes", "value": f"{delta:+.2f}%", "sign": signals[1]},
                         {"label": "Since the open", "value": f"{change:+.2f}%", "sign": signals[2]}])
    if not signals[0]:
        return dict(result, reason="The close is inside the opening range.")
    if len(set(signals)) > 1:
        return dict(result, reason="The range, recent move and session move disagree.")
    up = signals[0] == 1
    return dict(result, direction="up" if up else "down",
                reason="All three price checks agree. They share one price series.",
                invalidation=f"A close back {'at or below' if up else 'at or above'} {high if up else low:,.2f} breaks the range condition.")


def grade(check, view):
    """At T+20, compare T+5 with T+20. Stored forecast stays unchanged."""
    if check["direction"] == "skip":
        return {"status": "Skipped"}
    n = check["offset"] // 5
    closes = view["bars"]
    if len(closes) < n + 4:
        return {"status": "Pending"}
    a, b = closes[n], closes[n+3]
    if not a or not b:
        return {"status": "Missing"}
    actual = "up" if b > a else "down" if b < a else "flat"
    return {"status": "Flat" if a == b else "Correct" if actual == check["direction"] else "Incorrect",
            "actual": actual, "from_price": a, "to_price": b, "move": round(100*(b/a-1), 4)}


def replay(snapshot):
    """Reconstruct elapsed windows from one snapshot without writing to the live ledger."""
    view = snapshot["opening"]
    if snapshot["stage"] != "After open" or not view.get("bars"):
        return []
    now = datetime.fromisoformat(snapshot["asof"]).astimezone(IST)
    if now.date().isoformat() != snapshot["day"] or now.weekday() >= 5:
        return []
    start = now.replace(hour=9, minute=15, second=0, microsecond=0)
    bars = view["bars"][:max(0, minutes(now) // 5)]
    results = []
    for mark in CHECKS:
        if mark > len(bars) * 5:
            break
        frame = dict(open=view["open"], low=view["low"], high=view["high"], bars=bars[:mark // 5])
        check = assess(frame, start + timedelta(minutes=mark))
        results.append(dict(check, **grade(check, {"bars": bars})))
    return results


def _prefix():
    return "INTRADAY::" + VERSION + ("::DEMO::" if config.DEMO else "::IN::")


def _insert(key, payload, now):
    with store._lock, store._conn() as con:
        con.execute("INSERT OR IGNORE INTO company(symbol,fetched_at,payload) VALUES (?,?,?)",
                    (key, now.timestamp(), json.dumps(payload, allow_nan=False)))


def ledger(day):
    prefix = _prefix()+day+"::"
    with store._conn() as con:
        items = con.execute("SELECT symbol,payload FROM company WHERE symbol>=? AND symbol<? ORDER BY symbol",
                            (prefix, prefix+"Z")).fetchall()
    saved = {x[0][len(prefix):]: json.loads(x[1]) for x in items}
    return [dict(v, **saved.get(k+"::result", {"status":"Skipped" if v["direction"]=="skip" else "Pending"}))
            for k,v in saved.items() if "::" not in k]


def latest_day():
    prefix = _prefix()
    with store._conn() as con:
        hit = con.execute("SELECT symbol FROM company WHERE symbol>=? AND symbol<? ORDER BY symbol DESC LIMIT 1",
                          (prefix,prefix+"Z")).fetchone()
    return hit[0][len(prefix):][:10] if hit else None


def observe(now, view):
    """No backfilling. Missing input at the sampling minute yields a recorded skip."""
    date = now.date().isoformat()
    prefix = _prefix()+date+"::"
    check = assess(view, now)
    if view["bars"] and "offset" in check and 1 <= minutes(now) - check["offset"] < 5:
        _insert(prefix+check["at"],dict(check, seen=now.isoformat(timespec="seconds")), now)
    for c in ledger(date):
        if c["status"] == "Pending" and minutes(now) >= c["offset"] + 20:
            result = grade(c, view)
            if result["status"] != "Pending" or minutes(now) >= 371:
                if result["status"] == "Pending":
                    result = {"status":"Missing"}
                _insert(prefix+c["at"]+"::result", dict(result, graded=now.isoformat(timespec="seconds")), now)


def _run():
    from . import terminal, session_research as desk
    from time import sleep
    done = None
    while True:
        now = datetime.now(IST)
        offset = minutes(now)
        # Separate lightweight timer. No fresh global board or LLM request on this path.
        slot = (now.date(), offset // 15)
        if now.weekday() < 5 and slot != done and 31 <= offset <= 364 and offset % 15 in (1,2,3,4):
            try:
                bars = terminal.candles("NIFTY", "5m")["bars"]
                actual = datetime.now(IST)
                if (actual.date(),minutes(actual)//15)==slot:
                    frame = desk.opening(bars, actual, None)
                    if len(frame["bars"]) >= slot[1]*3 or minutes(actual)%15 == 4:
                        observe(actual, frame)
                        done = slot
            except Exception:
                LOG.warning("Intraday observation unavailable", exc_info=True)
        elif now.weekday()<5 and 371 <= offset < 375 and done != (now.date(), "final"):
            try:
                bars = terminal.candles("NIFTY", "5m")["bars"]
                actual = datetime.now(IST)
                if actual.date()==now.date():
                    observe(actual, desk.opening(bars,actual,None))
                    done = (now.date(), "final")
            except Exception:
                LOG.warning("Intraday settlement unavailable", exc_info=True)
        sleep(30)


_started = False


def start():
    global _started
    if not _started and not config.DEMO:
        _started = True
        threading.Thread(target=_run, name="intraday-research", daemon=True).start()
