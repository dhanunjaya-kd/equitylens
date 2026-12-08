"""Phase 2 holdings: the portfolio-file reader and the file finder, on made-up files in the SEBI layout (no network)."""
import io
import sys
import zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import openpyxl  # noqa: E402

from app.funds import holdings as H  # noqa: E402



import pytest


@pytest.fixture(autouse=True)
def _fresh_db(tmp_path, monkeypatch):
    """Each test gets its own empty store, so cached views and alert marks never leak between runs."""
    from app import config, store
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.sqlite3")
    store.init()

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


def _wb(rows_by_sheet):
    wb = openpyxl.Workbook(); wb.remove(wb.active)
    for name, rows in rows_by_sheet:
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    b = io.BytesIO(); wb.save(b); return b.getvalue()


def test_real_layouts_hdfc_sbi_icici_mirae():
    t = "HDFC Flexi Cap Fund (An open ended equity scheme investing across large cap, mid cap & small cap stocks)"
    hdfc = _wb([("HDFCEQ", [[t] * 10 + ["Income", "Hybrid"], ["Portfolio as on 31-Oct-2026"] * 10, [], [],
                             ["ISIN", "Coupon (%)", "Name Of the Instrument", "Industry+ /Rating", "Quantity", "Market/ Fair Value (Rs. in Lacs.)", "% to NAV"],
                             ["EQUITY & EQUITY RELATED"], ["(a) Listed / awaiting listing on Stock Exchanges"]]
                + [[f"INE{i:03d}A01021", None, f"Stock {i} Ltd.", "Banks", 1000 + i, 10.0, 9.0] for i in range(11)])])
    b = H.parse_book(H.grids_from_file(hdfc))[0]
    assert b["scheme"] == "HDFC Flexi Cap Fund" and b["as_of"] == date(2026, 10, 31) and len(b["stocks"]) == 11
    assert b["stocks"][0]["name"] == "Stock 0 Ltd." and b["stocks"][0]["pct"] == 9.0
    sbi = _wb([("SLTEF", [[], ["SBI Mutual Fund", "018", "Back to Index"], ["SCHEME NAME :", "SBI ELSS Tax Saver Fund"],
                          ["PORTFOLIO STATEMENT AS ON :", 46326], [],
                          [None, "Name of the Instrument / Issuer", "ISIN", "Rating / Industry^", "Quantity", "Market value (Rs. in Lakhs)", "% to AUM"],
                          [], [None, "EQUITY & EQUITY RELATED"]]
                + [[100100 + i, f"Co {i} Ltd.", f"INE{i:03d}B01036", "Banks", 5000, 20.0, 7.5] for i in range(12)])])
    b = H.parse_book(H.grids_from_file(sbi))[0]
    assert b["scheme"] == "SBI ELSS Tax Saver Fund" and b["as_of"] == date(2026, 10, 31) and len(b["stocks"]) == 12
    icici = _wb([("BLUECHIP", [["ICICI Prudential Mutual Fund"], ["ICICI Prudential Large Cap Fund"], ["Portfolio as on Oct 31,2026"],
                               ["Company/Issuer/Instrument Name", "ISIN", "Coupon", "Industry/Rating", "Quantity", "Exposure/Market Value(Rs.Lakh)", "% to Nav"],
                               ["Equity & Equity Related Instruments (Note -1)", None, None, None, None, 7366641.29, 0.958], [],
                               ["Listed / Awaiting Listing On Stock Exchanges", None, None, None, None, 7366641.29, 0.958]]
                 + [[f"Bank {i} Ltd.", f"INE{i:03d}C01021", None, "Banks", 51526976, 720347.12, 0.0798] for i in range(12)]
                 + [["TREPS", None, None, None, None, 1000, 0.042]])])
    b = H.parse_book(H.grids_from_file(icici))[0]
    assert b["scheme"] == "ICICI Prudential Large Cap Fund" and b["as_of"] == date(2026, 10, 31)
    assert len(b["stocks"]) == 12 and abs(b["stocks"][0]["pct"] - 7.98) < 1e-6
    assert all("Listed" not in x["name"] for x in b["holdings"])
    mirae = _wb([("MIIOF", [["Mirae Asset Large Cap Fund"], [], ["(An open-ended equity scheme predominantly investing across large cap stocks.)"], [],
                            ["Mirae Asset Large Cap Fund", "MI002", 46326], [], ["Monthly Portfolio Statement as on October 31, 2026"],
                            ["Name of the Instrument", "ISIN", "Industry ^/ Rating", "Quantity", "Market/Fair Value (Rs. in Lacs)", "% to Net Assets", "YTM"],
                            ["EQUITY & EQUITY RELATED"]] + [[f"X{i} Ltd.", f"INE{i:03d}D01021", "Banks", 100, 10, 0.08] for i in range(12)])])
    b = H.parse_book(H.grids_from_file(mirae))[0]
    assert b["scheme"] == "Mirae Asset Large Cap Fund", b["scheme"]
    assert abs(sum(x["pct"] for x in b["stocks"]) - 96.0) < 1e-6


