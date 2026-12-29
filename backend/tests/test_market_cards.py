"""History for the clickable headline cards uses the same prices as the strip."""
from fastapi.testclient import TestClient

from app import indices, premarket
from app.main import app


def test_intraday_keeps_timestamps_and_missing_candles():
    q = {"open": [100, 90, 110], "high": [110, 91, 125], "low": [99, 86, 105],
         "close": [108, None, 120, 121]}
    result = {"timestamp": [300, 600, 900, 1200], "indicators": {"quote": [q]}}
    data = indices.parse({"chart": {"result": [result]}}, "^NSEI", "NIFTY 50", "index", "IN")
    assert data["intraday"] == [{"t": 300, "o": 100, "h": 110, "l": 99, "c": 108},
                                {"t": 900, "o": 110, "h": 125, "l": 105, "c": 120},
                                {"t": 1200, "c": 121}]
    assert data["spark"] == [108, 120, 121]


def test_chart_symbols_and_dates(monkeypatch):
    seen = []
    def history(sym):
        seen.append(sym)
        return [{"t": "2016-01-01", "c": 1}, {"t": "2026-01-01", "c": 200}]
    monkeypatch.setattr(premarket, "daily", history)
    client = TestClient(app)
    assert client.get("/api/market-chart?instrument=unknown").status_code == 404 and not seen
    for group in indices.INDICES.values():
        for sym, _, _ in group:
            value = client.get("/api/market-chart", params={"instrument": sym}).json()
            assert value["instrument"] == seen[-1] == sym
            assert value["bars"] == [{"t": "2026-01-01", "c": 200}]
            assert "inr" not in value


def test_world_chart_uses_historical_exchange_rates_and_card_units(monkeypatch):
    def history(sym):
        if sym == "INR=X":
            return [{"t": "2026-01-01", "c": 85}, {"t": "2026-01-03", "c": 92}]
        return [{"t": "2026-01-02", "c": 80}, {"t": "2026-01-10", "c": 82}]
    monkeypatch.setattr(premarket, "daily", history)
    for instrument, amount in [("brent", 6800), ("wti", 6800), ("gold", 68000 / 31.1034768),
                               ("silver", 6800000 / 31.1034768)]:
        chart = indices.chart(instrument)
        assert chart["inr"] == [{"t": "2026-01-02", "c": round(amount, 2)}]
        assert chart["bars"][-1]["c"] == 82


def test_chart_outage(monkeypatch):
    monkeypatch.setattr(premarket, "daily", lambda _: [])
    assert TestClient(app).get("/api/market-chart?instrument=gold").status_code == 503
