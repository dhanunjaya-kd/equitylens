"""Serve small, same-origin previews for share pictures already found by the news reader."""
from __future__ import annotations

import io
import threading
from collections import OrderedDict
from functools import lru_cache
from urllib.parse import urlsplit

import requests
from PIL import Image, ImageOps

from .visibility import document_id


# Exact image hosts used by our feeds. Never accept a URL from the browser or follow redirects.
_HOSTS = frozenset({
    "economictimes.indiatimes.com", "img.etimg.com", "img1.etimg.com", "img2.etimg.com",
    "img3.etimg.com", "img4.etimg.com", "images.livemint.com", "www.livemint.com",
    "assets.thehindu.com", "www.thehindu.com", "www.thehindubusinessline.com",
    "bsmedia.business-standard.com", "images.moneycontrol.com", "images.cnbctv18.com",
    "image.cnbcfm.com", "images.wsj.net", "s.wsj.net", "assets.bwbx.io",
})
_MAX_BYTES = 4 * 1024 * 1024
_urls: OrderedDict[str, str] = OrderedDict()
_lock = threading.Lock()
_workers = threading.BoundedSemaphore(4)


def _preview(item):
    url = item.get("image")
    if not isinstance(url, str) or len(url) > 4096:
        return item
    try:
        parts = urlsplit(url)
    except ValueError:
        return item
    if parts.scheme != "https" or parts.netloc.lower() not in _HOSTS:
        return item
    key = document_id(url)
    with _lock:
        _urls[key] = url
        _urls.move_to_end(key)
        if len(_urls) > 2048:
            _urls.popitem(last=False)
    return dict(item, picture_id=key)


def with_previews(payload):
    """Keep the original evidence untouched. The usual API filter removes URLs and credits."""
    return {**payload, **{k: [_preview(item) for item in payload[k]] for k in ("top", "items") if k in payload}}


@lru_cache(maxsize=80)
def _thumbnail(url):
    # Cache only successful results. Limit both transfer size and decoded pixels.
    with _workers:
        with requests.get(url, stream=True, allow_redirects=False, timeout=(3, 5),
                          headers={"Accept": "image/jpeg,image/png,image/webp", "Accept-Encoding": "identity"}) as r:
            if r.status_code != 200 or r.headers.get("Content-Encoding", "identity") != "identity":
                raise ValueError("No picture")
            if int(r.headers.get("Content-Length", 0)) > _MAX_BYTES:
                raise ValueError("Large picture")
            data = io.BytesIO()
            for block in r.iter_content(65536):
                if data.tell() + len(block) > _MAX_BYTES:
                    raise ValueError("Large picture")
                data.write(block)
        # Re-encode raster pixels only. Do not serve remote markup, headers or metadata.
        with Image.open(data, formats=("JPEG", "PNG", "WEBP")) as im:
            if im.width * im.height > 12_000_000 or im.width < 160 or im.height < 90:
                raise ValueError("Unsuitable picture")
            thumb = ImageOps.exif_transpose(im)
            thumb.thumbnail((960, 540))
            thumb = thumb.convert("RGB")
            thumb.info.clear()
            out = io.BytesIO()
            thumb.save(out, "JPEG", quality=82)
            return out.getvalue()


def lookup(key):
    with _lock:
        url = _urls.get(key)
    if not url:
        return None
    try:
        return _thumbnail(url)
    except (requests.RequestException, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