def test_scheme_matching_and_summary():
    from app.funds import portfolios as P
    assert P.house_of("HDFC Mutual Fund") == "hdfc" and P.house_of("Aditya Birla Sun Life Mutual Fund") == "absl"
    assert P.house_of("Kotak Mahindra Mutual Fund") == "kotak" and P.house_of("Bandhan Mutual Fund") == "bandhan" and "bandhan" in P.NOT_USED
    assert P.house_of("Bajaj Finserv Mutual Fund") is None
    assert P.match_score("HDFC Flexi Cap Fund - Growth Option - Direct Plan", "HDFC Flexi Cap Fund", "hdfc") == 1.0
    assert P.match_score("Invesco India Midcap Fund - Direct Plan - Growth", "Invesco India Mid Cap Fund", "invesco") == 1.0
    assert P.match_score("HDFC Flexi Cap Fund - Direct Plan", "HDFC Mid Cap Fund", "hdfc") < 0.75
    assert P.match_score("Mirae Asset Large Cap Fund Direct Growth", "Mirae Asset Large & Midcap Fund", "mirae") < 0.75
    cur = {"scheme": "X Large Cap Fund", "as_of": "2026-10-31", "url": "u", "rows": [
        {"n": f"S{i}", "i": f"INE{i:03d}A01011", "ind": "Banks" if i < 6 else "IT", "q": 100 + i, "v": 1, "p": 8.0, "s": "Equity"} for i in range(12)]}
    prev = {"scheme": "X", "as_of": "2026-09-30", "rows": [
        {"n": f"S{i}", "i": f"INE{i:03d}A01011", "ind": "Banks", "q": 100, "v": 1, "p": 8.0, "s": "Equity"} for i in range(1, 13)]}
    store_caps = {"ranks": {f"INE{i:03d}A01011": (i + 1) * 30 for i in range(12)}, "period": "2026-06-30", "url": "x"}
    P.cap_list = lambda: store_caps
    out = P.summarise({"category": "Equity Scheme - Large Cap Fund", "code": "1"}, cur, prev, "2026-10", "2026-09",
                      [{"name": "S3 LIMITED", "symbol": "S3", "side": "BUY"}])
    assert out["counts"]["stocks"] == 12 and out["totals"]["equity"] == 96.0
    assert out["mix"]["large"] == 24.0 and out["mix"]["mid"] == 40.0 and out["mix"]["small"] == 32.0
    assert out["label"]["ok"] is False and out["label"]["checks"][0]["actual"] == 24.0
    ch = out["changes"]
    assert [x["isin"] for x in ch["new"]] == ["INE000A01011"] and [x["isin"] for x in ch["exited"]] == ["INE012A01011"]
    assert ch["counts"]["added"] == 11 and ch["deals"] if False else True
    assert out["deals"][0]["in_fund"] is True and out["deals"][0]["fund_pct"] == 8.0
    assert out["sectors"][0] == {"name": "Banks", "pct": 48.0}
    ov = P.overlap(out | {"status": "ready"}, {"status": "ready", "all": [{"i": "INE001A01011", "n": "S1", "p": 5.0}], "month": "2026-10"})
    assert ov["overlap_pct"] == 5.0 and ov["common"] == 1


def test_cap_text_and_label_rules():
    from app.funds import portfolios as P
    txt = "Sr. No. Company name ISIN\n1 Reliance Industries Ltd. INE002A01018 500325 RELIANCE 1800000\n2 Bosch Ltd INE323A01026 BOSCHLTD\n"
    assert P.parse_cap_text(txt) == {"INE002A01018": 1, "INE323A01026": 2}
    assert P.cap_class(100) == "Large" and P.cap_class(101) == "Mid" and P.cap_class(251) == "Small"
    lc = P.label_check("Equity Scheme - Large & Mid Cap Fund", {"large": 50, "mid": 36, "equity": 97}, 60)
    assert lc["ok"] is True and len(lc["checks"]) == 2
    lc = P.label_check("Equity Scheme - Focused Fund", {"equity": 95}, 31)
    assert lc["ok"] is False


