"""Pure checkpoints and isolated SQLite tests. Never use a real portfolio or model key."""
import sqlite3
import unittest
from datetime import datetime,timedelta
from unittest.mock import patch
from app import intraday as m, session_research as desk


def now(i):
    return datetime(2026,12,14,9,15,tzinfo=m.IST)+timedelta(minutes=i)


def frame():
    return dict(open=100, high=103, low=96, bars=[100,101,102,103,104,105], state="Above opening range")


class Intraday(unittest.TestCase):
    def test_late_launch_replay(self):
        view = frame()
        view["bars"] += list(range(106, 119))
        s = dict(stage="After open", opening=view, day="2026-12-14", asof=now(98).isoformat())
        with patch.object(m, "_insert", side_effect=AssertionError):
            results = m.replay(s)
        self.assertEqual([c["at"] for c in results], ["09:45","10:00","10:15","10:30","10:45"])
        self.assertEqual(results[0]["price"], 105)
        self.assertEqual(results[-1]["status"], "Pending")
        self.assertEqual(results[-2]["status"], "Correct")
        early = m.replay(dict(s, asof=now(31).isoformat()))
        self.assertEqual(len(early), 1)
        self.assertEqual(early[0]["status"], "Pending")
        self.assertEqual(m.replay(dict(s, stage="Preview")), [])

    def test_direction(self):
        f=frame()
        self.assertEqual(m.assess(f,now(31))["direction"],"up")
        f["bars"][-1]=95
        self.assertEqual(m.assess(f,now(31))["direction"],"down")

    def test_boundary_and_disagreement(self):
        f=frame()
        f["bars"][-1]=103
        self.assertEqual(m.assess(f,now(31))["direction"],"skip")
        f["bars"][-1]=105
        f["bars"].extend([110,112,104])
        self.assertIn("disagree",m.assess(f,now(46))["reason"])

    def test_sample_and_horizon(self):
        f=frame()
        c=m.assess(f,now(31))
        self.assertEqual((c['at'],c['start'],c['end']),("09:45","09:50","10:05"))
        f["bars"].extend([110,109,108])
        self.assertEqual(m.grade(c,f)["status"],"Pending")
        f["bars"].append(107)
        self.assertEqual(m.grade(c,f)["status"],"Incorrect")
        f["bars"][-1]=110
        self.assertEqual(m.grade(c,f)["status"],"Flat")

    def test_same_quarter_hour_different_prices(self):
        f=frame()
        c=m.assess(f,now(31))
        f["bars"].extend([80,60])
        self.assertEqual(c,m.assess(f,now(41)))

    def test_no_early_or_late_calls(self):
        self.assertEqual(len(m.CHECKS),22)
        for t in [-1,0,15,29,360,375,430]:
            self.assertEqual(m.assess(frame(),now(t))["direction"],"skip")
        f=frame()
        f["bars"].extend(range(106,169))
        self.assertEqual(m.assess(f,now(346))["end"],"15:20")

    def test_delayed(self):
        f=frame()
        f["state"]="Delayed or incomplete feed"
        self.assertEqual(m.assess(f,now(31))["direction"],"skip")
        self.assertEqual(m.assess(frame(),now(46))["direction"],"skip")

    def test_no_forecast_from_opening_evidence(self):
        s={"facts":[{"id":"M1"},{"id":"D1"},{"id":"D2"},{"id":"D3"}]}
        reply=desk.choose(s,"intraday",lambda *a,**kw:'["D1","M1"]')
        self.assertTrue(reply["mode"].startswith("Local"))
        self.assertEqual(reply["ids"],["D1","D2","D3"])
        self.assertEqual(desk.choose(s,"intraday",lambda *a,**kw:'["D1"]')["ids"],reply["ids"])

    def test_immutable_observation(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("create table company(symbol text primary key,fetched_at real,payload text)")
        with patch.object(m.store,'_conn',return_value=db):
            day="2026-12-14"
            f=frame()
            m.observe(now(35),f)
            self.assertEqual(m.ledger(day),[])
            m.observe(now(31),f)
            f['bars'][-1]=90
            m.observe(now(33),f)
            self.assertEqual(m.ledger(day)[0]['direction'],'up')
            self.assertEqual(m.ledger(day)[0]['status'],'Pending')
            f['bars'].extend([100,101,102,104])
            m.observe(now(51),f)
            f['bars'][-1]=60
            m.observe(now(55),f)
            self.assertEqual(m.ledger(day)[0]['status'],'Correct')
            self.assertEqual(m.latest_day(),day)
            self.assertEqual(m.ledger("2026-12-15"),[])

    def test_no_data_end_of_day(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("create table company(symbol text primary key,fetched_at real,payload text)")
        with patch.object(m.store,'_conn',return_value=db):
            m.observe(now(31),frame())
            m.observe(now(371),dict(bars=[]))
            self.assertEqual(m.ledger("2026-12-14")[0]['status'],'Missing')
