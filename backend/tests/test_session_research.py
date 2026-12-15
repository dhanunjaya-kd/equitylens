"""Offline tests. No application database, model or quote provider is used."""
import unittest
from datetime import datetime, timedelta
from app import session_research as desk


def at(minutes):
    return datetime(2026, 12, 14, 9, 15, tzinfo=desk.IST) + timedelta(minutes=minutes)


class SessionResearchTests(unittest.TestCase):
    def setUp(self):
        self.bars = [dict(t=int(at(i*5).timestamp()), o=100, h=110, l=90, c=101) for i in range(6)]
        self.bars[3].update(c=80, l=78)
        self.d = dict(day="2026-12-14", built="2026-12-14 08:45", label="Gap-up likely", score=45,
                      day_map={"levels": {"prev_close": 99}}, factors=[])

    def test_no_future_bars(self):
        self.assertEqual(desk.opening(self.bars, at(14), 99)["bars"], [101, 101])

    def test_range_needs_next_bar(self):
        self.assertNotIn("high", desk.opening(self.bars[:3], at(19), 99))
        self.assertEqual(desk.opening(self.bars, at(15), 99)["high"], 110)

    def test_midday_reversal(self):
        r = desk.opening(self.bars, at(20), 99)
        self.assertEqual(r["state"], "Below opening range")
        self.assertLess(r["move"], 0)
        self.assertGreater(r["gap"], 0)

    def test_missing_middle(self):
        del self.bars[2]
        self.assertEqual(desk.opening(self.bars, at(26), 99)["state"], "Delayed or incomplete feed")

    def test_other_day(self):
        self.assertFalse(desk.opening(self.bars, at(1460), 99)["bars"])

    def test_no_saved_open(self):
        self.assertIsNone(desk.describe(self.d, at(20), self.bars)["forecast"])

    def test_no_backfill(self):
        old = desk.describe(self.d, at(-30), self.bars)
        new = desk.describe(dict(self.d, score=-82), at(20), self.bars, old)
        self.assertEqual(new["forecast"]["score"], 45)
        self.assertEqual(old["opening"]["bars"], [])

    def test_agent_rejects_invention(self):
        s = desk.describe(self.d, at(-30))
        for output in ('["F99"]', '["R1","R1"]', 'invented numbers', '{"answer":"42"}'):
            r = desk.choose(s, "range", lambda *a, **kw: output)
            self.assertTrue(r["mode"].startswith("Local"))
            self.assertEqual(r["ids"], ["R1"])

    def test_agent_accepts_reference(self):
        s = desk.describe(self.d, at(-30))
        self.assertEqual(desk.choose(s,"range",lambda *a,**kw:'["R1"]')["mode"],"AI selection")
        with self.assertRaises(ValueError):
            desk.choose(s,"something else",None)