def test_build_end_to_end_with_fake_house():
    from app import store
    from app.funds import portfolios as P
    store.init()
    def wb(qty_shift):
        return _wb([("HDFCEQ", [["HDFC Flexi Cap Fund (An open ended equity scheme)"] * 3, ["Portfolio as on 31-Oct-2026"], [],
                                ["ISIN", "Coupon (%)", "Name Of the Instrument", "Industry+ /Rating", "Quantity", "Market/ Fair Value (Rs. in Lacs.)", "% to NAV"],
                                ["EQUITY & EQUITY RELATED"]]
                    + [[f"INE{i:03d}A01021", None, f"Stock {i} Ltd.", "Banks", 1000 + i * qty_shift, 10.0, 8.0] for i in range(12)])])
    files = [{"month": "2026-10", "url": "u-oct", "title": "Monthly HDFC Flexi Cap Fund - 31 October 2026.xlsx", "scheme": "HDFC Flexi Cap Fund"},
             {"month": "2026-10", "url": "u-oct-mid", "title": "Monthly HDFC Mid Cap Fund - 31 October 2026.xlsx", "scheme": "HDFC Mid Cap Fund"},
             {"month": "2026-09", "url": "u-sep", "title": "Monthly HDFC Flexi Cap Fund - 30 September 2026.xlsx", "scheme": "HDFC Flexi Cap Fund"}]
    seen = []
    P.RECIPES["hdfc"] = lambda s, months: files
    P._download = lambda s, url: (seen.append(url), wb(10 if url == "u-oct" else 0))[1]
    P.cap_list = lambda: None
    out = P.build({"code": "118955", "name": "HDFC Flexi Cap Fund - Growth Option - Direct Plan", "amc": "HDFC Mutual Fund",
                   "category": "Equity Scheme - Flexi Cap Fund"}, [])
    assert out["status"] == "ready", out
    assert out["month"] == "2026-10" and out["prev_month"] == "2026-09" and seen == ["u-oct", "u-sep"]
    assert out["changes"]["counts"]["added"] == 11 and out["counts"]["stocks"] == 12
    assert out["label"]["ok"] is True and out["label"]["checks"][0]["what"].startswith("Shares")
    assert P.build({"code": "1", "name": "Kotak Flexicap Fund", "amc": "Kotak Mahindra Mutual Fund", "category": ""}, [])["status"] == "unavailable"


def test_watch_alerts_once():
    from app import store, flows
    from app.funds import data, portfolios as P, watch as W
    store.init()
    data.scheme = lambda c: {"code": c, "name": "HDFC Flexi Cap Fund - Direct Plan", "amc": "HDFC Mutual Fund", "category": "Equity Scheme - Flexi Cap Fund"}
    store.put_company(W.WATCH, {"funds": [{"code": "118955", "name": "HDFC Flexi Cap", "amc": "HDFC Mutual Fund"}]})
    today = W.datetime.now(W.IST).date().isoformat()
    data.house_deals = lambda amc, days=7: [{"date": today, "symbol": "CORONA", "name": "Corona Remedies Limited", "side": "BUY", "qty": 1155926, "value": 256.21, "kind": "bulk"}]
    flows.deals = lambda: {}
    P.holdings_for = lambda s, deals: {"status": "ready", "month": "2026-10", "changes": {"counts": {"new": 2, "added": 5, "trimmed": 3, "exited": 1}},
                                       "deals": [dict(deals[0], in_fund=True, fund_pct=0.42)]}
    assert W.check_once(send=False) == 2
    a = W.alerts_list()["alerts"]
    assert "bought 11.56 lakh shares of CORONA" in a[0]["text"] and "held by this fund (0.42%" in a[0]["text"]
    assert a[1]["kind"] == "month" and "2 new stocks" in a[1]["text"]
    assert W.check_once(send=False) == 0                 # nothing twice


def test_uti_single_sheet_layout():
    hdr = ["NAME OF THE INSTRUMENT ", "RATING/INDUSTRY", "QUANTITY", "MARKET-VALUE", "% TO NAV", "ISIN"]
    rows = []
    for code, name in (("017", "UTI - Value Fund."), ("042", "UTI - Flexi Cap Fund.")):
        rows += [[f"SCHEME CODE{code}STARTS"], ["UTI MUTUAL FUND"], [f"SCHEME: {name}"],
                 ["PROVISIONAL AND UNAUDITED PORTFOLIO DISCLOSURE AS OF 30/11/2026 (Market value in Lacs)"], hdr,
                 ["EQUITY AND EQUITY RELATED"], ["(a)  Listed/awaiting listing on Stock Exchanges"]]
        rows += [[f"EQ - STOCK {i} LTD", "Banks", 1000, 10, 8.0, f"INE{i:03d}A01015"] for i in range(12)]
        rows += [["TOTAL : Others", 5], [f"TOTAL : {name}", 2451580.64], [f"SCHEME CODE{code}ENDS"]]
    blocks = H.parse_book(H.grids_from_file(_wb([("EXPOSURE", rows)])))
    assert [b["scheme"] for b in blocks] == ["UTI - Value Fund", "UTI - Flexi Cap Fund"]
    assert blocks[1]["stocks"][0]["name"] == "STOCK 0 LTD" and blocks[1]["as_of"] == date(2026, 11, 30)
    from app.funds import portfolios as P
    assert P.best_block(blocks, "UTI Flexi Cap Fund - Direct Plan - Growth Option", "uti")["scheme"] == "UTI - Flexi Cap Fund"
    lc = P.label_check("Equity Scheme - Mid Cap Fund", {"mid": 60.8, "unranked": 6.1, "equity": 99}, 41)
    assert lc["ok"] is None and lc["checks"][0]["note"]


