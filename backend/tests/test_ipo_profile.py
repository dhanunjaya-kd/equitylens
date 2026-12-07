"""IPO table profiles and terminal side-panel studies (offline):  python tests/test_ipo_profile.py"""
import json
import math
import os
import sys
import tempfile
from pathlib import Path

os.environ["EQL_DEMO"] = "1"
os.environ.setdefault("EQL_DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import ipo_profile as P  # noqa: E402
from app import parser  # noqa: E402
from app import store  # noqa: E402
from app import term_studies as S  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def test_mix_from_segment_shares():
    m = P.business_mix("Business Segments [1] i) Pumps (60% in FY25): pumps. ii) Valves (40% in FY25): valves.")
    assert m["ok"] and [(x["name"], x["pct"]) for x in m["mix"]["items"]] == [("Pumps", 60.0), ("Valves", 40.0)]
    assert m["mix"]["period"] == "FY25" and m["mix"]["not_split"] == 0


def test_mix_from_revenue_line():
    m = P.business_mix("Revenue Mix (FY25): Auto Components 72%, Aftermarket 18%, Exports 10%. Capex Rs 300 Cr.")
    assert m["ok"] and [x["pct"] for x in m["mix"]["items"]] == [72.0, 18.0, 10.0] and m["mix"]["period"] == "FY25"


def test_mix_leaves_out_what_is_not_a_split():
    assert not P.business_mix("Revenue grew 25% YoY in FY25. Market share of 30%. EBITDA margin 18%.")["ok"]
    assert not P.business_mix("")["ok"]
    over = P.business_mix("Segments i) Retail (70% in FY25) ii) Wholesale (60% in FY25)")
    assert not over["ok"] and "add up" in over["why"]


def test_mix_keeps_one_period_and_shows_the_rest_as_not_split():
    m = P.business_mix("Segments i) A Business (70% in FY24) ii) B Business (65% in FY25) iii) C Biz (25% in FY25)")
    assert m["ok"] and m["mix"]["period"] == "FY25" and m["mix"]["not_split"] == 10.0


def test_fixture_company_page():
    c = parser.parse_company((FIX / "testco.html").read_text(encoding="utf-8"), "TESTCO")
    m = P.business_mix(c["key_points"])
    assert m["ok"] and m["mix"]["items"][0] == {"name": "Pumps", "pct": 60.0} and m["mix"]["not_split"] == 40.0
    assert P.first_sentences(c["about"]).startswith("Test Industries makes industrial pumps")
    cls = P.classification("TESTCO", c["sector_path"])
    assert cls["sector"] == "Capital Goods" and cls["industry"] == "Industrial Products"


def test_announcements_newest_first():
    rows = P.parse_announcements(json.dumps([
        {"symbol": "ABC", "desc": "Investor Presentation", "an_dt": "13-Nov-2026 18:01:02", "attchmntText": "ABC has submitted a presentation. More.", "attchmntFile": "https://x/a.pdf"},
        {"symbol": "ABC", "desc": "Trading Window", "an_dt": "02-Oct-2026 10:00:00", "attchmntText": "Closed."},
        {"symbol": "ABC", "desc": "", "an_dt": "bad date", "attchmntText": "skip"},
    ]))
    assert [r["subject"] for r in rows] == ["Investor Presentation", "Trading Window"]
    assert rows[0]["date"] == "2026-11-13" and rows[0]["text"] == "ABC has submitted a presentation."


def test_issue_rows_read_the_rhp():
    from app import ipo, ipo_rhp
    store.init()
    store.put_company("IPO::FILE::v2::issue::NEWCO", {"filing": {"subject": "Red Herring Prospectus", "url": "https://x"}, "filing_why": None})
    real_detail, real_fetch = ipo.detail, ipo_rhp.fetch
    try:
        ipo.detail = lambda sym, series="EQ", refresh=False: {"ok": True, "docs": [{"title": "Red Herring Prospectus", "url": "https://x/RHP_NEWCO.zip"}],
                                                              "facts": [{"k": "Issue Period", "v": "04-Dec-2026 to 08-Dec-2026"}]}
        ipo_rhp.fetch = lambda url: (FIX / "ipo" / "RHP_TESTIPO.zip").read_bytes()
        got = P.build("NEWCO", "issue")
        assert got["about"].startswith("We are a manufacturer of precision steel castings") and got["src"] == "RHP"
        assert got["filing"]["subject"] == "Red Herring Prospectus" and got["listing"] == "2026-12-11"
        assert got["lockins_expected"][0]["date"] == "2027-01-08"            # anchor 50%: 30 days from allotment 9 Dec
        ipo.detail = lambda sym, series="EQ", refresh=False: {"ok": True, "docs": [], "facts": []}
        got = P.build("NORHP", "issue")
        assert got["about"] is None and "no RHP" in got["about_why"] and got["lockins_expected"] == []
    finally:
        ipo.detail, ipo_rhp.fetch = real_detail, real_fetch


def test_studies_on_daily_candles():
    bars, t = [], 1_700_000_000
    for i in range(300):
        c = 100 + 10 * math.sin(i / 9) + i * 0.05
        bars.append({"t": t + i * 86400, "o": c - 0.4, "h": c + 1.2, "l": c - 1.3, "c": c, "v": 1000 + i})
    bars[250] = {**bars[250], "o": bars[249]["h"] * 1.03, "h": bars[249]["h"] * 1.05, "l": bars[249]["h"] * 1.02, "c": bars[249]["h"] * 1.04}
    S.terminal.candles = lambda sym, frame: {"bars": bars, "offset": 19800}
    d = S.studies("ABC")
    assert d["ok"] and d["bars"] == 300 and isinstance(d["candles"], list) and isinstance(d["patterns"], list)
    assert all("rule" in c for c in d["candles"])
    short = S.terminal.candles = lambda sym, frame: {"bars": bars[:20], "offset": 0}
    assert short and not S.studies("ABC")["ok"]


def test_events_from_saved_calendar():
    store.init()
    store.put_company("CAL::IN::2026-12-10", {"rows": [{"symbol": "ABC", "date": "2026-12-10", "type": "Results", "purpose": "Financial Results"},
                                                       {"symbol": "XYZ", "date": "2026-12-10", "type": "Results"}]})
    store.put_company("CAL::IN::2026-11-01", {"rows": [{"symbol": "ABC", "date": "2026-11-01", "type": "Dividend", "purpose": "Dividend"}]})
    e = S.events("ABC", today="2026-12-05")
    assert [r["type"] for r in e["upcoming"]] == ["Results"] and [r["type"] for r in e["past"]] == ["Dividend"]


# ------------------------------------------------------------------ issues not listed yet: read from the RHP
from datetime import date  # noqa: E402
from app import ipo_rhp as R  # noqa: E402

NEW_FORM = """SUMMARY OF THE OFFER DOCUMENT ........ 18
1. Summary of the primary business ....... 18
SECTION II
1. Summary of the primary business
a. Business Overview - Products and Services
We are one of India's leading makers of power transformers (Source: CRISIL Report). We design and build
transformers up to 220 kV for utilities and industry.
b. Industries served and typical customers
We serve the power transmission and distribution industry in India. Our customers are state utilities.
c. Segment Reporting and Revenue Contribution
Our Company operates in a single segment, transformers.
d. Key Geographies Served
"""
OLD_FORM = """Primary business of our Company
Our Company is engaged in the manufacture of light-weight gold jewellery sold to wholesalers across eight states in India.
Summary of the industry in which our Company operates
The Indian gems and jewellery market was valued at a large size in Fiscal 2026. It is growing.
"""


def test_rhp_about_skips_contents_and_source_notes():
    a = R.about(R.clean(NEW_FORM))
    assert a and a.startswith("We are one of India's leading makers of power transformers") and "CRISIL" not in a
    assert "....." not in a
    assert R.industry(R.clean(NEW_FORM)) is None              # no industry report title: no guess


def test_rhp_older_headings():
    t = R.clean(OLD_FORM)
    assert R.about(t).startswith("Our Company is engaged in the manufacture of light-weight gold jewellery")
    assert R.industry(t) is None


def test_rhp_industry_is_a_short_name_from_the_report_title():
    for raw, want in [('derived from the report titled "Assessment of the Medical Devices Industry in India" dated November 2026', "Medical Devices"),
                      ("from the report titled \u201cIndustry Report on Indian Power Transformers Market\u201d dated", "Power Transformers"),
                      ('report titled "Strategic Assessment of Precision Forgings and Castings Market in India and Global Markets" (the "F&S Report")', "Precision Forgings and Castings"),
                      ('report titled "Online Travel Industry in India" prepared by', "Online Travel")]:
        assert R.industry(R.clean(raw)) == want, (R.industry(R.clean(raw)), want)
    # the disclaimer sentence that leaked in before is not an industry
    assert R.industry("information relating to the industry in which our Company operates, contained in this Red Herring Prospectus is derived") is None


def test_rhp_headings_split_over_lines():
    t = R.clean("Summary of the\nprimary\nbusiness\na. Business Overview - Products and Services\nWe make orthopaedic implants and surgical instruments for hospitals in India and 30 other countries. We run two plants.\nb. Industries served\n")
    assert R.about(t).startswith("We make orthopaedic implants")


def test_rhp_single_segment_is_not_a_split():
    m = R.mix(R.clean(NEW_FORM))
    assert m["mix"] is None and m["why"]
    assert R.mix("nothing here")["mix"] is None


def test_rhp_mix_table_needs_rows_that_add_up():
    sec = "Particulars Fiscal 2026\nA products 500.00 70.00% 400 60%\nB products 210.00 29.40% 300 40%\nTotal 710 100%\n"
    m = R.mix_rows(sec)
    assert [(i["name"], i["pct"]) for i in m["items"]] == [("A products", 70.0), ("B products", 29.4)]
    assert m["period"] == "Fiscal 2026" and m["not_split"] == 0.6
    assert R.mix_rows("A products 500 70%\nB products 300 50%\n") is None          # 120%: not one column
    assert R.mix_rows("A products 500 99%\n") is None                              # one row is not a split


def test_rhp_timetable_checked_against_close():
    t = ("Finalisation of Basis of Allotment with the Designated Stock Exchange On or about Wednesday, December 9, 2026\\n"
         "Commencement of trading of the Equity Shares on the Stock Exchanges On or about Friday, December 11, 2026")
    tt = R.timetable(t, date(2026, 12, 8))
    assert tt == {"allotment": "2026-12-09", "listing": "2026-12-11"}
    assert R.timetable(t, date(2026, 10, 1)) == {"allotment": None, "listing": None}     # too far from the close
    assert R.timetable(t, None) == {"allotment": None, "listing": None}
    assert R.timetable("Commencement of trading on 11 December 2026", date(2026, 12, 8))["listing"] == "2026-12-11"


def test_rhp_pdf_in_nse_zip_end_to_end():
    data = (FIX / "ipo" / "RHP_TESTIPO.zip").read_bytes()
    pdf = R.pdf_from_zip(data)
    assert pdf and pdf[:4] == b"%PDF" and R.pdf_from_zip(b"not a zip") is None
    out = R.read(R.pdf_text(pdf), date(2026, 12, 8))
    assert out["about"].startswith("We are a manufacturer of precision steel castings for pumps and valves.") or \
        out["about"].startswith("We are a manufacturer of precision steel castings")
    assert "Source" not in out["about"]
    assert out["rhp_industry"] is None
    assert [(i["name"], i["pct"]) for i in out["mix"]["items"]] == [("Pump castings", 62.5), ("Valve castings", 33.75), ("Others", 3.75)]
    assert out["mix"]["period"].startswith("Three months ended June 30, 2026")
    assert out["allotment"] == "2026-12-09" and out["listing"] == "2026-12-11"


def test_rhp_missing_says_why():
    p = R.profile(None, None)
    assert p["about"] is None and "no RHP" in p["about_why"] and p["rhp"] is None


def test_issue_filing_skips_bidding_parameters():
    docs = [{"title": "Red Herring Prospectus", "url": "u1"}, {"title": "Security Parameters (Pre Anchor)", "url": "u2"},
            {"title": "Sample Application Forms", "url": "u3"}]
    keep = [x for x in docs if not P.NOT_A_FILING.search(x["title"])]
    assert [x["title"] for x in keep] == ["Red Herring Prospectus"]
    assert P._issue_close({"facts": [{"k": "Issue Period", "v": "01-Dec-2026 to 03-Dec-2026"}]}) == date(2026, 12, 3)


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("PASS", k)
