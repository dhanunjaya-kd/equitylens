"""Flow Studio tests use cached or synthetic records only."""
import json
from datetime import date
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import delivery_basis, fiidii, flow_history as history, flows, moneyflow, store
from app.main import app


def test_signed_delivery_inputs_and_zero():
    point = history._observation
    assert point(dict(close=100, prev=100, dq=7)) == (700, 0)
    assert point(dict(close=105, prev=100, dq=0)) == (0, 50000)
    assert point(dict(close=90, prev=100, dq=7)) == (630, -100000)
    assert point(dict(close=110, prev=100, dq=None)) is None
    assert point(dict(close=110, prev=0, dq=7)) is None
    assert point(dict(close=110, prev=100, dq=-5)) is None
    assert point(dict(close=float("nan"), prev=100, dq=7)) is None


def test_aligned_history_keeps_missing_points_and_separate_cash():
    days = [("2026-01-02", {"TATAPOWER": (0, 0)}), ("2026-01-05", {"OTHER": (100, 5000)})]
    listing = [{"symbol": "TATAPOWER"}, {"symbol": "MISSING"}]
    cash = {"2026-01-05": {"fii": {"net": 0}, "dii": {"net": -1.2}}}
    result = history.build(days, listing, {"TATAPOWER": {"industry": "Power"}}, {}, cash)
    assert result["listed"] == 2
    row, = result["stocks"]
    assert row["value"] == row["ppm"] == [0, None]
    assert row["industry"] == "Power" and row["sector"] is None
    assert set(row["themes"]) == {"Electric vehicles", "Clean energy"}
    assert result["cash"] == {"fii": [None, 0], "dii": [None, -1.2]}


def test_calendar_uses_confirmed_sessions_only(monkeypatch):
    monkeypatch.setattr(history.config, "DEMO", False)
    bars = [{"t": d} for d in ("2026-01-06", "2026-01-02", "2026-01-02", "2026-01-07")]
    monkeypatch.setattr(history.technicals, "_yahoo", lambda *args: bars)
    assert history._calendar(date(2026, 1, 6)) == ["2026-01-02", "2026-01-06"]


def test_missing_latest_can_wait_but_middle_gap_stops_history(monkeypatch):
    hist = history.History()
    dates = ["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"]
    monkeypatch.setattr(history, "_calendar", lambda end: dates)
    rows = {"X": {"prev": 100, "close": 101, "dq": 100}}
    points = {"2026-01-06": rows, "2026-01-02": rows}
    monkeypatch.setattr(history, "_read_day", lambda d, online: points.get(d))
    end = date.fromisoformat(dates[-1])
    hist._fill(end, True)
    assert [d for d, _ in hist.days] == ["2026-01-06"]
    assert "2026-01-07" in hist.message and not hist.loading
    points["2026-01-07"] = rows
    hist._fill(end, True)
    assert [d for d, _ in hist.days] == dates[-2:]
    assert "2026-01-05" in hist.message
    points["2026-01-05"] = rows
    hist._fill(end, True)
    assert [d for d, _ in hist.days] == dates and hist.message == ""


def test_cache_only_and_late_delivery_file(monkeypatch):
    monkeypatch.setattr(history.config, "DEMO", False)
    day = date(2026, 1, 5)
    store.put_company("BHAV::" + day.isoformat(), {"rows": {"DEMO01": {"dq": 123}}})
    text = ("SYMBOL,SERIES,DATE1,PREV_CLOSE,CLOSE_PRICE,TTL_TRD_QNTY,DELIV_QTY,DELIV_PER\n"
            "X,EQ,05-Jan-2026,10,10,10,5,50")
    with patch.object(flows, "_nse_text", side_effect=[None, text]) as fetch:
        assert not history._read_day(day.isoformat(), False)
        fetch.assert_not_called()
        assert flows._bhav_day(day) is None
        assert history._read_day(day.isoformat(), True)["X"]["dq"] == 5
        assert history._read_day(day.isoformat(), False)["X"]["dq"] == 5
        assert fetch.call_count == 2


def test_single_worker_and_throttle():
    hist = history.History()
    with patch.object(hist, "_fill") as fill:
        hist.refresh(True)
        hist.refresh(True, requested=True)
        assert hist.loading and fill.call_count == 1
        hist.loading = False
        hist.refresh(True, requested=True)
        assert fill.call_count == 1


def test_history_api_replay_and_permissions():
    client = TestClient(app)
    path = "/api/moneyflow/history"
    result = client.get(path + "?universe=N50").json()
    assert result["demo"] and result["stocks"] and not result["loading"]
    assert len(result["dates"]) == 145
    assert result["dates"] == sorted(set(result["dates"]))
    assert all(len(s["value"]) == len(s["ppm"]) == 145 for s in result["stocks"])
    assert client.get(path + "?universe=US").status_code == 422
    with pytest.raises(ValueError):
        history.get("US")
    assert client.post(path + "/refresh").status_code in (401, 403)
    with patch("app.main._owner", return_value={"role": "owner"}):
        assert client.post(path + "/refresh?universe=N100").json()["universe"] == "N100"