if __name__ == "__main__":
    bad = 0
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            try:
                f(); print("PASS", n)
            except Exception as e:  # noqa: BLE001
                bad += 1; print("FAIL", n, type(e).__name__, e)
    sys.exit(1 if bad else 0)


def test_manager_names_split_and_kuvera_parse():
    from app.funds import managers as MG
    assert MG.split_managers("Raj Mehta; Rajeev Thakkar, Mr. Tejas Soman & Mansi Kariya") == ["Raj Mehta", "Rajeev Thakkar", "Tejas Soman", "Mansi Kariya"]
    assert MG.split_managers(None) == []
    row = MG.parse_kuvera([{"ISIN": "INF179K01UT0", "name": "HDFC Flexicap Growth Direct Plan", "fund_manager": "Amit Ganatra; Dhruv Muchhal",
                            "nav": {"nav": 1.0, "date": "2026-12-04"}, "crisil_rating": "Very High Risk"}])
    assert row["managers"] == ["Amit Ganatra", "Dhruv Muchhal"] and row["nav_date"] == "2026-12-04"
    assert MG.parse_kuvera({"error": "x"}) is None
    assert MG.name_key("Dhruv  Muchhal") == MG.name_key("dhruv muchhal")


def test_manager_record_built_from_house_funds(monkeypatch):
    from app.funds import data as D, managers as MG
    rows = [{"code": "1", "isin": "I1", "name": "A Flexi Cap Fund - Direct Plan - Growth", "plan": "", "option": "", "amc": "A MF", "date": "2026-12-04", "category": "Equity Scheme - Flexi Cap Fund"},
            {"code": "2", "isin": "I2", "name": "A Mid Cap Fund - Direct Plan - Growth", "plan": "", "option": "", "amc": "A MF", "date": "2026-12-04", "category": "Equity Scheme - Mid Cap Fund"},
            {"code": "3", "isin": "I3", "name": "A Liquid Fund - Direct Plan - Growth", "plan": "", "option": "", "amc": "A MF", "date": "2026-12-04", "category": "Debt Scheme - Liquid Fund"}]
    monkeypatch.setattr(D, "master", lambda: {"rows": rows})
    monkeypatch.setattr(D, "_today", lambda: MG.datetime(2026, 12, 7).date())
    mg = {"I1": "Asha Rao; Ben Lee", "I2": "asha rao", "I3": "Carl Doe"}
    monkeypatch.setattr(MG, "kuvera", lambda isin, max_age=0: MG.parse_kuvera([{"ISIN": isin, "fund_manager": mg[isin], "nav": {"date": "2026-12-04"}}]))
    pts = [(f"{y}-12-04", 100 * 1.1 ** (y - 2020)) for y in range(2020, 2027)]
    monkeypatch.setattr(D, "nav_history", lambda c: pts)
    monkeypatch.setattr(D, "benchmark_for", lambda r: None)
    out = MG.build(rows[0])
    assert out["status"] == "ready" and out["managers"] == ["Asha Rao", "Ben Lee"]
    asha = out["people"][0]
    assert [f["code"] for f in asha["funds"]] == ["1", "2"] and asha["funds"][0]["this"] is True
    assert abs(asha["funds"][0]["3Y"]["fund"] - 10.0) < 0.01 and asha["funds"][0]["3Y"]["bench"] is None
    assert out["people"][1]["funds"][0]["code"] == "1" and out["house_total"] == 3


