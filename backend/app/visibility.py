"""Separate research results from operator diagnostics at the API boundary.

Apply this to response copies, never the internal evidence, stored rows or AI
verification inputs. A shared password and a local connection are not roles.
"""
from __future__ import annotations

import re
from contextvars import ContextVar
from hashlib import sha256

from fastapi.responses import JSONResponse


request_path = ContextVar("research_path", default="")
PRIVATE = ("/guide.mp4", "/guide_poster.jpg", "/assets/OwnerDiagnostics-", "/api/automation", "/api/jobs/", "/api/scan/", "/api/stream/scan", "/api/logs",
           "/api/funds/sourcecheck", "/api/settings/sec", "/api/movers/refresh", "/api/fno-scanner/scan")
# These payloads contain user-entered values, links for sign-in or application configuration.
PERSONAL = ("/api/auth", "/api/me/", "/api/broker", "/api/network", "/api/ai/settings", "/api/orderflow/",
            "/api/login", "/api/logout", "/api/security/", "/api/alerts", "/api/desktop-update")
ALIASES = {"nsdl": "confirmed", "nsdl_archive": "confirmed_archive", "mcap_nasdaq": "listed_cap",
           "nse_yield": "quoted_yield"}
HIDDEN = frozenset({"feeds", "source_url", "official_source", "about_source", "price_source", "peer_source",
                    "yahoo", "mcap_src", "kuvera_nav_date", "kuvera_ter_date", "kuvera_ter", "kuvera_mgr",
                    "image_by", "image", "abridged", "scans"})
# These describe how a support or resistance level was calculated, not a publisher.
ZONE_METHODS = frozenset({"zigzag", "gap", "volume", "fib", "ma", "52w", "random"})
PROVIDER = re.compile(r"(?i)https?://|screener\.in|yahoo|nseindia|niftyindices|kuvera|mfapi|ibjarates|"
                      r"\b(?:SEC|EDGAR|AMFI|CFTC|IBJA|NSDL|CDSL|NSE|BSE|Nasdaq|SEBI)\b")
UNAVAILABLE = "Some information is unavailable. Please try again later."


def document_id(url):
    return sha256(url.encode("utf-8")).hexdigest()[:24]


def _method(key, value):
    if key == "source":
        return isinstance(value, str) and value in ZONE_METHODS
    return isinstance(value, (list, dict)) and all(isinstance(k, str) and k in ZONE_METHODS for k in value)


def public_data(value, path="", field=""):
    """Preserve numbers, dates, symbols, analytical methods and completeness warnings."""
    if isinstance(value, list):
        return [public_data(v, path, field) for v in value]
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k in HIDDEN or (k == "running" and path.startswith("/api/news")):
                continue
            if k in ("source", "sources") and not (path.startswith("/api/pricemap/") and _method(k, v)):
                continue
            if k == "url":
                if v and path.startswith("/api/stock/"):
                    out["document_id"] = document_id(v)
                continue
            if k == "cap_source":
                out["has_caps"] = bool(v)
                continue
            if k == "scan" and isinstance(v, dict) and "running" in v:
                continue
            if k in ("status", "lookup", "us_shares", "sector_fill", "backfill", "sectors_backfill") and isinstance(v, dict) and "running" in v:
                continue
            child = "errors" if field in ("errors", "extras_errors") or k.endswith("_errors") else k
            out[ALIASES.get(k, k)] = public_data(v, path, child) if isinstance(v, (dict, list, str)) else v
        return out
    if not isinstance(value, str):
        return value
    if field in ("error", "errors", "detail", "exception", "warnings", "why", "about_why", "reason") and PROVIDER.search(value):
        return UNAVAILABLE
    if value.startswith(("https://", "http://")) and field != "website":
        return None
    if field in ("about", "note", "text", "message", "reason", "summary", "description", "detail", "warnings", "error", "errors", "why", "about_why", "label", "record_note"):
        return neutral_text(value)
    return value


def neutral_text(text):
    if not isinstance(text, str):
        return text
    text = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"(?i)\b(?:Yahoo(?: Finance)?|screener\.in|mfapi\.in|Kuvera|IBJA|AMFI|niftyindices\.com)\b", "market data", text)
    text = text.replace("Financials are from its SEC filings", "Financial statements include filings")
    text = text.replace("Nasdaq market cap ÷", "market cap ÷")
    return re.sub(r"\bSEC(?: EDGAR)? filings\b", "company filings", text)


def error_message(error):
    return UNAVAILABLE if PROVIDER.search(str(error)) else str(error)


class ResearchJSON(JSONResponse):
    def render(self, content):
        path = request_path.get()
        if path.startswith("/api/desktop-update") and isinstance(content, dict):
            # Commit subjects and job names are not part of the public version check.
            content = {k: v for k, v in content.items() if k not in ("busy", "commits")}
        elif path.startswith("/api/") and not path.startswith(PRIVATE + PERSONAL):
            content = public_data(content, path)
        return super().render(content)
