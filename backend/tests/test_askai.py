"""Ask AI (the assistant on every page), network-free:  python tests/test_askai.py"""
import datetime as dt
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("EQL_DATA_DIR", tempfile.mkdtemp())
os.environ["EQL_DEMO"] = "1"
os.environ["EQL_AI_PROVIDER"] = "demo"        # a personal backend/.env (provider=claude) must not reach the tests
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import ai, askai, store  # noqa: E402

store.init()
TODAY = dt.date(2026, 12, 12)


def bars(closes, start=dt.date(2024, 1, 1)):
    out, d = [], start
    for c in closes:
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        out.append({"t": d.isoformat(), "o": c, "h": c * 1.01, "l": c * 0.99, "c": c, "v": 1})
        d += dt.timedelta(days=1)
    return out


class Resp:
    def __init__(self, data, status=200):
        self._d, self.status_code, self.text = data, status, str(data)

    def json(self):
        return self._d


class Http:
    def __init__(self, data):
        self.data, self.calls = data, []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        return Resp(self.data)


def test_periods():
    p = lambda t: askai.period(t, TODAY)
    assert p("TCS in 2024")[:2] == (dt.date(2024, 1, 1), dt.date(2024, 12, 31))
    assert p("RELIANCE 2020 to 2024")[2] == "2020 to 2024"
    assert p("INFY 2010 to 2026")[0] == dt.date(2017, 1, 1)                 # at most 10 years
    assert p("NIFTY this year")[:2] == (dt.date(2026, 1, 1), TODAY)
    assert p("last year")[:2] == (dt.date(2025, 1, 1), dt.date(2025, 12, 31))
    assert p("last 3 years")[2] == "last 3 years"
    assert p("last month")[2] == "November 2026"
    assert p("why did it fall")[2] == "last 12 months"


def test_stats_return_drawdown_recovery():
    s = askai.stats(bars([100, 110, 120, 105, 90, 100, 121, 130, 125]))
    assert s["return_pct"] == 25.0 and s["max_drawdown_pct"] == -25.0
    assert s["drawdown_peak_close"] == 120 and s["drawdown_trough_close"] == 90 and s["drawdown_recovered_on"]
    assert s["biggest_up_days"][0]["change_pct"] == 21.0 and s["biggest_down_days"][0]["change_pct"] == -14.29
    try:
        askai.stats(bars([100]))
        raise AssertionError("one day is not a history")
    except ValueError:
        pass


def test_plan_picks_the_right_data():
    p = askai.plan("How much did TESTCO return in 2024 and why?")
    assert p["symbol"] == "TESTCO" and p["history"] and p["report"] and askai.wants_web("How much did TESTCO return in 2024 and why?", p)
    p = askai.plan("Why did nifty fall last month?")
    assert p["index"][0] == "^NSEI" and p["history"] and p["market"] == "IN"
    p = askai.plan("S&P 500 yearly returns, last 5 years")
    assert p["index"][0] == "^GSPC" and p["market"] == "US"
    assert askai.plan("Top gainers and losers today and why")["kinds"][0] == "movers"
    assert "fiidii" in askai.plan("FII DII flows this week")["kinds"]
    assert askai.plan("Is it cheap vs history?", "IN", "stock", "TESTBANK")["symbol"] == "TESTBANK"
    assert askai.plan("Explain P/E simply")["kinds"] == [] and not askai.plan("Explain P/E simply")["symbol"]
    p = askai.plan("How is my portfolio doing?")
    assert "portfolio" in p["kinds"] and not askai.wants_web("How is my portfolio doing?", p)


def test_stock_found_by_the_first_word_of_its_name():
    import time
    saved = dict(askai._mem)
    askai._mem.clear()
    askai._mem["in"] = (time.time(), {"KPITTECH": "KPIT Technologies Ltd", "TATAMOTORS": "Tata Motors Ltd",
                                      "TATASTEEL": "Tata Steel Ltd", "SBIN": "State Bank of India"})
    askai._mem["us"] = (time.time(), {})
    try:
        assert askai.find_stock("what about KPIT") == "KPITTECH"
        assert askai.find_stock("whjat about kpit?") == "KPITTECH"
        assert askai.find_stock("how is tata doing") == ""             # two Tata companies: ask, don't guess
        assert askai.find_stock("tata motors results") == "TATAMOTORS"
        assert askai.find_stock("what about the state of the market") == ""
    finally:
        askai._mem.clear()
        askai._mem.update(saved)