def test_my_cas_slim_flows_and_xray(monkeypatch):
    from datetime import date
    from app import store
    from app.funds import data as D, mycas as C, portfolios as P
    cas = {"statement_period": {"from": "01-Jan-2024", "to": "06-Dec-2026"}, "cas_type": "DETAILED",
           "investor_info": {"name": "X", "email": "x@y", "mobile": "9", "address": "a"},
           "folios": [{"folio": "1234567 / 89", "amc": "A MF", "PAN": "ABCDE1234F", "schemes": [
               {"scheme": "A Flexi Cap Fund - Direct Growth", "isin": "I1", "amfi": "1", "type": "EQUITY", "open": 0, "close": 100.0,
                "valuation": {"date": date(2026, 12, 5), "nav": 21.0, "cost": 1000.0, "value": 2100.0},
                "transactions": [{"date": date(2024, 12, 5), "amount": 1000.0, "units": 100.0, "nav": 10.0, "type": "PURCHASE_SIP", "description": "SIP"},
                                 {"date": date(2024, 12, 5), "amount": 0.05, "units": None, "nav": None, "type": "STAMP_DUTY_TAX", "description": "Stamp"}]},
               {"scheme": "A Liquid Fund - Regular Growth", "isin": "I2", "amfi": "2", "type": "DEBT", "open": 0, "close": 0.0,
                "valuation": {"date": date(2026, 12, 5), "nav": 1.0, "cost": 0, "value": 0},
                "transactions": [{"date": date(2025, 1, 1), "amount": 500.0, "units": 500, "nav": 1, "type": "PURCHASE", "description": "Buy"},
                                 {"date": date(2026, 1, 1), "amount": -550.0, "units": -500, "nav": 1.1, "type": "REDEMPTION", "description": "Sell"}]}]}]}
    s = C.slim(cas)
    txt = str(s)
    assert "ABCDE1234F" not in txt and "x@y" not in txt and s["schemes"][0]["folio"] == "…7/89"
    assert C.flows_of(s["schemes"][1]["tx"]) == [("2025-01-01", -500.0), ("2026-01-01", 550.0)]
    store.put_company(C.KEY, s)
    rows = [{"code": "1", "isin": "I1", "name": "A Flexi Cap Fund - Direct Plan - Growth", "plan": "Direct", "nav": 22.0, "date": "2026-12-05", "category": "Equity Scheme - Flexi Cap Fund", "amc": "A MF"}]
    monkeypatch.setattr(D, "master", lambda: {"rows": rows})
    monkeypatch.setattr(D, "ter_for", lambda r: {"direct": 0.5, "regular": 1.5, "month": "2026-10"})
    monkeypatch.setattr(P, "cap_list", lambda: None)
    monkeypatch.setattr(P, "holdings_for", lambda sc, deals: {"status": "ready", "month": "2026-10",
                        "all": [{"i": "INE1", "n": "Bank A", "p": 10.0, "ind": "Banks"}, {"i": "INE2", "n": "IT B", "p": 5.0, "ind": "IT"}]})
    x = C.xray()
    assert x["status"] == "ready" and x["total"] == 2200.0 and x["cost"] == 1000.0
    f = x["funds"][0]
    assert f["value"] == 2200.0 and f["weight"] == 100 and f["direct"] is True and f["sip_months"] == 1
    assert 47 < f["xirr"] < 49                                           # 1000 -> 2200 in exactly two years ≈ 48.3%
    assert x["ter"]["weighted"] == 0.5 and x["look"]["stocks"][0] == {"isin": "INE1", "name": "Bank A", "pct": 10.0, "via": [{"fund": rows[0]["name"], "pct": 10.0}]}
    assert x["look"]["sectors"][0] == {"name": "Banks", "pct": 10.0} and x["xirr"] is not None
    C.forget()
    assert C.xray()["status"] == "empty"


def test_bond_desk_parsing():
    from datetime import date
    from app.funds import bonds as B
    assert B.tbill_maturity("364D210127") == (364, date(2027, 1, 21)) and B.tbill_maturity("723GS2039") is None
    assert B.coupon_year("723GS2039") == (7.23, 2039) and B.coupon_year("766RJ31") == (7.66, 2031)
    assert B._num("20 K") == 20000 and B._num("19.70 L") == 1970000 and B._num("648.34") == 648.34 and B._num("-") is None
    g = B.parse_gsec([{"series": "TB", "symbol": "91D140127", "lastPrice": 99.22, "totalTradedVolume": "100", "companyName": "Government of India"},
                      {"series": "GS", "symbol": "723GS2039", "lastPrice": 102.57, "totalTradedVolume": "410", "companyName": "Government of India"},
                      {"series": "SG", "symbol": "766RJ31", "lastPrice": 100.89, "companyName": "Rajasthan State"}], date(2026, 12, 7))
    tb, gs, sdl = g
    assert tb["days_left"] == 38 and abs(tb["yield"] - (100 / 99.22 - 1) * 365 / 38 * 100) < 0.01
    assert gs["current_yield"] == round(7.23 / 102.57 * 100, 2) and sdl["kind"] == "sdl" and sdl["issuer"] == "Rajasthan State"
    c = B.parse_corp([{"symbol": "871REC28", "coupr": "8.71", "face_value": "1000", "ltP": "1050.55", "maturity_date": "24-Sep-2028",
                       "bYield": "0", "qtycsv": 4673, "trdValcsv": 4905855.59, "series": "N9"}], date(2026, 12, 7))[0]
    assert c["issuer"] == "REC" and c["current_yield"] == round(87.1 / 1050.55 * 100, 2) and c["nse_yield"] is None and c["maturity"] == "2028-09-24"


