"""Flow Studio tests use cached or synthetic records only."""
from datetime import date
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import flow_history as history, flows, store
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
    points = {"2026-01-06": {"X": (123, 0)}, "2026-01-02": {"X": (456, 1)}}
    monkeypatch.setattr(history, "_read_day", lambda d, online: points.get(d))
    end = date.fromisoformat(dates[-1])
    hist._fill(end, True)
    assert [d for d, _ in hist.days] == ["2026-01-06"]
    assert "2026-01-07" in hist.message and not hist.loading
    points["2026-01-07"] = {"X": (789, 2)}
    hist._fill(end, True)
    assert [d for d, _ in hist.days] == dates[-2:]
    assert "2026-01-05" in hist.message
    points["2026-01-05"] = {"X": (99, 0)}
    hist._fill(end, True)
    assert [d for d, _ in hist.days] == dates and hist.message == ""


def test_cache_only_and_late_delivery_file():
    day = date(2026, 1, 5)
    store.put_company("BHAV::" + day.isoformat(), {"rows": {}})
    with patch.object(flows, "_demo_bhav", return_value={"X": dict(close=10, prev=10, dq=5)}) as fetch:
        assert flows._bhav_day(day) is None
        assert not history._read_day(day.isoformat(), False)
        fetch.assert_not_called()
        assert history._read_day(day.isoformat(), True) == {"X": (50, 0)}
        assert history._read_day(day.isoformat(), True) == {"X": (50, 0)}
        fetch.assert_called_once_with(day)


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