def test_equitylens_features_are_routed_to_their_own_pages():
    p = askai.plan("Show me the top picks")
    assert p["kinds"] == ["rankings"] and askai.links(p)[0]["route"] == "rankings"
    p = askai.plan("TESTCO vs TESTBANK — which is better?")
    assert p["compare"] and p["symbols"] == ["TESTCO", "TESTBANK"] and askai.links(p)[0]["route"] == "compare?s=TESTCO,TESTBANK"
    p = askai.plan("TESTCO price map levels")
    assert p["stock_kinds"] == ["pricemap"] and "stock/TESTCO/pricemap" in [l["route"] for l in askai.links(p)]
    p = askai.plan("TESTCO insider deals")
    assert p["stock_kinds"] == ["stockmoney"] and "smartmoney" not in p["kinds"]
    assert askai.plan("Results calendar this week")["kinds"] == ["calendar"]           # not the whole Dashboard
    assert askai.plan("Bulk and block deals today")["kinds"] == ["smartmoney"]
    assert askai.plan("Best flexi cap mutual fund")["kinds"] == ["funds"]
    p = askai.plan("Explain TESTCO forensic scores simply")
    assert p["full_report"] and "stock/TESTCO/forensics" in [l["route"] for l in askai.links(p, "Explain TESTCO forensic scores simply")]


def test_report_summary_uses_equitylens_names():
    from app import service
    s = askai.report_summary(service.build_report("TESTCO"))
    for k in ("verdict", "scores_0_100", "metrics", "fair_value", "forensics", "entry_decision", "outlook_by_years", "red_flags"):
        assert k in s
    assert s["company"] == "Test Industries Ltd"


def test_charts_only_from_price_data():
    item = {"title": "X", "source": "s", "unit": "₹", "series": [["2024-01-01", 100], ["2024-06-01", 90], ["2024-12-31", 110]],
            "data": {"name": "X", "period": "2024", "return_pct": 10, "max_drawdown_pct": -10, "drawdown_peak_date": "2024-01-01",
                     "drawdown_trough_date": "2024-06-01", "monthly_returns": [{"month": f"2024-{m:02d}", "return_pct": m - 6} for m in range(1, 13)],
                     "best_month": {"month": "2024-12", "return_pct": 6}, "worst_month": {"month": "2024-01", "return_pct": -5},
                     "yearly_returns": []}}
    out = askai.charts([item])
    assert [c["type"] for c in out] == ["line", "bars"] and out[0]["markers"][1]["label"] == "Trough -10%"
    assert askai.charts([{"title": "News", "source": "s", "data": {"items": []}}]) == []


def test_shrink_keeps_it_small():
    big = {"rows": [{"n": i, "spark": list(range(100)), "note": "x" * 1000} for i in range(200)]}
    out = askai.shrink(big)
    assert len(out["rows"]) == 12 and "spark" not in out["rows"][0] and len(out["rows"][0]["note"]) == 400


def test_demo_stream_end_to_end():
    evs = list(askai.stream_ask({"messages": [{"role": "user", "content": "How much did TESTCO return in 2024 and why?"}],
                                 "market": "IN", "page": "home"}))
    assert evs[0]["type"] == "status" and any(e["type"] == "delta" for e in evs)
    res = evs[-1]["result"]
    assert evs[-1]["type"] == "done" and "Evidence:" in res["text"]
    assert [c["type"] for c in res["charts"]][:2] == ["line", "bars"]
    assert any("price history" in e["title"] for e in res["evidence"])
    assert res["links"][0]["route"] == "stock/TESTCO"


def test_no_question_is_an_error():
    try:
        list(askai.stream_ask({"messages": []}))
        raise AssertionError("should fail")
    except ai.AIError:
        pass


def test_web_search_claude_gemini_openai():
    s = ai.load_settings() | {"anthropic_api_key": "k", "gemini_api_key": "k", "openai_api_key": "k"}
    msgs = [{"role": "user", "content": "why"}]
    h = Http({"content": [{"type": "web_search_tool_result", "content": [{"type": "web_search_result", "url": "https://a.example/x", "title": "A"}]},
                          {"type": "text", "text": "Fell on results."}]})
    r = askai.web_answer("sys", msgs, s | {"provider": "claude"}, h)
    assert r["text"] == "Fell on results." and r["sources"] == [{"title": "A", "url": "https://a.example/x"}]
    assert h.calls[0][1]["json"]["tools"][0]["type"].startswith("web_search")
    h = Http({"candidates": [{"content": {"parts": [{"text": "G"}]}, "groundingMetadata": {"groundingChunks": [{"web": {"uri": "https://g.example", "title": "G"}}]}}]})
    assert askai.web_answer("sys", msgs, s | {"provider": "gemini"}, h)["sources"][0]["url"] == "https://g.example"
    assert h.calls[0][1]["json"]["tools"] == [{"google_search": {}}]
    h = Http({"output": [{"type": "message", "content": [{"type": "output_text", "text": "O", "annotations": [{"type": "url_citation", "url": "https://o.example", "title": "O"}]}]}]})
    assert askai.web_answer("sys", msgs, s | {"provider": "openai"}, h)["text"] == "O"
    try:                                                     # an answer that read no pages is not a web answer
        askai.web_answer("sys", msgs, s | {"provider": "claude"}, Http({"content": [{"type": "text", "text": "made up"}]}))
        raise AssertionError("should fail")
    except ai.AIError:
        pass