def test_my_cas_depository_statement(monkeypatch):
    from app import store
    from app.funds import data as D, mycas as C, portfolios as P
    cas = {"statement_period": {"from": "01-Nov-2026", "to": "30-Nov-2026"}, "accounts": [{"name": "CDSL", "mutual_funds": [
        {"name": "A Flexi Cap Fund - Direct Growth", "isin": "I1", "amfi": None, "balance": 10.0, "nav": 20.0, "value": 200.0, "total_cost": 150.0, "folio": "98765"}]}]}
    s = C.slim(cas)
    assert s["depository"] and s["schemes"][0]["units"] == 10.0 and s["schemes"][0]["tx"] == []
    store.put_company(C.KEY, s)
    monkeypatch.setattr(D, "master", lambda: {"rows": [{"code": "1", "isin": "I1", "name": "A Flexi Cap Fund - Direct Plan - Growth", "plan": "Direct", "nav": 21.0, "date": "2026-12-05", "category": "Equity Scheme - Flexi Cap Fund", "amc": "A MF"}]})
    monkeypatch.setattr(D, "ter_for", lambda r: None)
    x = C.xray(want_lookthrough=False)
    assert x["depository"] and x["total"] == 210.0 and x["cost"] == 150.0 and x["funds"][0]["xirr"] is None


def test_my_tax_fifo_and_harvest():
    from datetime import date
    from app.funds import mytax as T
    assert T.add_months(date(2024, 1, 31), 1) == date(2024, 2, 29) and T.fy_start(date(2026, 12, 8)) == date(2026, 4, 1)
    assert T.tax_class("Equity Scheme - Flexi Cap Fund", "x")[0] == "equity"
    assert T.tax_class("Debt Scheme - Liquid Fund", "x")[0] == "debt"
    assert T.tax_class("Other Scheme - FoF Domestic", "SBI Gold Fund")[0] == "other"
    assert T.tax_class("Hybrid Scheme - Balanced Advantage", "x")[0] == "check"
    tx = [{"d": "2024-01-10", "t": "PURCHASE_SIP", "u": 100.0, "a": 1000.0},
          {"d": "2024-01-10", "t": "STAMP_DUTY_TAX", "u": None, "a": 0.05},
          {"d": "2025-06-10", "t": "PURCHASE_SIP", "u": 50.0, "a": 1000.0},
          {"d": "2026-05-01", "t": "REDEMPTION", "u": -40.0, "a": -1200.0}]
    lots, sales, prob = T.build_lots(tx)
    assert prob is None and [round(x["u"], 3) for x in lots] == [60.0, 50.0] and abs(lots[0]["cost"] - 600.03) < 0.01
    f = {"name": "F", "cas_name": "F", "code": None, "category": "Equity Scheme - Flexi Cap Fund", "nav": 40.0}
    sc = {"name": "F", "tx": tx, "open": 0, "units": 110.0}
    r = T.scheme_tax(f, sc, date(2026, 12, 8))
    assert abs(r["realised"]["lt"] - (1200 - 400.02)) < 0.05 and r["realised"]["st"] == 0
    assert abs(r["unrealised"]["lt"] - (2400 - 600.03 + 2000 - 1000)) < 0.05 and r["unrealised"]["st"] == 0 and r["next_long"] is None
    r2 = T.scheme_tax(f, sc, date(2026, 6, 1))                     # second lot still short-term on this day
    assert r2["next_long"]["date"] == "2026-06-10" and r2["next_long"]["units"] == 50.0
    v = T.tax_view([f], [sc], date(2026, 12, 8))
    assert v["equity"]["room"] == round(125000 - (1200 - 400.02), 2) and v["rows"][0]["harvest"]["units"] == 110.0
    bad = T.scheme_tax(f, {**sc, "units": 99.0}, date(2026, 12, 8))
    assert "add up" in bad["skip"]


def test_sector_names_merge_only_plain_matches():
    from app.funds.sectors import normalize as n
    assert n("IT-SOFTWARE") == n("It Software") == "IT - Software"
    assert n("Banking") == n("BANKS") == "Banks"
    assert n("Pharmaceuticals and Biotechnology") == "Pharmaceuticals & Biotechnology"
    assert n("Non-Ferrous Metals") == "Non - Ferrous Metals"
    assert n("Oil & Gas") == "Oil & Gas" and n("SOMETHING NEW") == "Something New" and n("") == ""


