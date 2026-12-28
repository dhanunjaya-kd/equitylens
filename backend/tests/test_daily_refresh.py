"""Session rollover, delayed reports and offline recovery, without external requests."""
from datetime import date, datetime
import time

import pytest
from fastapi.testclient import TestClient

from app import automation, config, dashboard, flows, movers, sessions, store
from app.main import app


@pytest.fixture
def exchange(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "daily.sqlite3")
    store.init()
    monkeypatch.setattr(config, "DEMO", False)
    monkeypatch.setattr(sessions, "latest", lambda *a: "2026-12-24")
    monkeypatch.setattr(sessions, "expected", lambda *a: date(2026, 12, 25))
    monkeypatch.setattr(flows, "_today", lambda: date(2026, 12, 25))
    monkeypatch.setattr(flows, "_retry_after", {})


BHAV = ("SYMBOL,SERIES,DATE1,PREV_CLOSE,CLOSE_PRICE,TTL_TRD_QNTY,DELIV_QTY,DELIV_PER\n"
        "X,EQ,24-Dec-2026,100,105,100,50,50\nY,EQ,24-Dec-2026,100,95,100,30,30\n"
        "Z,EQ,24-Dec-2026,100,100,100,30,30")


def test_holiday_url_repeats_previous_session(exchange, monkeypatch):
    calls = []
    monkeypatch.setattr(flows, "_nse_text", lambda url: calls.append(url) or BHAV)
    result = dashboard.breadth("IN")
    assert result["day"] == "2026-12-24" and result["total"] == 3
    assert result["adv"] == result["dec"] == result["unch"] == 1
    assert result["up5"] == result["dn5"] == 1 and sum(b["n"] for b in result["dist"]) == 3
    assert not store.stamp("BHAV::DATED::2026-12-25")
    assert store.stamp("BHAV::DATED::2026-12-24")
    assert dashboard.breadth("IN") == result and len(calls) == 2


def test_offline_breadth_keeps_single_session_and_scope(exchange, monkeypatch):
    def down(url):
        raise flows.FlowError("offline")
    monkeypatch.setattr(flows, "_nse_text", down)
    store.put_company(movers._key("IN"), {"rows": [
        {"date": "2026-12-24", "ret": {"1D": 0}}, {"date": "2026-12-24", "ret": {"1D": 2}},
        {"date": "2026-12-23", "ret": {"1D": -10}}, {"date": "2026-12-24", "ret": {}}]})
    b = dashboard.breadth("IN")
    assert b["limited"] and b["total"] == 2 and b["unch"] == 1 and not b["dec"]
    store.put_company("BHAV::DATED::2026-12-24", {"date": "2026-12-24", "rows": flows.parse_bhav(BHAV)})
    assert not dashboard.breadth("IN")["limited"]


def test_recently_saved_old_prices_are_still_due(exchange):
    rows = [{"date": d, "scan": {}} for d in ("2026-12-23", "2026-12-24", "2026-12-23")]
    store.put_company("PATTERNS::IN", {"rows": []})
    snap = (time.time(), {"rows": rows, "universe": "ALL"})
    assert movers.is_stale("IN", snap)
    rows[0]["date"] = "2026-12-24"
    assert not movers.is_stale("IN", snap)


HEADER = 'ï»¿"Date ","Symbol ","Security Name ","Client Name ","Buy / Sell ","Quantity Traded ","Trade Price / Wght. Avg. Price "\n'


def deal(n, client, side="BUY"):
    return f'{n}-DEC-2026,XYZ,XYZ Limited,{client},{side},"1,20,000","1,234.50"\n'


def test_missed_days_deduplication_and_partial_updates(exchange, monkeypatch):
    data = {"bulk_deals": HEADER + deal(22, "A") + deal(23, "B") + deal(24, "C") + deal(24, "D", "SELL"),
            "block_deals": HEADER + deal(22, "A") + deal(24, "C")}

    def source(url, params=None, headers=None):
        if not params or params["optionType"] not in data:
            raise flows.FlowError("offline")
        assert params["csv"] == "true"
        return data[params["optionType"]]

    monkeypatch.setattr(flows, "_nse_text", source)
    today = flows.deals()
    assert today["dates"] == ["2026-12-24", "2026-12-23", "2026-12-22"]
    assert len(today["rows"]) == 2 and sum(bool(r.get("also_bulk")) for r in today["rows"]) == 1
    assert not today["pending"] and not flows.deals("2026-12-23")["pending"]
    assert flows.deals("2026-12-22")["rows"][0]["qty"] == 120000
    assert len(flows.deals_for("XYZ")) == 4
    del data["block_deals"]
    data["bulk_deals"] = HEADER + deal(24, "E")
    store.put_company("DEALS::check", {})
    assert {r["client"] for r in flows.deals()["rows"]} == {"C", "E"}
    data.clear()
    store.put_company("DEALS::check", {})
    assert flows.deals()["date"] == "2026-12-24"
    assert flows.deals("2026-12-21")["pending"] == ["bulk", "block"]


def test_missing_report_not_a_zero_and_new_close_bypasses_ttl(exchange, monkeypatch):
    monkeypatch.setattr(flows, "_nse_text", lambda url, *a, **kw: HEADER + deal(24, "A") if url.endswith("bulk.csv") else None)
    assert flows.deals()["pending"] == ["block"]
    monkeypatch.setattr(sessions, "latest", lambda *a: "2026-12-28")
    monkeypatch.setattr(sessions, "expected", lambda *a: date(2026, 12, 28))
    assert flows.deals()["target"] == "2026-12-28" and flows.deals()["date"] == "2026-12-24"
    assert not flows.parse_deals(HEADER + deal(24, "X", "UNKNOWN"), "bulk")


def test_automation_retries_incomplete_inputs_independently(exchange, monkeypatch):
    called = []
    monkeypatch.setattr(automation, "allowed", lambda job: False)
    for name in ("deals", "delivery", "surveillance", "insiders_in"):
        monkeypatch.setattr(flows, name, lambda name=name, **kw: called.append(name) or {"date": "2026-12-24"})
    monkeypatch.setattr(flows, "deals", lambda: {"date": "2026-12-24", "pending": ["block"]})
    automation._smart_refresh()
    assert called == ["delivery", "surveillance", "insiders_in"]
    assert not store.stamp("SMART::completed")
    assert automation._due("smart_in", datetime.now(flows.IST), time.time(), {})[0]
    monkeypatch.setattr(flows, "deals", lambda: {"date": "2026-12-24"})
    automation._smart_refresh()
    assert store.stamp("SMART::completed") and not automation._light["smart_in"]


def test_deals_api_selects_dated_rows_and_isolates_demo():
    client = TestClient(app)
    before = store.keys_like("DEALS::20%")
    data = client.get("/api/flows/deals").json()
    day = data["dates"][1]
    rows = client.get("/api/flows/deals", params={"day": day}).json()["rows"]
    assert rows and all(r["date"] == day for r in rows)
    assert client.get("/api/flows/deals?day=bad").status_code == 422
    assert store.keys_like("DEALS::20%") == before
