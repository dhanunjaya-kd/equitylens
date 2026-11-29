"""Scans once per market session, the saved-candle top-up, scan fail-fast, SEC identity and the Git-folder updater
(offline):  python tests/test_sessions.py"""
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

os.environ["EQL_DEMO"] = "1"
os.environ.setdefault("EQL_DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import automation, config, movers, service, sessions, store, us  # noqa: E402

store.init()
at = lambda *a: datetime(*a, tzinfo=sessions.IST)   # noqa: E731

# Real NSE / NYSE trading days around the test dates. 2026-11-26 is Thanksgiving: NYSE closed, NSE open.
IN_DAYS = ["2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30", "2026-12-01"]
US_DAYS = ["2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-27", "2026-11-30", "2026-12-01"]


class Live:
    """Run sessions.py as in the real app (not demo), with the index candles given here instead of Yahoo."""
    def __init__(self, days_by_market, posted_upto=None):
        self.days, self.calls, self.upto = days_by_market, [], posted_upto or {}

    def __enter__(self):
        self.old = (config.DEMO, sessions._index_days)
        config.DEMO = False
        sessions._memo.clear()
        for m in ("IN", "US"):
            store.put_company(f"SESSION::{m}", {})

        def days(market):
            self.calls.append(market)
            cut = self.upto.get(market, "9999")
            return [d for d in self.days[market] if d <= cut]
        sessions._index_days = days
        return self

    def __exit__(self, *a):
        config.DEMO, sessions._index_days = self.old
        sessions._memo.clear()


def ts(*a):
    return at(*a).timestamp()


def test_latest_session_follows_real_candles():
    with Live({"IN": IN_DAYS, "US": US_DAYS}) as L:
        assert sessions.latest("IN", at(2026, 11, 29, 16, 52)) == "2026-11-27"       # Sunday: Friday's close
        assert sessions.latest("IN", at(2026, 11, 30, 10, 0)) == "2026-11-27"        # Monday morning: still Friday
        assert sessions.latest("IN", at(2026, 11, 30, 16, 0)) == "2026-11-30"        # Monday after 15:50
        assert sessions.latest("US", at(2026, 11, 27, 9, 0)) == "2026-11-25"         # Thanksgiving: no US session on the 26th
        assert sessions.latest("US", at(2026, 11, 28, 9, 0)) == "2026-11-27"         # Saturday morning IST: Friday's US close
        assert sessions.latest("US", at(2026, 11, 30, 20, 0)) == "2026-11-27"        # Monday evening IST: US Monday not over
        assert sessions.latest("US", at(2026, 12, 1, 3, 5)) == "2026-11-30"          # Tuesday 03:05 IST: US Monday settled
        n = len(L.calls)
        for h in range(9, 23):                                                       # Sunday, opened all day: no more checks
            sessions.latest("IN", at(2026, 11, 29, h, 0))
        assert len(L.calls) == n + 1          # one check for the new expected day (Friday), then it is final


def test_candle_not_posted_yet_is_checked_again():
    with Live({"IN": IN_DAYS}, {"IN": "2026-11-27"}) as L:
        assert sessions.latest("IN", at(2026, 11, 30, 15, 55)) == "2026-11-27"       # Monday's candle not out yet
        n = len(L.calls)
        sessions.latest("IN", at(2026, 11, 30, 16, 0))
        assert len(L.calls) == n                                                    # waits 20 minutes
        L.upto = {}
        assert sessions.latest("IN", at(2026, 11, 30, 16, 20)) == "2026-11-30"       # posted: found on the next check


def test_failed_check_is_not_repeated_on_every_page():
    with Live({"IN": IN_DAYS}) as L:
        assert sessions.latest("IN", at(2026, 11, 28, 11, 0)) == "2026-11-27"
        calls = []

        def down(market):
            calls.append(market)
            raise RuntimeError("Yahoo HTTP 429")
        sessions._index_days = down
        t0 = time.time()
        for m in range(0, 60, 2):                                   # Monday after the close: many page loads in 2 minutes
            assert sessions.latest("IN", at(2026, 11, 30, 16, m // 60 + 1, m % 60)) == "2026-11-27"   # last known answer
        assert len(calls) == 1 and time.time() - t0 < 2           # asked Yahoo once, nobody waited
        sessions._index_days = lambda market: IN_DAYS
        assert sessions.latest("IN", at(2026, 11, 30, 16, 7)) == "2026-11-30"                       # 5 minutes later: found


def test_once_per_session_like_the_user_described():
    """Saturday: scans once. Saturday again, Sunday, Monday morning and market hours: nothing. Monday after the close: once."""
    with Live({"IN": IN_DAYS, "US": US_DAYS}):
        assert automation.scan_due("IN", at(2026, 11, 28, 11, 0), None)                       # Saturday, first opening
        done = ts(2026, 11, 28, 11, 40)                                                       # ...the scan finishes
        for when in [at(2026, 11, 28, 18, 0), at(2026, 11, 29, 9, 0), at(2026, 11, 29, 22, 0),
                     at(2026, 11, 30, 9, 0), at(2026, 11, 30, 12, 0), at(2026, 11, 30, 15, 45)]:
            assert not automation.scan_due("IN", when, done), when
        assert automation.scan_due("IN", at(2026, 11, 30, 16, 0), done)                       # Monday's close: due once
        assert not automation.scan_due("IN", at(2026, 11, 30, 21, 0), ts(2026, 11, 30, 16, 30))
        assert not automation.ipo_due(at(2026, 11, 29, 10, 0), ts(2026, 11, 28, 10, 0))       # IPO lists: same rule
        assert automation.ipo_due(at(2026, 11, 30, 16, 0), ts(2026, 11, 28, 10, 0))
        # US: Saturday's scan covers Friday; nothing again until the US Monday close (Tuesday 03:00 IST)
        us_done = ts(2026, 11, 28, 12, 0)
        assert not automation.scan_due("US", at(2026, 11, 30, 20, 0), us_done)
        assert automation.scan_due("US", at(2026, 12, 1, 7, 0), us_done)


def test_holiday_runs_nothing_new():
    days = [d for d in IN_DAYS if d != "2026-11-25"]                                          # pretend NSE was shut on Wed 25th
    with Live({"IN": days}):
        done = ts(2026, 11, 24, 17, 0)                                                        # Tuesday's close scanned
        assert sessions.latest("IN", at(2026, 11, 25, 22, 0)) == "2026-11-24"
        for h in (16, 18, 20, 23):
            assert not automation.scan_due("IN", at(2026, 11, 25, h, 0), done)                # opened all holiday: nothing
        assert automation.scan_due("IN", at(2026, 11, 26, 16, 0), done)


def test_price_list_uses_the_session_rule():
    with Live({"IN": IN_DAYS, "US": US_DAYS}):
        key = movers._key("IN")
        store.put_company(key, {"rows": [{"symbol": "AAA", "scan": {"tags": []}}], "universe": "N500"})
        movers._meta_memo.clear()
        store.put_company("PATTERNS::IN", {"rows": []})
        assert movers.is_stale("IN") is False             # saved now (after the latest close): stays as it is


def test_saved_candles_topped_up_and_split_detected():
    def bars(days, start=100.0):
        return [{"t": d, "o": start + i, "h": start + i, "l": start + i, "c": start + i, "v": 10} for i, d in enumerate(days)]
    saved = bars([f"2026-10-{d:02d}" for d in range(1, 29)])
    recent = bars([f"2026-10-{d:02d}" for d in range(20, 32)], start=119.0)       # same prices on shared days
    got = movers.merge_recent(saved, recent)
    assert got and got[-1]["t"] == "2026-10-31" and len(got) == 31
    assert [b["t"] for b in got] == sorted(b["t"] for b in got)
    split = bars([f"2026-10-{d:02d}" for d in range(20, 32)], start=119.0 / 2)    # 2-for-1 split: history must reload
    assert movers.merge_recent(saved, split) is None
    assert movers.merge_recent(saved, []) is None
    movers._save_bars("US:ZZZ", got)
    assert movers._load_bars("US:ZZZ") == got


def test_scan_stops_on_the_same_failure_and_records_why():
    old = service.get_payload
    calls = []

    def fail(sym, **kw):
        calls.append(sym)
        raise us.USFetchError(us.NEEDS_ID)
    service.get_payload = fail
    old_list, old_delay = service.us_scan_list, config.US_SCAN_DELAY_SECONDS
    service.us_scan_list = lambda which, cap: ([{"symbol": f"US:T{i:02d}", "name": "", "industry": ""} for i in range(40)], "test list")
    config.US_SCAN_DELAY_SECONDS = 0
    try:
        service.start_scan(market="US", which="ALL", min_cap=300, block=True, record_done=True)
    finally:
        service.get_payload, service.us_scan_list, config.US_SCAN_DELAY_SECONDS = old, old_list, old_delay
    assert len(calls) == service.FAIL_STREAK                        # stopped, not 40 failures
    st = service.scan_status("US")
    assert "Settings → US data (SEC)" in st["last"]["stopped"]
    assert store.get_company("SCANDONE::US")[1]["stopped"]           # no automatic retry until the next close
    assert not st["running"]


def test_scan_paused_for_update_carries_on_after_restart():
    old = service.get_payload
    store.put_company("SCANDONE::IN", {})
    before = store.stamp("SCANDONE::IN")

    def slow(sym, **kw):
        service.stop_scan(for_update=True)              # the update button was pressed mid-scan
        raise RuntimeError("stop")
    service.get_payload = slow
    try:
        service.start_scan(market="IN", which="N500", symbols=["AAA", "BBB", "CCC"], block=True, record_done=True)
    finally:
        service.get_payload = old
    assert store.stamp("SCANDONE::IN") == before         # not counted as finished: it runs again after the restart


def test_daily_scan_reads_only_what_changed():
    import datetime as _dt
    now = time.time()
    store.put_company("US:OLDCO", {"company": {}})
    store.put_company("US:FILED", {"company": {}})
    store.put_company("US:QUIET", {"company": {}})
    with store._conn() as c:                                                   # pretend: read 40 / 2 / 2 days ago
        for k, d in (("US:OLDCO", 40), ("US:FILED", 2), ("US:QUIET", 2)):
            c.execute("UPDATE company SET fetched_at=? WHERE symbol=?", (now - d * 86400, k))
    old = us.filers_since
    us.filers_since = lambda a, b: {"US:FILED": _dt.date.today().isoformat(), "US:QUIET": (_dt.date.today() - _dt.timedelta(days=5)).isoformat()}
    try:
        p = service.refresh_plan("US", ["US:OLDCO", "US:FILED", "US:QUIET", "US:NEWCO"])
    finally:
        us.filers_since = old
    assert p["new"] == {"US:NEWCO"}
    assert p["filed"] == {"US:FILED"}                     # QUIET filed before it was last read: nothing new
    assert p["roll"] == {"US:OLDCO"}                      # older than 30 days
    assert p["fetch"] == {"US:NEWCO", "US:FILED", "US:OLDCO"}


def test_reprice_moves_price_based_figures_only():
    c = {"ratios": {"current_price": 100.0, "pe": 20.0, "market_cap": 1000.0, "dividend_yield": 2.0, "roce": 18.0}}
    bars = [{"t": f"2026-01-{(i % 28) + 1:02d}", "o": 100, "h": 130 if i == 100 else 110, "l": 90, "c": 100, "v": 1} for i in range(250)]
    bars[-1] = dict(bars[-1], c=110.0, t="2026-11-27")
    got = service.reprice(c, bars)["ratios"]
    assert got["current_price"] == 110.0 and abs(got["pe"] - 22.0) < 1e-9 and abs(got["market_cap"] - 1100.0) < 1e-9
    assert abs(got["dividend_yield"] - 2.0 / 1.1) < 1e-9 and got["roce"] == 18.0 and got["high"] == 130 and got["low"] == 90


def test_sec_daily_index_parsing():
    text = """Description:           Daily Index of EDGAR Dissemination Feed by Form Type
Form Type   Company Name                                                  CIK         Date Filed  File Name
---------------------------------------------------------------------------------------------------------------------------------------------
10-Q        APPLE INC                                                     320193      20261127    edgar/data/320193/0000320193-26-000100.txt
8-K         SOME CO                                                       111         20261127    edgar/data/111/x.txt
10-K/A      OTHER  CO  INC                                                222         20261127    edgar/data/222/y.txt
"""
    assert us.parse_form_index(text) == {320193, 222}


def test_sec_identity():
    assert us.identity()["set"] is False or us.identity()["from"] == ".env"
    try:
        us.set_identity("Me", "not-an-email")
        raise AssertionError("bad email accepted")
    except ValueError:
        pass
    got = us.set_identity("Dhanu Research", "me@example.com")
    assert got == {"name": "Dhanu Research", "email": "me@example.com", "set": True, "from": "settings"}
    assert us.user_agent() == "Dhanu Research me@example.com"
    assert us.sec_headers()["User-Agent"] == "Dhanu Research me@example.com"


def _git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def test_git_folder_update_lists_changes_and_fast_forwards():
    from app import desktop_updates as up
    tmp = Path(tempfile.mkdtemp())
    origin, mine, other = tmp / "origin.git", tmp / "mine", tmp / "other"
    _git(tmp, "init", "--bare", "-b", "main", str(origin))
    _git(tmp, "clone", str(origin), str(other))
    for d in (other,):
        _git(d, "config", "user.email", "t@example.com")
        _git(d, "config", "user.name", "t")
    (other / "backend").mkdir()
    (other / "backend" / "requirements.txt").write_text("requests\n")
    (other / "README.md").write_text("v1\n")
    _git(other, "add", "-A")
    _git(other, "commit", "-m", "first")
    _git(other, "push", "-q", "origin", "main")
    _git(tmp, "clone", str(origin), str(mine))
    (other / "README.md").write_text("v2\n")
    _git(other, "commit", "-am", "Faster US scans")
    (other / "backend" / "requirements.txt").write_text("requests\nlxml\n")
    _git(other, "commit", "-am", "Add a package")
    _git(other, "push", "-q", "origin", "main")

    old = (up.git_root, up.scans_running, up._restart_server, up.next_check, dict(up.snapshot))
    restarted, pips = [], []
    real_run = subprocess.run

    def run(cmd, *a, **kw):
        if cmd[:3] == [sys.executable, "-m", "pip"]:
            pips.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return real_run(cmd, *a, **kw)
    up.git_root = lambda: mine
    up.scans_running = lambda: False
    up._restart_server = lambda: restarted.append(True)
    up.BACKEND_SAVED = up.BACKEND
    try:
        up.next_check = 0
        up.set_state("idle")
        up.git_check()
        st = dict(up.snapshot)
        assert st["phase"] == "ready" and st["behind"] == 2 and st["packages"] is True
        assert [c["title"] for c in st["commits"]] == ["Add a package", "Faster US scans"]
        up.BACKEND = mine / "backend"
        up.subprocess.run = run
        up.git_apply()
        for _ in range(100):
            if restarted or up.snapshot["phase"] == "error":
                break
            time.sleep(0.05)
        assert restarted, up.snapshot
        assert (mine / "README.md").read_text() == "v2\n"
        assert pips, "new packages were not installed"
        # a file I changed myself that the next update also changes: stop and say which
        (other / "README.md").write_text("v3\n")
        _git(other, "commit", "-am", "Third")
        _git(other, "push", "-q", "origin", "main")
        (mine / "README.md").write_text("my own edit\n")
        up.draining = False
        up.git_check()
        assert up.snapshot["phase"] == "error" and "README.md" in up.snapshot["message"]
    finally:
        up.subprocess.run = real_run
        up.git_root, up.scans_running, up._restart_server, up.next_check = old[:4]
        up.BACKEND = up.BACKEND_SAVED
        up.draining = False
        up.snapshot.clear()
        up.snapshot.update(old[4])


if __name__ == "__main__":
    fails = 0
    tests = [(k, v) for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)]
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except Exception as e:  # noqa: BLE001
            fails += 1
            print("  FAIL", name, "->", repr(e))
    print(f"{len(tests) - fails} passed, {fails} failed")
    sys.exit(1 if fails else 0)
