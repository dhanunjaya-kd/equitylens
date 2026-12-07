"""Fund alerts: funds you watch, and what is worth telling you about them (Funds & Bonds, Phase 3, first part).

  big deal     the fund's house bought or sold a stock in an NSE bulk/block deal (checked every 30 minutes;
               NSE posts the day's deals after the close). Marked "held by this fund" when the stock is in the
               fund's latest monthly holdings, because NSE names the fund house, not the scheme.
  new month    the fund house posted a new monthly portfolio: how many stocks were added, cut or sold out.

Each alert is kept in the app (last 200) and, when Telegram alerts are switched on in Settings, sent there too.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta
from typing import Optional

from .. import calendars, store

IST = calendars.IST
WATCH = "FUNDS::watch"
ALERTS = "FUNDS::alerts"
_state = {"started": False, "last": None, "error": None}
_lock = threading.Lock()


def watched() -> list[dict]:
    hit = store.get_company(WATCH)
    return (hit[1] if hit else {}).get("funds") or []


def set_watch(code: str, on: bool) -> list[dict]:
    from . import data
    with _lock:
        funds = [f for f in watched() if f["code"] != str(code)]
        if on:
            s = data.scheme(str(code))
            if not s:
                raise ValueError("No scheme with this code in AMFI's list.")
            funds.append({"code": s["code"], "name": s["name"], "amc": s.get("amc"), "added": datetime.now(IST).strftime("%Y-%m-%d %H:%M")})
        store.put_company(WATCH, {"funds": funds[:50]})
        return funds


def alerts_list() -> dict:
    hit = store.get_company(ALERTS)
    st = hit[1] if hit else {}
    return {"alerts": st.get("alerts") or [], "watched": watched(), "last_check": _state["last"], "error": _state["error"]}


def _add(items: list[dict]) -> None:
    hit = store.get_company(ALERTS)
    st = hit[1] if hit else {}
    st["alerts"] = (items + (st.get("alerts") or []))[:200]
    store.put_company(ALERTS, st)


def _seen(key: str) -> bool:
    hit = store.get_company("FUNDS::alerted")
    seen = set((hit[1] if hit else {}).get("keys") or [])
    if key in seen:
        return True
    seen.add(key)
    store.put_company("FUNDS::alerted", {"keys": sorted(seen)[-3000:]})
    return False


def _fmt_qty(q) -> str:
    try:
        q = float(q)
    except (TypeError, ValueError):
        return str(q)
    return f"{q / 1e7:.2f} crore" if q >= 1e7 else f"{q / 1e5:.2f} lakh" if q >= 1e5 else f"{q:,.0f}"


def check_once(send: bool = True) -> int:
    """Look for new alerts on every watched fund. Returns how many were added."""
    from .. import alerts as tg
    from .. import flows
    from . import data, portfolios as P
    funds = watched()
    if not funds:
        return 0
    try:
        flows.deals()                       # refreshes today's NSE deals (cached for an hour)
    except Exception:  # noqa: BLE001
        pass
    since = (datetime.now(IST).date() - timedelta(days=4)).isoformat()
    new: list[dict] = []
    for f in funds:
        s = data.scheme(f["code"])
        if not s:
            continue
        try:
            deals = [d for d in data.house_deals(s.get("amc"), days=7) if (d.get("date") or "") >= since]
        except Exception:  # noqa: BLE001
            deals = []
        view = P.holdings_for(s, deals)
        matched = view.get("deals") if view.get("status") == "ready" else [dict(d, in_fund=None) for d in deals]
        for d in matched or []:
            key = f"deal:{f['code']}:{d.get('date')}:{d.get('symbol')}:{d.get('side')}:{d.get('qty')}"
            if _seen(key):
                continue
            held = d.get("in_fund")
            note = (f"held by this fund ({d['fund_pct']:.2f}% at month end)" if held
                    else "not in this fund's last month-end holdings — may be another scheme of the house, or a new buy" if held is False
                    else "this fund's holdings are not available to check")
            new.append({"time": datetime.now(IST).strftime("%Y-%m-%d %H:%M"), "kind": "deal", "code": f["code"], "fund": s["name"],
                        "date": d.get("date"), "symbol": d.get("symbol"), "side": d.get("side"), "qty": d.get("qty"), "value": d.get("value"),
                        "held": held, "text": f"{s.get('amc')} {('bought' if d.get('side') == 'BUY' else 'sold')} {_fmt_qty(d.get('qty'))} shares of "
                                              f"{d.get('symbol')} (₹{d.get('value')} Cr, {d.get('kind')} deal on {d.get('date')}) — {note}."})
        if view.get("status") == "ready" and view.get("month"):
            key = f"month:{f['code']}:{view['month']}"
            if not _seen(key) and view.get("changes"):
                c = view["changes"]["counts"]
                new.append({"time": datetime.now(IST).strftime("%Y-%m-%d %H:%M"), "kind": "month", "code": f["code"], "fund": s["name"],
                            "month": view["month"],
                            "text": f"New monthly portfolio ({view['month']}): {c['new']} new stocks, {c['added']} added to, "
                                    f"{c['trimmed']} cut, {c['exited']} sold completely."})
    if new:
        _add(new)
        if send:
            try:
                st = tg.settings()
                if st.get("on") and st.get("token") and st.get("chat_id"):
                    for a in new[:10]:
                        tg.send(f"📊 <b>{a['fund']}</b>\n{a['text']}", st)
            except Exception as e:  # noqa: BLE001
                _state["error"] = f"Telegram: {e}"
    return len(new)


def _loop() -> None:
    time.sleep(90)
    while True:
        try:
            check_once()
            _state["last"] = datetime.now(IST).strftime("%Y-%m-%d %H:%M")
            _state["error"] = None if not (_state["error"] or "").startswith("check") else None
        except Exception as e:  # noqa: BLE001
            _state["error"] = f"check: {type(e).__name__}: {e}"[:200]
        time.sleep(1800)


def start_background() -> None:
    if _state["started"]:
        return
    _state["started"] = True
    threading.Thread(target=_loop, name="fund-alerts", daemon=True).start()


def is_watched(code: str) -> bool:
    return any(f["code"] == str(code) for f in watched())


def first_check_later(code: Optional[str] = None) -> None:
    threading.Thread(target=lambda: (time.sleep(2), check_once(send=False)), daemon=True).start()
