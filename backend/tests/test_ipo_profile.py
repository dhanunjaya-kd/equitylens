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


def test_issue_rows_say_why_no_profile():
    store.init()
    store.put_company("IPO::FILE::v1::issue::NEWCO", {"filing": {"subject": "Red Herring Prospectus", "url": "https://x"}, "filing_why": None})
    got = P.build("NEWCO", "issue")
    assert got["about"] is None and "not listed yet" in got["about_why"] and got["filing"]["subject"] == "Red Herring Prospectus"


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


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("PASS", k)
