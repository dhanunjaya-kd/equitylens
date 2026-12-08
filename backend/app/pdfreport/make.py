"""Collect the data each report needs (the same calls the pages make) and build the PDF."""
from __future__ import annotations

import re
import time
from datetime import timedelta


def _wait(fn, seconds=75):
    """Holdings and managers are read in the background the first time; wait for them, but never forever."""
    end = time.time() + seconds
    res = fn()
    while (res or {}).get("status") == "loading" and time.time() < end:
        time.sleep(2)
        res = fn()
    return res


def stock_pdf(symbol: str) -> tuple[bytes, str]:
    from .. import service, technicals
    from . import stock
    rep = service.build_report(symbol)
    if not rep.get("company"):
        raise ValueError("PDF reports are available for Indian stocks with financial statements.")
    try:
        tech = technicals.build(rep.get("symbol") or symbol, "1d", False)
    except Exception:  # noqa: BLE001
        tech = {}
    pdf = stock.build(rep, tech)
    day = ((tech.get("stats") or {}).get("date") or "")[:10]
    return pdf, f"EquityLens_{rep.get('symbol') or symbol}_{day}.pdf"


def fund_pdf(code: str) -> tuple[bytes, str]:
    from ..funds import data, leaders, managers, portfolios
    from . import fund
    page = data.fund_page(code)
    s = page["scheme"]
    try:
        deals = data.house_deals(s.get("amc"))
    except Exception:  # noqa: BLE001
        deals = []
    hold = _wait(lambda: portfolios.holdings_for(s, deals))
    mgr = _wait(lambda: managers.managers_for(s), 45)
    nav = data.nav_history(code)
    sips = []
    if nav:
        today = data._today()
        for yrs in (3, 5, 10):
            start = (today - timedelta(days=int(yrs * 365.25))).isoformat()
            if nav[0][0] <= start:
                try:
                    r = data.sip_for(code, 5000, 8, start, 0)
                    sips.append({"label": f"Last {yrs} years", **r})
                except Exception:  # noqa: BLE001
                    pass
    rank = None
    if not page.get("index_fund") and s.get("category"):
        try:
            L = leaders.leaders(s["category"])
            if L.get("status") == "ready":
                ranked = [f for f in L["funds"] if f.get("rank") and not f["rank"].get("short")]
                ranked.sort(key=lambda f: (-f["rank"]["median_rank"], -f["rank"]["top_q"]))
                pos = next((i + 1 for i, f in enumerate(ranked) if f["code"] == code), None)
                if pos:
                    rank = {"pos": pos, "of": len(ranked)}
        except Exception:  # noqa: BLE001
            rank = None
    pdf = fund.build(page, hold, mgr, sips, nav, rank)
    name = re.sub(r"[^A-Za-z0-9]+", "_", s["name"]).strip("_")[:50]
    return pdf, f"EquityLens_{name}_{str(s.get('date', ''))[:10]}.pdf"


def compare_pdf(codes: list[str]) -> tuple[bytes, str]:
    from ..funds import compare as C
    from . import compare
    c = C.compare(codes)
    return compare.build(c), f"EquityLens_Compare_{'_'.join(codes)}.pdf"