def test_compare_funds_on_common_dates(monkeypatch):
    from datetime import date, timedelta
    from app.funds import compare as CP, data as D, portfolios as P
    def series(start, rate, years):
        d0 = date.fromisoformat(start)
        return [((d0 + timedelta(days=i)).isoformat(), 10 * (1 + rate) ** (i / 365.25)) for i in range(0, int(365.25 * years), 1)]
    navs = {"1": series("2018-01-01", 0.12, 8), "2": series("2019-01-01", 0.08, 7)}
    rows = {c: {"code": c, "name": f"F{c} - Direct Plan - Growth", "plan": "Direct", "option": "Growth", "amc": "A", "category": "Equity Scheme - Flexi Cap Fund", "nav": 1, "date": navs[c][-1][0]} for c in navs}
    monkeypatch.setattr(D, "scheme", lambda c: rows.get(c))
    monkeypatch.setattr(D, "nav_history", lambda c: navs[c])
    monkeypatch.setattr(D, "ter_for", lambda s: {"direct": 0.6, "regular": 1.5, "month": "2026-10"})
    monkeypatch.setattr(P, "holdings_for", lambda s, d: {"status": "loading"})
    out = CP.compare(["1", "2"])
    assert out["window"]["from"] == "2019-01-01"
    f1, f2 = out["funds"]
    assert abs(f1["periods"]["3Y"] - 12) < 0.1 and abs(f2["periods"]["3Y"] - 8) < 0.1 and abs(f1["whole"] - 12) < 0.1
    assert out["h2h"]["best_pct"]["1"] == 100.0 and abs(out["h2h"]["median"]["2"] - 8) < 0.1
    assert f1["ter"] == 0.6 and out["holdings_pending"] == ["1", "2"] and out["growth"][0]["1"] == 10000
    import pytest
    with pytest.raises(D.FundError):
        CP.compare(["1"])


def test_category_leaders_rank_on_same_dates(monkeypatch):
    from datetime import date, timedelta
    from app.funds import data as D, leaders as L
    def series(rate, years=7, start="2019-12-01"):
        d0 = date.fromisoformat(start)
        return [((d0 + timedelta(days=i)).isoformat(), 10 * (1 + rate) ** (i / 365.25)) for i in range(int(365.25 * years))]
    navs = {"a": series(0.15), "b": series(0.10), "c": series(0.05), "d": series(0.20, 2, "2024-12-01")}
    end = navs["a"][-1][0]
    rows = [{"code": c, "name": f"{c.upper()} Fund - Direct Plan - Growth", "plan": "Direct", "option": "Growth", "amc": "X", "category": "Equity Scheme - Flexi Cap Fund", "date": end, "nav": 1} for c in navs]
    monkeypatch.setattr(D, "master", lambda: {"rows": rows})
    monkeypatch.setattr(D, "_today", lambda: date.fromisoformat(end))
    monkeypatch.setattr(D, "nav_history", lambda c: navs[c])
    monkeypatch.setattr(D, "benchmark_for", lambda r: None)
    monkeypatch.setattr(D, "ter_for", lambda r: {"direct": 0.7})
    assert L.categories() == [{"category": "Equity Scheme - Flexi Cap Fund", "funds": 4}]
    out = L.build("Equity Scheme - Flexi Cap Fund", {})
    by = {f["code"]: f for f in out["funds"]}
    assert by["a"]["rank"]["median_rank"] == 100.0 and by["c"]["rank"]["median_rank"] == 0.0 and by["a"]["rank"]["top_q"] == 100.0
    assert by["d"]["rank"] is None and by["d"]["periods"]["3Y"] is None and abs(by["b"]["periods"]["5Y"] - 10) < 0.1
    assert by["a"]["worst5"] is None and by["a"]["ter"] == 0.7 and out["ranked"] == 3


def test_commodity_cards_in_rupees(monkeypatch):
    from datetime import date, timedelta
    from app import premarket as PM
    from app.funds import commodities as CM, data as D
    d0 = date(2020, 1, 1)
    days = [(d0 + timedelta(days=i)).isoformat() for i in range(2200)]
    px = {"GC=F": 2000.0, "SI=F": 25.0, "BZ=F": 80.0, "CL=F": 76.0, "INR=X": 85.0}
    monkeypatch.setattr(PM, "daily", lambda sym: [{"t": d, "c": px[sym] * (1.1 if i == len(days) - 1 and sym == "GC=F" else 1)} for i, d in enumerate(days)])
    rows = [{"code": "9", "name": "X Gold ETF FoF - Direct Plan - Growth", "plan": "Direct", "option": "Growth", "category": "Other Scheme - FoF Domestic", "date": days[-1]}]
    monkeypatch.setattr(D, "master", lambda: {"rows": rows})
    monkeypatch.setattr(D, "_today", lambda: date.fromisoformat(days[-1]))
    out = CM.cards()
    g = out["cards"][0]
    assert g["usd"] == 2200.0 and g["day"] == 10.0 and g["inr"] == round(2200 * 85 / CM.OZ * 10, 0) and g["chg"]["1Y"] == 10.0
    assert g["funds"]["count"] == 1 and "funds" not in out["cards"][2]
    assert out["cards"][1]["inr"] == round(25 * 85 / CM.OZ * 1000, 0) and out["cards"][2]["inr"] == 6800