def test_bosch_split_and_bonus_with_real_week():
    # NSE/FAOP/78078. Unadjusted closes and quantities, 18–24 December 2026.
    raw = [(18, 57950, 59100, 38551), (21, 59100, 56600, 37742), (22, 56600, 54735, 54263),
           (23, 54735, 3270, 985477), (24, 3270, 2900, 1313157)]
    days, prior = [], {}
    with patch.object(history.config, "DEMO", False):
        events, incomplete = delivery_basis.action_window(["2026-12-18", "2026-12-24"], False)
    assert incomplete
    for n, prev, close, quantity in raw:
        iso = f"2026-12-{n}"
        rows = {"BOSCHLTD": dict(prev=prev, close=close, dq=quantity)}
        days.append((iso, history._points(rows, events.get(iso, {}), prior)))
        prior = rows
    stock = history.build(days, [{"symbol": "BOSCHLTD"}], {}, {}, {})["stocks"][0]
    event = stock["events"]["2026-12-23"]
    assert event == {"basis": 2736.75, "close": 3270, "delivered": 985477, "factor": 20}
    assert stock["ppm"][3] == round((3270 / 2736.75 - 1) * 1e6)
    result = moneyflow._delivery_flows(days)[0]["BOSCHLTD"]
    assert result["flow5"] / 1e7 == pytest.approx(-341.3563915)
    assert result["prev5"] is None
    assert not moneyflow._delivery_flows(days[1:])[0]
    assert moneyflow._delivery_flows(days[:2] + [("2026-12-22", {})] + days[3:])[0] == {}


def test_event_parser_checks_date_deduplicates_and_never_double_adjusts():
    def record(subject):
        return {"symbol": "ABC", "subject": subject, "exDate": "20-Nov-2026"}
    split = record("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share")
    bonus = record("Bonus 3:1")
    day = date(2026, 11, 20)
    events = delivery_basis.parse_actions(json.dumps([bonus, split, bonus]), day, day)[day.isoformat()]["ABC"]
    assert events == {"bonus": 4, "split": 5}
    for prev in (1000, 50):
        assert history._observation(dict(close=55, prev=prev, dq=7), events, 1000)[:2] == (385, 100000)
    assert history._observation(dict(close=55, prev=777, dq=7), events, 1000) is None
    assert history._observation(dict(close=55, prev=1000, dq=7)) is None
    assert history._observation(dict(close=55, prev=50, dq=7), events, None) is None
    for other in ("Bonus 1:1", "Bonus as approved"):
        conflict = delivery_basis.parse_actions(json.dumps([bonus, record(other)]), day, day)
        assert conflict[day.isoformat()]["ABC"]["bonus"] is None


def test_dated_file_rejects_wrong_date_and_bad_rows():
    header = "SYMBOL,SERIES,DATE1,PREV_CLOSE,CLOSE_PRICE,TTL_TRD_QNTY,DELIV_QTY,DELIV_PER\n"
    row = "X,EQ,05-Jan-2026,10,10,10,5,50"
    with pytest.raises(flows.FlowError):
        flows.parse_bhav(header + row, date(2026, 1, 6))
    assert not flows.parse_bhav(header + row + "\n" + row.replace(",5,50", ",4,40"))
    for bad in ("11,110", "NaN,50", "-2,50", "7,90", "2.5,25"):
        assert not flows.parse_bhav(header + row.replace("5,50", bad))
    assert flows.parse_bhav(header + row.replace("5,50", "0,0"))["X"]["dq"] == 0


def test_cash_does_not_combine_dates_or_guess_missing_net():
    f = dict(category="FII", date="04-Nov-2026", buyValue=4, sellValue=4, netValue=0)
    assert fiidii.parse_cash(json.dumps([f]))["fii"]["net"] == 0
    for bad in (".", "-", "NaN", 9, None):
        assert fiidii.parse_cash(json.dumps([dict(f, netValue=bad)])) is None
    assert fiidii.parse_cash(json.dumps([f, dict(f, category="DII", date="05-Nov-2026")])) is None


def test_demo_data_never_enters_production_cash_or_delivery(monkeypatch):
    day = date(2026, 12, 24)
    with patch.object(store, "put_company") as write:
        assert flows._bhav_day(day)
        assert fiidii.fetch_cash()
        write.assert_not_called()
    monkeypatch.setattr(history.config, "DEMO", False)
    assert not flows._bhav_day(day, online=False)
    assert not fiidii.cash_history()


def test_fallback_index_is_identified(monkeypatch):
    from app import universe
    monkeypatch.setattr(history.config, "DEMO", False)
    monkeypatch.setattr(universe, "_mem", {})
    monkeypatch.setattr(universe, "_cached_csv", lambda *args: [])
    monkeypatch.setattr(universe, "load", lambda **kwargs: ([{"symbol": "X"}], "file"))
    for key in ("N50", "N100", "ALL"):
        assert universe.delivery_listing(key) == ([{"symbol": "X"}], "Fallback list")


def test_zero_delivered_shares_and_unknown_previous_percentages(monkeypatch):
    missing = dict(dp=None, dq=None, close=100, qty=10)
    zero = dict(missing, dp=0, dq=0)
    rows = [("2026-01-06", {"X": zero}), ("2026-01-05", {"X": missing})]
    monkeypatch.setattr(flows, "delivery_days", lambda n: rows)
    result = flows.delivery_for("X")
    assert result["today"]["dq"] == 0 and result["dq_x"] is None and result["avg_dp"] is None


def test_only_dated_verified_cash_records_enter_live_history(monkeypatch):
    monkeypatch.setattr(history.config, "DEMO", False)
    value = {"buy": 10, "sell": 12, "net": -2}
    archive = {"2020-01-02": {"fii": value}, "2020-01-03": {"fii": value, "saved": 1},
               "bad": {"saved": 1, "dii": value}, "2020-01-07": {"saved": 1, "dii": dict(value, net=3)}}
    monkeypatch.setattr(store, "get_company", lambda key: (1, archive))
    assert fiidii.cash_history() == {"2020-01-03": {"fii": value, "saved": 1}}
