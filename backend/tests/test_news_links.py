"""Check the filtered API and browser destinations without visiting publishers."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ["EQL_DEMO"] = "1"
os.environ["EQL_DATA_DIR"] = tempfile.mkdtemp()
os.environ.pop("EQL_PASSWORD", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app import main, news, news_links, visibility

client = TestClient(main.app)
OPEN = "/api/news/open/"
ARTICLE = "https://www.livemint.com/markets/story.html?a=1&b=2"
FILING = "https://nsearchives.nseindia.com/corporate/ABC_1.pdf"


def test_links_survive_filtering_in_every_feed_and_resolve_from_saved_data():
    item = dict(id="a", title="Headline", kind="news", source="Vendor", url=ARTICLE)
    filing = dict(id="b", title="Announcement", kind="filing", url=FILING)
    page = dict(top=[item], items=[item, filing], breaking=[item])
    with patch.object(news, "get", return_value=page), patch.object(news, "breaking_now", return_value=[item]):
        result = client.get("/api/news").json()
        banner = client.get("/api/news/breaking").json()["items"][0]
        assert result["top"][0] == result["items"][0] == result["breaking"][0] == banner
        assert "http" not in str(result) and "Vendor" not in str(result)
        assert "article_id" not in item and item["url"] == ARTICLE
    with patch.object(news, "_saved", return_value={"a": item, "b": filing}):
        for row, url in zip(result["items"], (ARTICLE, FILING)):
            r = client.get(OPEN + row["article_id"] + "?url=https://example.org", follow_redirects=False)
            assert r.status_code == 302 and r.headers["location"] == url
            assert "no-store" in r.headers["cache-control"] and r.headers["referrer-policy"] == "no-referrer"
    with patch.object(news, "_saved", return_value={}):
        assert client.get(OPEN + banner["article_id"]).status_code == 410


def test_missing_and_untrusted_urls_keep_the_summary_without_a_redirect():
    for url in ("", None, "javascript:alert(1)", "file:///example", "//example.org", "https://127.0.0.1/x",
                "https://www.livemint.com.example.org/x", "https://example.org@www.livemint.com/x",
                "https://www.livemint.com:9000/x", "https://www.livemint.com/abc\r\ndef", "https://[invalid"):
        item = dict(kind="news", url=url, summary="Saved summary")
        assert news_links.linked(item) == item
        if url:
            with patch.object(news, "_saved", return_value={"x": item}):
                r = client.get(OPEN + visibility.document_id(url), follow_redirects=False)
                assert r.status_code == 410 and "location" not in r.headers
    assert client.get(OPEN + "invalid", follow_redirects=False).status_code == 410


def test_other_publisher_is_explicit_and_only_for_clustered_news():
    sources = [{"url": ""}, {"url": ARTICLE}]
    item = news_links.linked(dict(kind="news", sources=sources))
    assert item["related"] and item["article_id"] == visibility.document_id(ARTICLE)
    assert "article_id" not in news_links.linked(dict(kind="filing", sources=sources))
    assert "article_id" not in news_links.linked(dict(kind="market", url=""))


def test_atom_link_and_legacy_http():
    feed = """<feed><entry><title>Statement</title>
        <link rel="alternate" href="http://www.federalreserve.gov/newsevents/x.htm"/>
        <link rel="self" href="https://www.federalreserve.gov/feeds/press.xml"/>
        <updated>2026-11-20T16:31:04-05:00</updated></entry></feed>"""
    item, = news.parse_feed(feed)
    assert news_links.linked(item)["article_id"] == visibility.document_id(
        "https://www.federalreserve.gov/newsevents/x.htm")
