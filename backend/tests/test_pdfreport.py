"""PDF reports build from sparse data without inventing anything (sections without data are skipped)."""
from datetime import date, timedelta
from io import BytesIO
from pypdf import PdfReader


def _check_public_report(pdf):
    text = " ".join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages).lower()
    assert "important disclaimer" in text and "delayed" in text
    for term in ("sources & references", "screener.in", "yahoo finance", "kuvera", "amfiindia", "mfapi.in"):
        assert term not in text, term


def _series(n, start=100.0, step=1.0):
    d0 = date(2020, 1, 1)
    return [((d0 + timedelta(days=7 * i)).isoformat(), start + i * step) for i in range(n)]


def test_compare_pdf_builds():
    from app.pdfreport import compare
    funds = [{"code": c, "name": n, "periods": {"1Y": a, "3Y": b, "5Y": None}, "whole": b, "end_value": 20000 + i * 1000, "first_nav": "2020-01-01",
              "worst_fall": {"depth": -20 - i, "peak": "2024-01-01", "bottom": "2024-03-01", "recovered": None, "days_to_recover": None},
              "risk": {"vol": 15 + i, "worst_month": -10, "best_month": 10, "up_months": 60}, "ter": 0.5 + i / 10, "direct_growth": True}
             for i, (c, n, a, b) in enumerate((("1", "Alpha Flexi Cap Fund", 10.0, 15.0), ("2", "Beta Flexi Cap Fund", 8.0, 14.0)))]
    growth = [{"date": d, "1": v * 100, "2": v * 95} for d, v in _series(150)]
    pdf = compare.build({"window": {"from": "2020-01-01", "to": "2022-11-16", "years": 2.9}, "funds": funds, "growth": growth,
                         "h2h": {"windows": 10, "best_pct": {"1": 60, "2": 40}, "median": {"1": 12, "2": 11}, "worst": {"1": 5, "2": 4}}, "overlap": [], "holdings_pending": ["2"]})
    _check_public_report(pdf)
    assert pdf[:4] == b"%PDF" and len(pdf) > 20000


def test_stock_pdf_with_little_data():
    from app.pdfreport import stock
    rep = {"symbol": "ABC", "company": {"name": "ABC Ltd", "ratios": {"current_price": 100, "pe": 20.0}, "tables": {}}, "analysis": {}}
    pdf = stock.build(rep, {})
    _check_public_report(pdf)
    assert pdf[:4] == b"%PDF"


def test_fund_pdf_with_little_data():
    from app.pdfreport import fund
    page = {"scheme": {"code": "1", "name": "New Fund", "nav": 10.5, "date": "2026-12-07", "category": "Equity Scheme - Flexi Cap Fund"},
            "periods": {"1M": {"fund": 1.0, "bench": None}}, "rolling": {}, "growth": [], "drawdowns": {"top": []}, "risk": None, "ter": None,
            "benchmark": {"name": None}, "history": {"from": "2026-06-01", "to": "2026-12-07", "days": 120}}
    pdf = fund.build(page, {"status": "loading"}, {"status": "loading"}, [], [], None)
    _check_public_report(pdf)
    assert pdf[:4] == b"%PDF"
