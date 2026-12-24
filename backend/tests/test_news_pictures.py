"""Offline tests of the pictures shown alongside market news."""
import io
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ["EQL_DEMO"] = "1"
os.environ["EQL_DATA_DIR"] = tempfile.mkdtemp()
os.environ.pop("EQL_PASSWORD", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from PIL import Image

from app import main, news, news_pictures

client = TestClient(main.app)
IMAGE = "https://img.etimg.com/thumb/markets.jpg"
ROUTE = "/api/news/picture/"


def _reply(body, status=200, headers=None):
    response = MagicMock()
    response.__enter__.return_value = response
    response.status_code = status
    response.headers = headers or {}
    response.iter_content.return_value = [body]
    return response


def test_public_photo_shares_one_preview_without_disclosing_sources():
    item = {"title": "Markets", "image": IMAGE, "image_by": "Vendor", "source": "Vendor",
            "url": "https://example.org/story", "sources": [{"name": "Vendor"}]}
    png = (Path(__file__).resolve().parents[1] / "static" / "icon-512.png").read_bytes()
    news_pictures._thumbnail.cache_clear()
    with patch.object(news, "get", return_value={"top": [item], "items": [item]}), \
            patch.object(news_pictures.requests, "get", return_value=_reply(png)) as fetch:
        page = client.get("/api/news").json()
        fetch.assert_not_called()
        token = page["top"][0]["picture_id"]
        assert page["items"] == page["top"] == [{"title": "Markets", "picture_id": token}]
        assert "picture_id" not in item and item["image"] == IMAGE
        picture = client.get(ROUTE + token)
        assert picture.status_code == 200 and picture.headers["content-type"] == "image/jpeg"
        assert "private" in picture.headers["cache-control"]
        with Image.open(io.BytesIO(picture.content)) as image:
            assert image.format == "JPEG" and image.size == (512, 512)
        assert client.get(ROUTE + token).content == picture.content
        assert fetch.call_count == 1 and fetch.call_args.args == (IMAGE,)
        assert fetch.call_args.kwargs["allow_redirects"] is False


def test_missing_and_untrusted_images_use_local_posters():
    items = [{"title": "News", "image": u} for u in (None, "", "http://img.etimg.com/image.jpg",
             "https://img.etimg.com.example.org/a", "https://[invalid", "https://example.org/other.png")]
    with patch.object(news, "get", return_value={"items": items}), patch.object(news_pictures.requests, "get") as fetch:
        assert client.get("/api/news").json() == {"items": [{"title": "News"}] * len(items)}
        assert client.get(ROUTE + "unknown").status_code == 404
        fetch.assert_not_called()


def test_reject_bad_or_oversized_pictures_and_retry_after_errors():
    key = news_pictures.with_previews({"top": [{"image": IMAGE}]})["top"][0]["picture_id"]
    news_pictures._thumbnail.cache_clear()
    for response in (_reply(b"", 302), _reply(b"<html>Error</html>"), _reply(b"<svg/>"),
                     _reply(b"", headers={"Content-Length": "10000000"}),
                     _reply(b"x" * (news_pictures._MAX_BYTES + 1))):
        with patch.object(news_pictures.requests, "get", return_value=response) as fetch:
            r = client.get(ROUTE + key)
            assert r.status_code == 404 and r.headers["cache-control"] == "no-store"
            fetch.assert_called_once()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
