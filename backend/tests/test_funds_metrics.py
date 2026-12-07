"""Funds & Bonds metrics on hand-checkable series (offline):  python tests/test_funds_metrics.py"""
import math
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

os.environ["EQL_DEMO"] = "1"
os.environ.setdefault("EQL_DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.funds import metrics as M  # noqa: E402
from app.funds import data as D  # noqa: E402


def steady(rate: float, years: int = 12, start=date(2014, 1, 1), v0=100.0):
    """A NAV growing exactly `rate` a year, one point a day (weekends included: keeps the arithmetic exact)."""
    out = []
    for i in range(int(years * 365.25) + 1):
        d = start + timedelta(days=i)
        out.append((d.isoformat(), v0 * (1 + rate) ** (i / 365.25)))
    return out


def test_period_return_and_cagr():
    s = steady(0.12)
    r = M.period_return(s, 5)
    assert abs(r["value"] - 0.12) < 0.002, r
    assert M.period_return(s, 20) is None                                 # not enough history: no number
    assert abs(M.cagr(100, 200, 1) - 1.0) < 1e-9 and M.cagr(0, 1, 1) is None


def test_rolling_beats_slower_benchmark():
    f, b = steady(0.15), steady(0.10)
    r = M.rolling(f, b, 3)
    assert r["beat_pct"] == 100.0 and r["count"] > 100 and abs(r["median"] - 15.0) < 0.3
    assert M.rolling(f[:300], b, 3)["points"] == []                       # under 3 years of history


def test_drawdowns():
    s = [("2020-01-0%d" % i, v) for i, v in enumerate([100, 110, 99, 88, 105, 111, 120], start=1)]
    d = M.drawdowns(s)
    top = d["top"][0]
    assert top["depth"] == -20.0 and top["peak"] == "2020-01-02" and top["bottom"] == "2020-01-04" and top["recovered"] == "2020-01-06"
    open_fall = M.drawdowns([("2020-01-01", 100), ("2020-01-02", 90)])["top"][0]
    assert open_fall["recovered"] is None and open_fall["days_to_recover"] is None


def test_risk_capture():
    # fund moves exactly half of the benchmark every month: beta 0.5, capture about 50% both ways
    b, f, vb, vf = [], [], 100.0, 100.0
    moves = [0.04, -0.03, 0.05, -0.02, 0.03, -0.04] * 12
    d = date(2019, 1, 31)
    for m in moves:
        d = (d.replace(day=1) + timedelta(days=40)).replace(day=1) - timedelta(days=1) if False else d
        vb *= 1 + m
        vf *= 1 + m / 2
        b.append((d.isoformat(), vb))
        f.append((d.isoformat(), vf))
        d = (d.replace(day=28) + timedelta(days=4)).replace(day=1) + timedelta(days=27)
    r = M.risk(f, b, 10)
    assert abs(r["beta"] - 0.5) < 0.01, r
    # annualised (compounded) up and down months: a half-size mover captures a bit under half of the gains, a bit over half of the falls
    assert 40 < r["upside_capture"] < 50 and 50 < r["downside_capture"] < 60


def test_sip_and_xirr():
    flat = [((date(2020, 1, 1) + timedelta(days=i)).isoformat(), 10.0) for i in range(800)]
    s = M.sip(flat, 1000, 8, "2020-01-01")
    assert s["instalments"] == 27 and s["invested"] == 27000 and abs(s["value"] - 27000) < 0.01   # Jan 2020 to Mar 2022
    assert abs(s["xirr"]) < 0.01                                          # flat NAV: 0%
    up = M.sip(flat, 1000, 8, "2020-01-01", step_up=10)
    assert up["rows"][12]["amount"] == 1100 and up["rows"][24]["amount"] == 1210
    r = M.xirr([("2020-01-01", -100), ("2021-01-01", 110)])
    assert abs(r - 0.1) < 0.002


def test_growth_rebased():
    g = M.growth(steady(0.10, 3), steady(0.05, 3))
    assert g[0]["fund"] == 10000 and g[0]["bench"] == 10000 and g[-1]["fund"] > g[-1]["bench"]


def test_benchmark_mapping_and_names():
    assert D.benchmark_for({"category": "Equity Scheme - Mid Cap Fund", "name": "Invesco India Mid Cap Fund"}) == "NIFTY MIDCAP 150"
    assert D.benchmark_for({"category": "Other Scheme - Index Funds", "name": "UTI Nifty 50 Index Fund"}) == "NIFTY 50"
    assert D.benchmark_for({"category": "Other Scheme - Index Funds", "name": "UTI Nifty Next 50 Index Fund"}) == "NIFTY NEXT 50"
    assert D.benchmark_for({"category": "Equity Scheme - Large & Mid Cap Fund", "name": "X"}) == "NIFTY LARGEMIDCAP 250"
    assert D.benchmark_for({"category": "Other Scheme - FoF Domestic", "name": "SBI Gold Fund"}) is None
    assert D._norm_name("Invesco India Mid Cap Fund - Direct Plan - Growth") == D._norm_name("Invesco India Midcap Fund")



def test_ter_match():
    rows = {D._norm_name(n): {"name": n} for n in ("HDFC Flexi Cap Fund", "UTI Nifty 50 Index Fund", "UTI Nifty Next 50 Index Fund", "SBI Gold Fund")}
    assert D.ter_match(rows, "HDFC Flexi Cap Fund - Direct Plan - Growth")["name"] == "HDFC Flexi Cap Fund"
    assert D.ter_match(rows, "UTI Nifty 50 Index")["name"] == "UTI Nifty 50 Index Fund"      # trailing word missing
    assert D.ter_match(rows, "SBI Gold") is None or D.ter_match(rows, "SBI Gold")["name"] == "SBI Gold Fund"
    assert D.ter_match(rows, "Axis Bluechip Fund") is None                                       # no loose guesses


def test_ter_excel_table():
    import io, openpyxl
    from app.funds import data as D
    wb = openpyxl.Workbook(); ws = wb.active
    ws.append(["TER of MF schemes"])
    ws.append(["Scheme Name", "Regular Plan - Total TER (%)", "Direct Plan - Total TER (%)", "TER Date"])
    ws.append(["HDFC Flexi Cap Fund", 1.36, 0.75, "2026-11-30"])
    b = io.BytesIO(); wb.save(b)
    keep = D._ter_keep(D._ter_rows_from_excel(b.getvalue()))
    assert keep["hdfcflexicapfund"]["direct"] == 0.75 and keep["hdfcflexicapfund"]["regular"] == 1.36
    keep = D._ter_keep([{"Scheme_Name": "X Fund", "D_TER": "0.5", "R_TER": "1.5", "TER_Date": "2026-11-30T00:00"}])
    assert keep["xfund"]["direct"] == 0.5 and keep["xfund"]["date"] == "2026-11-30"


if __name__ == "__main__":
    bad = 0
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            try:
                f(); print("PASS", n)
            except Exception as e:  # noqa: BLE001
                import traceback; traceback.print_exc()
                bad += 1; print("FAIL", n, repr(e))
    sys.exit(1 if bad else 0)
