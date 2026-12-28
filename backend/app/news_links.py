"""Open saved news in the reader's browser. Never take a destination from a request."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from . import news
from .visibility import document_id

# Article sites can differ from the RSS servers. Keep this list alongside news.FEEDS.
_SITES = {
    "livemint.com", "thehindu.com", "thehindubusinessline.com", "business-standard.com",
    "moneycontrol.com", "cnbc.com", "marketwatch.com", "bloomberg.com", "rbi.org.in",
    "federalreserve.gov", "nseindia.com", "sec.gov",
}
_HOSTS = _SITES | {"www." + site for site in _SITES} | {
    "economictimes.indiatimes.com", "economictimes.com", "m.economictimes.com",
    "m.economictimes.indiatimes.com",
    "nsearchives.nseindia.com", "archives.nseindia.com", "website.rbi.org.in",
    "feeds.marketwatch.com",
}


def _destination(raw):
    if not isinstance(raw, str) or len(raw) > 4096:
        return None
    url = raw.strip()
    if not url or "\\" in url or re.search(r"[\x00-\x1f\x7f]", url):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    # Exact authority match excludes userinfo, custom ports and lookalike hosts.
    if parts.scheme not in ("https", "http") or parts.netloc.lower() not in _HOSTS:
        return None
    if parts.path in ("", "/") and not parts.query:
        return None
    return parts._replace(scheme="https").geturl()


def linked(item):
    """Give the UI an opaque handle. A second publisher may cover a linkless headline."""
    target = _destination(item.get("url"))
    if target:
        return dict(item, article_id=document_id(target))
    if item.get("kind") == "news":
        for source in item.get("sources") or ():
            target = _destination(source.get("url"))
            if target:
                return dict(item, article_id=document_id(target), related=True)
    return item


def with_links(page):
    return {**page, **{key: [linked(i) for i in page[key]]
                       for key in ("items", "top", "breaking") if key in page}}


def resolve(key):
    """Resolve against the saved feed even after a restart. Expired stories stay expired."""
    if not re.fullmatch("[0-9a-f]{24}", key):
        return None
    for item in news._saved().values():
        target = _destination(item.get("url"))
        if target and document_id(target) == key:
            return target
    return None
