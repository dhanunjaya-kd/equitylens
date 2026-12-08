"""My Funds: the investor's own CAMS / KFintech Consolidated Account Statement (CAS), read and X-rayed.

  what you own      the CAS PDF itself (units, cost, every transaction), read on this computer with casparser
  value today       units x the latest AMFI NAV for the scheme (AMFI NAVAll); the CAS's own valuation is kept beside it
  your return       XIRR on the CAS's own dated transactions plus today's value
  look-through      each fund's latest monthly portfolio (Fund Lens), weighted by what you hold in it

Kept: scheme names, ISINs, folio's last 4 digits, units, cost and transactions. Not kept: the PDF, the password,
PAN, name, e-mail, phone, address.
"""
from __future__ import annotations

import io
from datetime import date, datetime
from typing import Optional

from .. import calendars, store
from . import data as D
from . import metrics as M
from . import portfolios as P

IST = calendars.IST
KEY = "FUNDS::mycas"

BUY = ("PURCHASE", "PURCHASE_SIP", "SWITCH_IN", "SWITCH_IN_MERGER")
SELL = ("REDEMPTION", "SWITCH_OUT", "SWITCH_OUT_MERGER")
CHARGE = ("STAMP_DUTY_TAX", "STT_TAX", "TDS_TAX")


class CasError(Exception):
    pass


def _iso(v) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, (date, datetime)):
        return v.strftime("%Y-%m-%d")
    return str(v)[:10]


def _f(v) -> Optional[float]:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def slim(cas: dict) -> dict:
    """Keep only what the X-ray needs; personal details are dropped here."""
    period = cas.get("statement_period") or {}
    schemes = []
    for fo in cas.get("folios") or []:
        folio = str(fo.get("folio") or "")
        for sc in fo.get("schemes") or []:
            val = sc.get("valuation") or {}
            tx = [{"d": _iso(t.get("date")), "a": _f(t.get("amount")), "u": _f(t.get("units")), "nav": _f(t.get("nav")),
                   "t": str(t.get("type") or "").split(".")[-1].upper(), "desc": (t.get("description") or "")[:60]}
                  for t in sc.get("transactions") or []]
            schemes.append({"name": sc.get("scheme"), "isin": sc.get("isin"), "amfi": str(sc.get("amfi") or "") or None,
                            "amc": fo.get("amc"), "folio": f"…{folio.replace(' ', '')[-4:]}" if folio else None,
                            "type": sc.get("type"), "open": _f(sc.get("open")), "units": _f(sc.get("close")),
                            "cas_value": {"date": _iso(val.get("date")), "nav": _f(val.get("nav")), "cost": _f(val.get("cost")),
                                          "value": _f(val.get("value"))},
                            "tx": [t for t in tx if t["d"]]})
    to = _iso(period.get("to"))
    for acc in cas.get("accounts") or []:                     # NSDL / CDSL depository statement: holdings, no transactions
        for mf in acc.get("mutual_funds") or []:
            folio = str(mf.get("folio") or "")
            schemes.append({"name": mf.get("name"), "isin": mf.get("isin"), "amfi": str(mf.get("amfi") or "") or None,
                            "amc": None, "folio": f"…{folio.replace(' ', '')[-4:]}" if folio else None, "type": mf.get("type"),
                            "open": None, "units": _f(mf.get("balance")),
                            "cas_value": {"date": to, "nav": _f(mf.get("nav")), "cost": _f(mf.get("total_cost")), "value": _f(mf.get("value"))},
                            "tx": []})
    depository = bool(cas.get("accounts"))
    return {"from": _iso(period.get("from")), "to": to, "depository": depository, "cas_type": str(cas.get("cas_type") or ""),
            "file_type": str(cas.get("file_type") or ""), "schemes": schemes,
            "warnings": [str(w)[:160] for w in (cas.get("parse_warnings") or [])][:10]}


def read_pdf(content: bytes, password: str) -> dict:
    try:
        import casparser
    except ImportError as e:
        raise CasError("The CAS reader (casparser) is not installed in this copy of EquityLens.") from e
    try:
        cas = casparser.read_cas_pdf(io.BytesIO(content), password, output="dict")
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        if "password" in msg.lower() or "decrypt" in msg.lower():
            raise CasError("Wrong password. For a CAMS/KFintech CAS it is the password you chose when you asked for the statement.") from e
        raise CasError(f"This PDF could not be read as a CAMS/KFintech CAS ({type(e).__name__}: {msg[:140]}).") from e
    out = slim(cas)
    if not out["schemes"]:
        raise CasError("The statement was read but holds no mutual funds.")
    out["loaded"] = datetime.now(IST).strftime("%Y-%m-%d %H:%M")
    store.put_company(KEY, out)
    return out


