"""Phase 2 holdings: the portfolio-file reader and the file finder, on made-up files in the SEBI layout (no network)."""
import io
import sys
import zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import openpyxl  # noqa: E402

from app.funds import holdings as H  # noqa: E402


def book(blocks, one_sheet=False):
    wb = openpyxl.Workbook(); wb.remove(wb.active)
    ws = None
    for title, rows in blocks:
        if ws is None or not one_sheet:
            ws = wb.create_sheet(title[:28])
        ws.append(["Mirae Asset Mutual Fund"]); ws.append([title]); ws.append(["Monthly Portfolio Statement as on October 31, 2026"])
        ws.append(["Name of the Instrument", "ISIN", "Industry ^/ Rating", "Quantity", "Market/Fair Value (Rs. in Lacs)", "% to Net Assets", "YTM"])
        ws.append(["EQUITY & EQUITY RELATED"])
        for r in rows:
            ws.append(r)
        ws.append(["Total", None, None, None, 1000, 0.97]); ws.append(["TREPS", None, None, None, 30, 0.03]); ws.append(["Grand Total", None, None, None, 1030, 1])
    b = io.BytesIO(); wb.save(b); return b.getvalue()


STOCKS = [[f"Stock {i} Ltd", f"INE{i:03d}A01012", "Banks", 1000 * (i + 1), 100, 0.97 / 12] for i in range(12)]


def test_reads_blocks_and_scales_fractions():
    blocks = H.parse_book(H.grids_from_file(book([("Mirae Asset Large Cap Fund", STOCKS), ("Mirae Asset Midcap Fund", STOCKS[:5])])))
    assert len(blocks) == 2
    b = H.scheme_block(blocks, r"Mirae Asset Large Cap")
    assert b["scheme"] == "Mirae Asset Large Cap Fund" and b["as_of"] == date(2026, 10, 31)
    assert len(b["stocks"]) == 12 and b["stocks"][0]["qty"] == 1000
    assert abs(sum(x["pct"] for x in b["holdings"] if x["isin"]) - 97.0) < 0.01       # 0.97 written as a fraction → 97%
    assert all(x["name"] not in ("Total", "Grand Total") for x in b["holdings"])
    assert b["holdings"][0]["section"] == "EQUITY & EQUITY RELATED"


def test_many_schemes_in_one_sheet_and_zip():
    content = book([("Kotak Flexicap Fund", STOCKS), ("Kotak Bluechip Fund", STOCKS[:4])], one_sheet=True)
    blocks = H.parse_book(H.grids_from_file(content))
    assert [len(b["stocks"]) for b in blocks] == [12, 4]
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("a/flexi.xlsx", content)
    assert len(H.parse_book(H.grids_from_file(z.getvalue()))) == 2


def test_html_table_saved_as_xls():
    html = ("<html><table><tr><td>Scheme Name : DSP Flexi Cap Fund</td></tr>"
            "<tr><td>Name of Instrument</td><td>ISIN</td><td>Industry</td><td>Quantity</td><td>Market value (Rs. lakh)</td><td>% to Net Assets</td></tr>"
            + "".join(f"<tr><td>S{i}</td><td>INE{i:03d}B01010</td><td>IT</td><td>1,000</td><td>10</td><td>8.00%</td></tr>" for i in range(12))
            + "</table></html>").encode()
    b = H.parse_book(H.grids_from_file(html))[0]
    assert b["scheme"] == "DSP Flexi Cap Fund" and len(b["stocks"]) == 12 and b["stocks"][0]["pct"] == 8.0


def test_dates_in_names():
    assert H.text_date("PPFAS_Monthly_Portfolio_Report_October_31_2026.xls") == date(2026, 10, 31)
    assert H.text_date("NIMF-MONTHLY-PORTFOLIO-31-July-26.xls") == date(2026, 7, 31)
    assert H.text_date("MonthlyPortfolio30092026.xlsx") == date(2026, 9, 30)
    assert H.text_date("Monthly portfolio for the month of October 2026") == date(2026, 10, 31)
    assert H.text_date("Portfolio as on Nov 30,2025") == date(2025, 11, 30)


def test_link_picking():
    html = ('<a href="/f/NIMF-MONTHLY-PORTFOLIO-30-Sep-26.xls">Monthly portfolio for the month of September 2026</a>'
            '<a href="/f/NIMF-MONTHLY-PORTFOLIO-31-Oct-26.xls">Monthly portfolio for the month of October 2026</a>'
            '<a href="/f/Debt-Schemes-Portfolio-15-Nov-26.xls">Debt Schemes Portfolio as on 15th Nov 2026</a>'
            '<script>var x = {"file":"https:\\/\\/cdn.x.com\\/docs\\/Fortnightly_Portfolio_15112026.xlsx"}</script>')
    links = H.file_links(html, "https://mf.example.com/page")
    assert len(links) == 4
    best = H.newest(links)
    assert best[0]["url"] == "https://mf.example.com/f/NIMF-MONTHLY-PORTFOLIO-31-Oct-26.xls" and best[0]["month"] == "2026-10"
    assert len(best) == 2                                    # debt and fortnightly files left out


def test_templates_and_month_ends():
    ends = H.month_ends(2, date(2026, 12, 7))
    assert ends == [date(2026, 11, 30), date(2026, 10, 31)]
    u = H.fill_template("https://x/{YYYY}/Report_{Month}_{DD}_{YYYY}-{DD}-{Mon}-{YY}.xls", ends[0])
    assert u == "https://x/2026/Report_November_30_2026-30-Nov-26.xls"


def test_check_house_with_fake_site():
    content = book([("Parag Parikh Flexi Cap Fund", STOCKS)])

    class R:
        def __init__(self, code, body=b"", ctype="text/html", url=""):
            self.status_code, self.content, self.url = code, body, url
            self.text = body.decode("latin-1")
            self.headers = {"Content-Type": ctype, "Content-Length": str(len(body))}
            self.raw = io.BytesIO(body)
            self.raw.read = (lambda n=-1, decode_content=True, _b=self.raw: io.BytesIO.read(_b, n))

        def close(self):
            pass

    def get(url, **kw):
        if url.endswith(".xls") and "November_30_2026" in url:
            return R(200, content, "application/vnd.ms-excel", url)
        if url.endswith(".xls"):
            return R(404, b"", url=url)
        return R(200, b"<html><p>nothing here</p></html>", url=url)

    h = {"id": "t", "label": "Test", "test": r"Parag Parikh Flexi Cap", "pages": ["https://amc.x.com/p/"],
         "templates": ["https://amc.x.com/{YYYY}/PPFAS_Monthly_Portfolio_Report_{Month}_{DD}_{YYYY}.xls"]}
    rec = H.check_house(h, get, today=date(2026, 12, 7))
    assert rec["status"] == "pass", rec
    assert "12 stocks" in rec["detail"] and "97.0%" in rec["detail"]


if __name__ == "__main__":
    bad = 0
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            try:
                f(); print("PASS", n)
            except Exception as e:  # noqa: BLE001
                bad += 1; print("FAIL", n, type(e).__name__, e)
    sys.exit(1 if bad else 0)
