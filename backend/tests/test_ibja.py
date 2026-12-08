"""IBJA page parsing (offline)."""
from app import store
from app.funds import ibja

PAGE = """<span id="lblGold999_AM">1,30,512</span><span id="lblGold999_PM">1,30,890</span>
<span id="lblSilver999_AM">1,84,200</span><span id="lblSilver999_PM"></span>
<div id="tab-am"><table><tr><td>05/12/2026</td><td>1,29,000</td><td>1,28,480</td><td>1,18,160</td><td>96,750</td>
<td>75,465</td><td>1,80,100</td><td>45,000</td></tr></table></div>
<div id="tab-pm"><table><tr><td>05/12/2026</td><td>1,29,400</td><td>1,28,880</td><td>1,18,530</td><td>97,050</td>
<td>75,700</td><td>1,81,000</td><td>45,100</td></tr></table></div>"""


def test_parse_reads_today_and_history_without_inventing():
    d = ibja.parse(PAGE)
    assert d["now"]["gold999"] == {"AM": 130512.0, "PM": 130890.0}
    assert d["now"]["silver999"] == {"AM": 184200.0}                     # blank PM stays missing
    assert d["hist"]["2026-12-05"]["AM"]["gold999"] == 129000.0
    assert d["hist"]["2026-12-05"]["PM"]["silver999"] == 181000.0


def test_parse_of_an_empty_page_is_empty():
    assert ibja.parse("<html></html>") == {"now": {}, "hist": {}}


def test_card_uses_saved_rates_offline():
    store.put_company(ibja.KEY, dict(ibja.parse(PAGE), read="2026-12-07 13:00"))
    c = ibja.card("gold", "2026-12-07")
    assert c and c["price"] == 130890.0 and c["unit"]


def test_saved_days_are_kept_when_the_page_moves_on(monkeypatch):
    store.put_company(ibja.KEY, {"now": {}, "hist": {"2026-11-20": {"PM": {"gold999": 120000.0}}}, "read": "x"})
    monkeypatch.setattr(ibja.config, "DEMO", False)

    class R:
        text = PAGE
        def raise_for_status(self): pass
    monkeypatch.setattr(ibja.requests, "get", lambda *a, **k: R())
    d = ibja.rates(force=True)
    assert "2026-11-20" in d["hist"] and "2026-12-05" in d["hist"]