def flows_of(tx: list[dict]) -> list[tuple[str, float]]:
    """Investor cash: money paid in is negative, money received is positive. Reinvested dividends are not cash."""
    out = []
    for t in tx:
        a = t.get("a")
        if a is None or not t["d"]:
            continue
        k = t["t"]
        if k in BUY or k in CHARGE:
            out.append((t["d"], -abs(a)))
        elif k in SELL or k == "DIVIDEND_PAYOUT":
            out.append((t["d"], abs(a)))
        elif k == "REVERSAL":
            out.append((t["d"], -a))                        # a reversed purchase comes back as a negative amount
    return sorted(out)


def _scheme_row(sc: dict, rows_by_isin: dict, rows_by_code: dict) -> Optional[dict]:
    return rows_by_isin.get(sc.get("isin")) or (rows_by_code.get(sc["amfi"]) if sc.get("amfi") else None)


def xray(want_lookthrough: bool = True) -> dict:
    hit = store.get_company(KEY)
    if not hit or not hit[1].get("schemes"):
        return {"status": "empty"}
    cas = hit[1]
    master = D.master()["rows"]
    by_isin = {r["isin"]: r for r in master if r.get("isin")}
    by_code = {r["code"]: r for r in master}
    today = datetime.now(IST).date().isoformat()
    funds, all_flows, missing, sold = [], [], [], []
    for sc in cas["schemes"]:
        units = sc.get("units") or 0
        fl = flows_of(sc["tx"])
        row = _scheme_row(sc, by_isin, by_code)
        if units <= 0.001:
            all_flows += fl                                   # fully sold: its cash still counts in the overall return
            sold.append({"name": row["name"] if row else sc["name"], "cas_name": sc["name"], "code": row["code"] if row else None,
                         "category": row.get("category") if row else sc.get("type"), "nav": row["nav"] if row else 0})
            continue
        if row:
            value, nav, nav_date = units * row["nav"], row["nav"], row["date"]
        elif sc["cas_value"].get("value"):
            value, nav, nav_date = sc["cas_value"]["value"], sc["cas_value"]["nav"], sc["cas_value"]["date"]
            missing.append(sc["name"])
        else:
            missing.append(sc["name"])
            continue
        invested = sum(-a for _, a in fl if a < 0)
        got_back = sum(a for _, a in fl if a > 0)
        x = M.xirr(fl + [(nav_date or today, value)]) if fl else None
        cost = sc["cas_value"].get("cost")
        funds.append({"name": row["name"] if row else sc["name"], "cas_name": sc["name"], "code": row["code"] if row else None,
                      "category": row.get("category") if row else sc.get("type"), "amc": row.get("amc") if row else sc.get("amc"),
                      "direct": bool(row and "direct" in (row["name"] + " " + (row.get("plan") or "")).lower()),
                      "folio": sc.get("folio"), "units": round(units, 3), "nav": nav, "nav_date": nav_date, "value": round(value, 2),
                      "cost": cost, "invested": round(invested, 2), "got_back": round(got_back, 2),
                      "gain": round(value - cost, 2) if cost is not None else None,
                      "xirr": round(x * 100, 2) if x is not None else None, "first": fl[0][0] if fl else None,
                      "sip_months": len({t["d"][:7] for t in sc["tx"] if t["t"] == "PURCHASE_SIP"})})
        all_flows += fl + [(nav_date or today, value)]
    total = sum(f["value"] for f in funds)
    for f in funds:
        f["weight"] = round(f["value"] / total * 100, 2) if total else 0
    funds.sort(key=lambda f: -f["value"])
    tx = M.xirr(sorted(all_flows))
    cost = sum(f["cost"] for f in funds if f["cost"] is not None)
    out = {"status": "ready", "period": {"from": cas["from"], "to": cas["to"]}, "depository": cas.get("depository", False), "loaded": cas.get("loaded"), "warnings": cas.get("warnings"),
           "total": round(total, 2), "cost": round(cost, 2), "gain": round(total - cost, 2),
           "xirr": round(tx * 100, 2) if tx is not None else None, "funds": funds, "missing": missing,
           "regular": [f["name"] for f in funds if f["code"] and not f["direct"]]}
    ter = []
    for f in funds:
        if not f["code"]:
            continue
        try:
            t = D.ter_for(by_code[f["code"]])
        except Exception:  # noqa: BLE001
            t = None
        v = (t or {}).get("direct" if f["direct"] else "regular")
        f["ter"] = v
        if v is not None:
            ter.append((f["value"], v))
    if ter:
        w = sum(a for a, _ in ter)
        out["ter"] = {"weighted": round(sum(a * v for a, v in ter) / w, 3), "covered_pct": round(w / total * 100, 1) if total else 0,
                      "yearly_rupees": round(sum(a * v / 100 for a, v in ter), 0)}
    try:
        from . import mytax
        out["tax"] = mytax.tax_view(funds + sold, cas["schemes"], datetime.now(IST).date())
    except Exception as e:  # noqa: BLE001
        out["tax"] = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    if want_lookthrough:
        out["look"] = lookthrough(funds, by_code)
    return out


