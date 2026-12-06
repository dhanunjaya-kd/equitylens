"""Order flow counting, the Upstox feed decoder and the levels (offline):  python tests/test_orderflow.py"""
import math
import os
import struct
import sys
import tempfile
from pathlib import Path

os.environ["EQL_DEMO"] = "1"
os.environ.setdefault("EQL_DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import orderflow as O  # noqa: E402
from app import term_studies as S  # noqa: E402


def test_quote_rule():
    assert O.side_of(101, 100, 101, None, None) == "buy"          # at the ask
    assert O.side_of(100, 100, 101, None, None) == "sell"         # at the bid
    assert O.side_of(100.7, 100, 101, None, None) == "buy"        # above the mid
    assert O.side_of(100.2, 100, 101, None, None) == "sell"
    assert O.side_of(100.5, 100, 101, 100.4, None) == "buy"       # at the mid: tick rule
    assert O.side_of(100.5, None, None, 100.5, "sell") == "sell"  # no quote, no move: as before


def test_updates_count_only_new_volume():
    O._sym.clear(); O._mem.clear(); O._dirty.clear()
    O._sym["K"] = {"symbol": "TEST"}
    assert O.on_update("K", 100.0, 1000, 99.95, 100.05, 60.0) is None          # first update: baseline only
    t = O.on_update("K", 100.05, 1300, 100.0, 100.1, 61.0)                     # traded at the ask that stood: buy 300
    assert t["qty"] == 300 and t["side"] == "buy"
    t = O.on_update("K", 100.0, 1350, 99.95, 100.05, 62.0)                     # at the bid that stood: sell 50
    assert t["qty"] == 50 and t["side"] == "sell"
    assert O.on_update("K", 100.0, 1350, 99.95, 100.05, 63.0) is None          # quote change only: no trade
    m = O._mem[("TEST", 60)]
    assert m["cells"][100.05] == [300.0, 0.0] and m["cells"][100.0] == [0.0, 50.0] and m["bar"][4] == 350
    O.flush()
    d = O.data("TEST", 1, 0, "1970-01-01")
    assert d["bars"][0]["buy"] == 300 and d["bars"][0]["sell"] == 50 and d["bars"][0]["delta"] == 250


def _vi(n):
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | 0x80]) if n else bytes([b])
        if not n:
            return out


def _ld(f, payload):
    return _vi(f << 3 | 2) + _vi(len(payload)) + payload


def _dbl(f, x):
    return _vi(f << 3 | 1) + struct.pack("<d", x)


def _int(f, x):
    return _vi(f << 3) + _vi(x)


def test_upstox_decoder():
    ltpc = _dbl(1, 2450.5) + _int(2, 1765000000123) + _int(3, 10) + _dbl(4, 2400.0)
    quote = _int(1, 500) + _dbl(2, 2450.4) + _int(3, 700) + _dbl(4, 2450.6)
    mff = _ld(1, ltpc) + _ld(2, _ld(1, quote) + _ld(1, _int(1, 1) + _dbl(2, 2450.3))) + _dbl(5, 2449.0) + _int(6, 123456)
    feed = _ld(2, _ld(1, mff))
    msg = _int(1, 1) + _ld(2, _ld(1, b"NSE_EQ|INE002A01018") + _ld(2, feed)) + _int(3, 1)
    rows = O.upstox_decode(msg)
    assert rows == [("NSE_EQ|INE002A01018", 2450.5, 1765000000123, 123456, 2450.4, 2450.6)]


def test_pivots_are_the_standard_formulas():
    p = S.pivots_of(110, 90, 100)
    assert p["P"] == 100 and p["R1"] == 110 and p["S1"] == 90 and p["R2"] == 120 and p["S2"] == 80
    assert p["R3"] == 130 and p["S3"] == 70 and p["BC"] == 100 and p["TC"] == 100


def test_zones_need_three_turns():
    bars = []
    for i in range(200):
        c = 100 + 10 * math.sin(i / 5)
        bars.append({"t": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", "o": c, "h": c + 1, "l": c - 1, "c": c})
    z = S.swing_zones(bars, 100)
    assert z and all(x["touches"] >= 3 for x in z) and all(x["visits"] >= x["held"] + x["broke"] for x in z)


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("PASS", k)