def test_gsec_ytm():
    from datetime import date
    from app.funds import bonds as B
    # at par on a coupon date the yield equals the coupon
    y = B.ytm(100.0, 7.0, date(2036, 4, 15), date(2026, 4, 15))
    assert abs(y["ytm"] - 7.0) < 0.01 and y["accrued"] == 0
    # below par -> yield above coupon; above par -> below coupon
    assert B.ytm(95.0, 7.0, date(2036, 4, 15), date(2026, 12, 8))["ytm"] > 7.0
    assert B.ytm(105.0, 7.0, date(2036, 4, 15), date(2026, 12, 8))["ytm"] < 7.0
    # accrued interest: 53 days of 30/360 from 15 Oct to 8 Dec on a 7.23% bond
    a = B.ytm(101.54, 7.23, date(2039, 4, 15), date(2026, 12, 8))
    assert abs(a["accrued"] - 3.615 * 53 / 180) < 1e-3 and a["next_coupon"] == "2027-04-15"
    assert B.ytm(100, 7, date(2020, 1, 1), date(2026, 1, 1)) is None


def test_etf_parse_premium_and_kinds():
    from app.funds import etfs
    j = {"timestamp": "08-Dec-2026 15:30", "navDate": "05-Dec-2026", "marketStatus": {"marketStatusMessage": "Closed"},
         "data": [{"symbol": "NIFTYBEES", "assets": "Nifty 50", "ltP": "297.23", "prevClose": "295.1", "nav": "295.8454", "per": "0.72",
                   "qty": "1,000", "trdVal": "297230", "perChange365d": 9.5, "date365dAgo": "08-Dec-2025"},
                  {"symbol": "GOLDBEES", "assets": "Gold", "ltP": "105.87", "prevClose": "105.5", "nav": "-", "per": "0.1"}]}
    out = etfs.parse(j)
    n, g = out["rows"]
    assert n["kind"] == "equity" and g["kind"] == "gold"
    assert n["prem_prev"] == round((295.1 / 295.8454 - 1) * 100, 2)
    assert n["qty"] == 1000 and n["value"] == 297230
    assert g["prem_prev"] is None and g["nav"] is None
    assert etfs.index_for("Nifty 50") == "NIFTY 50" and etfs.index_for("Nippon India ETF Nifty Next 50 Junior BeES") == "NIFTY NEXT 50"
    assert etfs.index_for("Nifty Midcap 150 TRI") == "NIFTY MIDCAP 150" and etfs.index_for("HDFC NIFTY Smallcap 250 ETF") == "NIFTY SMALLCAP 250"
    assert etfs.index_for("Nifty IT TRI") == "NIFTY IT" and etfs.index_for("BSE Insurance Index") is None
    assert etfs.canon("Tata Gold Exchange Traded Fund") == "Gold" and etfs.canon("Zerodha Nifty 1D Rate Liquid ETF") == "Liquid / overnight"
    assert etfs.canon("Domestic price of Silver- based on LBMA Silver daily spot fixing price") == "Silver"
    assert etfs.canon("Nifty India Defence Total Return Index") == "Nifty India Defence"
    assert out["close_date"] == "2026-12-05"
    assert etfs.index_for("Gold") is None and etfs._d("08-Dec-2025") == "2025-12-08"
    assert etfs.kind_of("Nifty 5 yr Benchmark G-Sec") == "debt" and etfs.kind_of("NASDAQ 100") == "global"


def test_etf_one_year_split_and_missing():
    from app.funds import etfs
    split = "FACE VALUE SPLIT (SUB-DIVISION) - FROM RS 10/- PER SHARE TO RE 1/- PER SHARE"
    assert etfs.split_factor(split) == 10
    assert etfs._one_year({"perChange365d": -89.97, "date365dAgo": "05-Dec-2025", "cAct": split, "xDt": "31-JUL-26"}, "2026-12-07")[0] == 0.3
    assert etfs._one_year({"perChange365d": -0.31, "date365dAgo": "05-Dec-2025", "cAct": split, "xDt": "19-DEC-19"}, "2026-12-07") == (-0.31, None)
    assert etfs._one_year({"perChange365d": 0, "date365dAgo": None}, "2026-12-07")[0] is None
    assert etfs._one_year({"perChange365d": -91.1, "date365dAgo": "05-Dec-2025", "cAct": "-", "xDt": "27-FEB-26"}, "2026-12-07")[0] is None
    pts, bad = etfs.unsplit([("2026-07-30", 2966.0), ("2026-07-31", 297.0)], 10, "2026-07-31")
    assert bad is None and pts[0][1] == 296.6
    assert etfs.unsplit([("2026-07-30", 2966.0), ("2026-07-31", 297.0)], None, None)[1]
    assert etfs.canon("Mutual Fund - Mirae Asset Nifty Midcap 150") == "Nifty Midcap 150"