def test_web_failure_falls_back_to_equitylens_data():
    saved = (askai.web_answer, ai.stream_complete, ai.load_settings)
    askai.web_answer = lambda *a, **k: (_ for _ in ()).throw(ai.AIError("no pages"))
    ai.stream_complete = lambda system, msgs, **k: iter(["TESTCO ", "rose. ", "Evidence: EquityLens daily prices"])
    ai.load_settings = lambda: dict(saved[2](), provider="claude", anthropic_api_key="k")
    try:
        evs = list(askai.stream_ask({"messages": [{"role": "user", "content": "Why did TESTCO rise in 2024?"}]}))
    finally:
        askai.web_answer, ai.stream_complete, ai.load_settings = saved
    res = evs[-1]["result"]
    assert res["text"].startswith("TESTCO rose") and res["web"] is False
    assert any(w.startswith("web search") for w in res["warnings"])


def test_page_script_and_styles_are_served():
    js, css = askai.ui_js(), askai.ui_css()                  # the routes index.html loads (/askai.js, /askai.css)
    assert js.media_type == "application/javascript" and "EQLAskAI" in Path(js.path).read_text(encoding="utf-8")
    assert css.media_type == "text/css" and "#eql-askai" in Path(css.path).read_text(encoding="utf-8")



def test_knowledge_base_routing_boundaries():
    from app import askai_knowledge as kb
    assert len(kb.ENTRIES) >= 50 and len(kb.SCREENS) >= 20
    hit = lambda q: (askai.knowledge_entry(q, askai.plan(q, "IN", "home", "")) or {}).get("id")
    assert hit("What does Piotroski mean?") == "piotroski"
    assert hit("Explain P/E vs PEG simply") == "peg"
    assert hit("What is a good ROCE?") == "roce"
    assert hit("How do I use the EquityLens screener?") == "screen-screener"
    assert hit("How does EquityLens score a stock?") == "scores"
    # live / stock-specific questions are never hijacked
    assert hit("What does Piotroski mean for TCS?") is None
    assert hit("Is INFY cheap?") is None
    assert hit("Explain TESTCO forensic scores simply") is None
    assert hit("Why did NIFTY fall today?") is None
    assert hit("Best flexi cap mutual fund") is None
    assert hit("Show me today's Top Picks") is None
    assert hit("How is my portfolio doing?") is None


def test_knowledge_answer_zero_credits_even_on_stock_page():
    evs = list(askai.stream_ask({"messages": [{"role": "user", "content": "What does Piotroski mean?"}],
                                 "context": {"page": "stock", "symbol": "TESTCO", "market": "IN"}}))
    res = evs[-1]["result"]
    assert res["provider"] == "knowledge" and res["answered_by"] == "Knowledge base · 0 credits"
    assert res["cards"][0]["type"] == "knowledge" and res["cards"][0]["label"] == "Knowledge base · 0 credits"
    assert "Evidence:" in res["text"] and res["context"]["symbol"] == "TESTCO"


def test_explain_this_screen_and_cleared_context():
    evs = list(askai.stream_ask({"messages": [{"role": "user", "content": "Explain this screen"}],
                                 "explain": "screen",
                                 "context": {"page": "rankings", "symbol": "", "market": "IN", "holdings": ["secret"]}}))
    res = evs[-1]["result"]
    assert res["knowledge"] == "screen-rankings" and "holdings" not in res["context"]
    assert askai.parse_context({"context": None, "page": "stock", "symbol": "TCS"}) == \
        {"page": "", "symbol": "", "market": "IN", "cleared": True}
    assert askai.parse_context({"page": "stock", "symbol": "TCS", "market": "US"})["symbol"] == "TCS"  # legacy fields


