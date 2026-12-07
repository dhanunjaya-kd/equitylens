"""Funds & Bonds Phase 0: the parsers behind the source check, on the official layouts (offline):
python tests/test_funds_sourcecheck.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["EQL_DEMO"] = "1"
os.environ.setdefault("EQL_DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import store  # noqa: E402
from app.funds import sourcecheck as sc  # noqa: E402

store.init()

NAV_NEW = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date

Open Ended Schemes(Equity Scheme - Mid Cap Fund)

Invesco Mutual Fund

120403;INF205K01MV6;-;Invesco India Midcap Fund;Direct Plan;Growth Option;250.4400;23-Nov-2026
120404;-;INF205K01MW4;Invesco India Midcap Fund;Direct Plan;IDCW Option;83.4200;23-Nov-2026
100001;INF205K01BC9;-;Invesco India Midcap Fund;Regular Plan;Growth Option;185.7800;23-Nov-2026
100002;INF205K01ZZ1;-;Invesco India Largecap Fund;Direct Plan;Growth Option;80.0000;23-Nov-2026
135762;INF846K01WO1;-;Axis Children's Fund;Direct Plan;Growth Option;N.A.;04-Dec-2026
"""

NAV_OLD = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Net Asset Value;Date
Open Ended Schemes(Other Scheme - Index Funds)
UTI Mutual Fund
120716;INF789F01XA0;-;UTI Nifty 50 Index Fund - Growth Option- Direct;176.4400;09-Nov-2026
120717;INF789F01XB8;-;UTI Nifty Next 50 Index Fund - Direct Plan - Growth;26.8800;09-Nov-2026
"""

HISTORY = """Scheme Code;Scheme Name;ISIN Div Payout/ISIN Growth;ISIN Div Reinvestment;Net Asset Value;Repurchase Price;Sale Price;Date
Open Ended Schemes(Equity Scheme - Flexi Cap Fund)
HDFC Mutual Fund
118955;HDFC Flexi Cap Fund - Growth Option - Direct Plan;INF179K01UT0;;2374.13;;;12-Nov-2026
"""


def test_navall_new_layout():
    rows = sc.parse_navall(NAV_NEW)
    assert len(rows) == 4                                                          # the N.A. NAV is skipped
    inv = next(r for r in rows if r["code"] == "120403")
    assert inv["nav"] == 250.44 and inv["date"] == "2026-11-23" and inv["isin"] == "INF205K01MV6"
    assert inv["category"] == "Equity Scheme - Mid Cap Fund" and inv["amc"] == "Invesco Mutual Fund"
    hit = sc.find_fund(rows, next(f for f in sc.TEST_FUNDS if f["id"] == "invesco_mid"))
    assert hit["code"] == "120403"                                                  # Direct Growth, not IDCW / Regular / Largecap


def test_navall_old_layout():
    rows = sc.parse_navall(NAV_OLD)
    assert [r["code"] for r in rows] == ["120716", "120717"]
    hit = sc.find_fund(rows, next(f for f in sc.TEST_FUNDS if f["id"] == "uti_nifty50"))
    assert hit["code"] == "120716"                                                  # not Next 50


def test_history_layout():
    rows = sc.parse_navall(HISTORY)
    assert len(rows) == 1 and rows[0]["name"].startswith("HDFC Flexi Cap") and rows[0]["nav"] == 2374.13
    assert rows[0]["isin"] == "INF179K01UT0" and rows[0]["date"] == "2026-11-12"
    assert sc.find_fund(rows, sc.TEST_FUNDS[0])["code"] == "118955"


HISTORY_2026 = """Scheme Code;NAV Name;Plan;Option;ISIN Div Payout/ISIN Growth;ISIN Div Reinvestment;Net Asset Value;Date
Open Ended Schemes ( Equity Scheme - Multi Cap Fund )
Aditya Birla Sun Life Mutual Fund
148921;Aditya Birla Sun Life Multi-Cap Fund-Direct Growth;Direct Plan;GROWTH;INF209KB1Y49;;22.83;06-Nov-2026
148921;Aditya Birla Sun Life Multi-Cap Fund-Direct Growth;Direct Plan;GROWTH;INF209KB1Y49;;22.98;09-Nov-2026
"""


def test_history_2026_layout():
    """The layout AMFI's history download really sent on 7 Dec 2026."""
    rows = sc.parse_navall(HISTORY_2026)
    assert [(r["nav"], r["date"]) for r in rows] == [(22.83, "2026-11-06"), (22.98, "2026-11-09")]
    assert rows[0]["plan"] == "Direct Plan" and rows[0]["option"] == "GROWTH" and rows[0]["isin"] == "INF209KB1Y49"
    assert rows[0]["category"] == "Equity Scheme - Multi Cap Fund" and sc.is_direct_growth(rows[0])


def test_mfapi_and_nifty():
    j = {"meta": {"scheme_name": "X"}, "data": [{"date": "23-11-2026", "nav": "250.44000"}, {"date": "20-11-2026", "nav": "249.1"},
                                                {"date": "bad", "nav": "1"}]}
    got = sc.parse_mfapi(j)
    assert got["name"] == "X" and got["points"] == [("2026-11-20", 249.1), ("2026-11-23", 250.44)]
    body = json.dumps({"d": json.dumps([{"Date": "01 Dec 2026", "TotalReturnsIndex": "38000.1"}])})
    assert sc.parse_nifty_answer(body)[0]["TotalReturnsIndex"] == "38000.1"
    assert sc.parse_nifty_answer("<html>blocked</html>") == []
    assert sc.parse_nifty_answer(json.dumps([{"Date": "01 Dec 2026", "TotalReturnsIndex": "1"}]))[0]["Date"] == "01 Dec 2026"


def test_failures_are_reported_not_raised():
    def boom(rec):
        raise RuntimeError("no network")
    rec = sc._check("x", "X", "test", boom)
    assert rec["status"] == "fail" and "no network" in rec["detail"] and "ms" in rec


def test_proof_helpers():
    assert sc.raw_lines("a\n\n  b   c\n" + "x" * 500, 2) == ["RAW> a", "RAW> b c"]
    js = 'fetch("/api/ter-data?month=11") ; u="https://x.org/api/v1/ter"; s="/static/app.css"'
    assert sc.data_urls(js) == ["/api/ter-data?month=11", "https://x.org/api/v1/ter"]


if __name__ == "__main__":
    bad = 0
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            try:
                f(); print("PASS", n)
            except Exception as e:  # noqa: BLE001
                bad += 1; print("FAIL", n, repr(e))
    sys.exit(1 if bad else 0)