def lookthrough(funds: list[dict], by_code: dict) -> dict:
    """Stocks you own through all your funds: fund weight in your money x stock weight in the fund."""
    stocks: dict[str, dict] = {}
    sectors: dict[str, float] = {}
    loading, done, skipped = [], [], []
    caps = None
    try:
        caps = P.cap_list()
    except Exception:  # noqa: BLE001
        caps = None
    ranks = (caps or {}).get("ranks") or {}
    mix = {"large": 0.0, "mid": 0.0, "small": 0.0, "foreign": 0.0, "unranked": 0.0}
    covered = 0.0
    for f in funds:
        if not f["code"]:
            skipped.append({"name": f["name"], "why": "not matched to AMFI's list"})
            continue
        h = P.holdings_for(by_code[f["code"]], [])
        if h.get("status") == "loading":
            loading.append(f["name"])
            continue
        if h.get("status") != "ready":
            skipped.append({"name": f["name"], "why": h.get("reason") or "holdings not available"})
            continue
        done.append({"name": f["name"], "month": h.get("month")})
        w = f["weight"] / 100
        covered += f["weight"]
        for r in h.get("all") or []:
            amt = w * r["p"]
            s = stocks.setdefault(r["i"], {"isin": r["i"], "name": r["n"], "pct": 0.0, "via": []})
            s["pct"] += amt
            s["via"].append({"fund": f["name"], "pct": r["p"]})
            sec = (r.get("ind") or "Not given").strip() or "Not given"
            sectors[sec] = sectors.get(sec, 0) + amt
            if not r["i"].startswith("IN"):
                mix["foreign"] += amt
            elif ranks:
                c = P.cap_class(ranks.get(r["i"]))
                mix[{"Large": "large", "Mid": "mid", "Small": "small"}.get(c, "unranked")] += amt
    top = sorted(stocks.values(), key=lambda s: -s["pct"])[:25]
    for s in top:
        s["pct"] = round(s["pct"], 2)
        s["via"] = sorted(s["via"], key=lambda v: -v["pct"])
    sec = sorted(({"name": k, "pct": round(v, 2)} for k, v in sectors.items()), key=lambda x: -x["pct"])
    if len(sec) > 10:
        rest = sum(x["pct"] for x in sec[10:])
        sec = sec[:10] + [{"name": f"Other ({len(sec) - 10} sectors)", "pct": round(rest, 2)}]
    pair = []
    ready = [f for f in funds if f["code"] and f["name"] in {d["name"] for d in done}]
    views = {f["code"]: P.holdings_for(by_code[f["code"]], []) for f in ready}
    for i, a in enumerate(ready):
        for b in ready[i + 1:]:
            ov = P.overlap(views[a["code"]], views[b["code"]])
            if ov:
                pair.append({"a": a["name"], "b": b["name"], "pct": ov["overlap_pct"], "common": ov["common"]})
    pair.sort(key=lambda p: -p["pct"])
    return {"loading": loading, "done": done, "skipped": skipped, "covered_pct": round(covered, 1),
            "stocks": top, "n_stocks": len(stocks), "sectors": sec, "mix": {k: round(v, 2) for k, v in mix.items()},
            "has_caps": bool(ranks), "cap_period": (caps or {}).get("period"), "overlap": pair[:10]}


def forget() -> None:
    """Drop the saved statement (an empty record; the page then asks for a CAS again)."""
    store.put_company(KEY, {})