def test_visual_cards_from_tool_data_only():
    from app import service
    summary = askai.report_summary(service.build_report("TESTCO"))
    card = askai.cards([{"kind": "stock", "title": "x", "source": "s", "symbol": "TESTCO", "data": summary}])[0]
    assert card["type"] == "stock" and card["verdict"] and card["scores"][0] == {"label": "Overall", "value": 78.0}
    assert card["fair_value"]["mid"] and card["entry"] and card["horizons"] and card["forensics"]
    assert card["red_flags"] == 0 and "0 credits" in card["label"]
    hist = {"kind": "history", "title": "x", "source": "s", "unit": "₹", "series": [["2024-01-01", 100]],
            "data": {"name": "X", "period": "2024", "return_pct": 10, "max_drawdown_pct": -12,
                     "best_month": {"month": "2024-03", "return_pct": 8}, "worst_month": {"month": "2024-06", "return_pct": -7}}}
    assert askai.cards([hist])[0]["type"] == "history"
    picks = {"kind": "rankings", "title": "Top Picks", "source": "s",
             "data": {"stocks": [{"symbol": "AAA", "name": "A Ltd", "overall": 82, "business": 85, "valuation": 60,
                                  "fair_value_upside": 12.5, "verdict": "High quality"}]}}
    assert askai.cards([picks])[0]["rows"][0]["symbol"] == "AAA"
    compare = {"kind": "compare", "title": "Compare", "source": "s",
               "data": {"stocks": [summary, dict(summary, symbol="TESTBANK", company="Test Bank")]}}
    assert len(askai.cards([compare])[0]["stocks"]) == 2
    # missing fields -> no broken cards
    assert askai.cards([{"kind": "stock", "data": {}}, {"kind": "rankings", "data": {"stocks": [{}]}},
                        {"kind": "history", "data": {}}, {"nonsense": 1}, None]) == []


def test_demo_answer_includes_cards_and_answered_by():
    evs = list(askai.stream_ask({"messages": [{"role": "user", "content": "Is TESTCO cheap or expensive vs fair value?"}],
                                 "market": "IN", "page": "home"}))
    res = evs[-1]["result"]
    assert res["answered_by"] == "Demo (offline)" and any(c["type"] == "stock" for c in res["cards"])


def test_web_fallback_to_next_web_provider():
    s = ai.load_settings() | {"provider": "claude", "anthropic_api_key": "k", "gemini_api_key": "k", "openai_api_key": ""}
    calls = []

    class H:
        def post(self, url, **kw):
            calls.append(url)
            if "anthropic" in url:
                return Resp({"error": {"message": "quota"}}, 429)
            return Resp({"candidates": [{"content": {"parts": [{"text": "G"}]},
                                          "groundingMetadata": {"groundingChunks": [{"web": {"uri": "https://g.example", "title": "G"}}]}}]})
    r = askai.web_answer("sys", [{"role": "user", "content": "why"}], s, H())
    assert r["provider"] == "gemini" and r["label"].startswith("Gemini") and r["warnings"] and len(calls) == 2


def test_deep_mode_second_opinion_and_unavailable():
    saved = (ai.stream_complete, ai.complete_with_meta, ai.load_settings)
    s = ai.load_settings() | {"provider": "claude", "anthropic_api_key": "k", "gemini_api_key": "k",
                              "nvidia_api_key": "", "groq_api_key": "", "xai_api_key": ""}
    ai.load_settings = lambda: dict(s)
    ai.stream_complete = lambda system, msgs, **k: (k["meta"].update(provider="claude", label="Claude · m", warnings=[]),
                                                    iter(["Main answer. Evidence: EquityLens data"]))[1]
    ai.complete_with_meta = lambda system, msgs, **k: {"text": "Critique: check valuation.", "provider": k["provider"],
                                                       "label": "Gemini · m", "warnings": []}
    try:
        evs = list(askai.stream_ask({"messages": [{"role": "user", "content": "How is TESTCO looking?"}], "deep": True}))
        res = evs[-1]["result"]
        assert res["deep"]["available"] and res["deep"]["provider"] == "gemini"
        assert "Deep check — Gemini" in res["text"] and res["answered_by"].startswith("Claude")
        ai.load_settings = lambda: dict(s, gemini_api_key="")
        evs = list(askai.stream_ask({"messages": [{"role": "user", "content": "How is TESTCO looking?"}], "deep": True}))
        res = evs[-1]["result"]
        assert not res["deep"]["available"] and "Deep check unavailable" in res["text"]
        assert any("no second" in w for w in res["warnings"])
    finally:
        ai.stream_complete, ai.complete_with_meta, ai.load_settings = saved

if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("PASS", k)
