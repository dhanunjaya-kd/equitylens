"""Offline guarantees for owner controls, research payloads and cached answers."""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ["EQL_DEMO"] = "1"
os.environ["EQL_DATA_DIR"] = tempfile.mkdtemp()
os.environ.pop("EQL_PASSWORD", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import access, ai, askai, main, news, scraper, service, visibility  # noqa: E402


def check_hidden(client):
    for path in ("automation", "automation/running", "jobs/auto", "scan/status", "stream/scan",
                 "logs", "funds/sourcecheck", "settings/sec"):
        response = client.get("/api/" + path)
        assert response.status_code == 403, path
        assert "no-store" in response.headers["cache-control"]
    for path in ("automation/run-all", "automation/mode?value=manual", "jobs/levels/start", "scan/start",
                 "scan/stop", "funds/sourcecheck/start", "fno-scanner/scan", "movers/refresh"):
        assert client.post("/api/" + path).status_code == 403, path
    for media in ("guide.mp4", "guide_poster.jpg"):
        assert client.get("/" + media).status_code == 403
    assert "scan" not in client.get("/api/rankings").json()
    assert set(client.get("/api/health").json()) == {"ok", "desktop_version", "ui"}


def test_privileges_and_public_data():
    owner, guest = TestClient(main.app), TestClient(main.app)
    check_hidden(guest)
    user = {"name": "Test user", "email": "owner@example.org", "password": "sample-owner-123"}
    with patch.object(access, "is_local", return_value=True):
        assert owner.post("/api/auth/setup", json=user).status_code == 200
    assert guest.get("/api/automation").status_code == 401
    assert owner.post("/api/auth/invites", json={"who": "member@example.org"}).status_code == 200
    assert guest.post("/api/auth/register", json=dict(user, email="member@example.org")).status_code == 200
    check_hidden(guest)
    result = owner.get("/api/automation")
    assert result.status_code == 200 and result.json()["mode"] == "auto"
    assert "no-store" in result.headers["cache-control"]
    assert owner.get("/api/funds/sourcecheck").status_code == 200
    original = {"items": [{"title": "Market news", "source": "Vendor", "image": "https://example.org/preview",
                           "url": "https://example.org/article", "time": 52}], "feeds": ["Vendor"],
                "errors": {"nsdl": "SEC failed https://example.org/"}}
    with patch.object(news, "get", return_value=original):
        r = guest.get("/api/news").json()
        assert r == {"items": [{"title": "Market news", "time": 52}], "errors": {"confirmed": visibility.UNAVAILABLE}}, r
        assert original["items"][0]["source"] == "Vendor"
    with patch.object(service, "build_report", side_effect=scraper.FetchError("Yahoo HTTP 400")):
        assert guest.get("/api/stock/ABC").json()["detail"] == visibility.UNAVAILABLE


def test_document_tokens_and_analytical_methods():
    url = "https://example.org/report"
    raw = {"company": {"documents": [{"items": [{"url": url}]}]}, "sources": [{"name": "feed"}]}
    result = visibility.public_data(raw, "/api/stock/ABC")
    token = result["company"]["documents"][0]["items"][0]["document_id"]
    assert "http" not in str(result) and "sources" not in result and raw["company"]["documents"][0]["items"][0]["url"] == url
    with patch.object(main, "_report_and_tech", return_value=(raw, {})), patch.object(ai, "read_document", return_value={"pages": 2}) as read:
        assert main.ai_doc("ABC", {"document_id": token}) == {"pages": 2}
        read.assert_called_once_with(raw, url, "")
    zone = {"sources": ["zigzag", "ma"], "source": "ma", "price": 104}
    assert visibility.public_data(zone, "/api/pricemap/ABC") == zone
    assert visibility.public_data({"cap_source": "vendor", "nse_yield": 7.5}) == {"has_caps": True, "quoted_yield": 7.5}


def test_old_annotations_keep_useful_information_without_publishers():
    raw = {"symbol": "NSE:EXAMPLE", "title": "Nasdaq Composite", "built": "2026-12-18 15:45",
           "stale": "NSE did not answer just now (https://example.org/api)",
           "rows": [{"nse_times": 5.3, "times_check": "left out: NSE says 5.3x but bids ÷ shares offered is 4.10x",
                     "perf_note": "Nasdaq gives no single IPO price", "filing_why": "NSE announcements not reachable: 503"}],
           "notes": ["Yahoo answered 429", "Prices may be delayed."],
           "label": {"note": "3.2% is in companies not on AMFI's last list."}}
    out = visibility.public_data(raw, "/api/ipo")
    assert raw["built"] in out["stale"] and "saved" in out["stale"]
    assert out["symbol"] == raw["symbol"] and out["title"] == raw["title"]
    row = out["rows"][0]
    assert row["reported_times"] == 5.3 and "4.10x" in row["times_check"] and "5.3x" in row["times_check"]
    assert "IPO price" in row["perf_note"] and "3.2%" in out["label"]["note"]
    assert out["notes"][1] == "Prices may be delayed."
    assert visibility.public_data({2026: "2026-12-18"}) == {2026: "2026-12-18"}
    assert "Indian stocks only" in visibility.public_note("Tested on NSE stocks only; not tested on US stocks.")
    for k in ("rows", "stale", "label", "notes"):
        assert not visibility.PROVIDER.search(str(out[k])), out[k]


def test_stream_payloads_are_filtered():
    async def read(response):
        return [json.loads(line.removeprefix("data: ")) async for line in response.body_iterator]
    for stream in (main._sse, askai._sse):
        events = [{"type": "done", "result": {"sources": ["publisher"], "text": "Price 52", "price_source": "vendor"}}]
        assert asyncio.run(read(stream(events))) == [{"type": "done", "result": {"text": "Price 52"}}]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
