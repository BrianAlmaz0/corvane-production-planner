import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from backend import runs
from backend.rolling import Event, Rolling, initial
from backend.scenarios import Scenario, solve
from backend.snapshot import load_snapshot

NOW = "2027-01-13 10:00"
END = "2027-01-13 16:00"


class RollingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_snapshot()
        cls.original = initial(solve(cls.data, Scenario()))

    def change(self, kind, state=None, now=NOW, **kwargs):
        event = Event(kind=kind, now=now, **kwargs)
        return Rolling(self.data, state or self.original, event).run(8)

    def outage(self, decision="hold", until=END):
        return self.change("breakdown", line="B1", until=until, decision=decision)

    def test_no_disruption_keeps_schedule(self):
        result = self.change("replan")["result"]
        self.assertEqual(result["changed"], [])
        self.assertEqual(result["metrics"], self.original["result"]["metrics"])

    def test_freeze_and_interruption(self):
        with self.assertRaisesRegex(ValueError, "Choose how"):
            self.outage("")
        state = self.outage()
        before = self.original["result"]["plan"]["operations"]
        after = state["result"]["plan"]["operations"]
        for op in before:
            if op["start"] < NOW and (op["line"] != "B1" or op["end"] <= NOW):
                self.assertTrue(any(op.items() <= t.items() for t in after))
        self.assertIn("4137/1", state["holds"])
        self.assertFalse(any(t["line"] == "B1" and t["start"] < END and NOW < t["end"] for t in after))
        self.assertTrue(
            any(t["order_id"] == 4137 and t["batch"] == 2 and t["stage"] == "inspect" for t in after)
        )
        self.assertEqual(
            next(o for o in state["result"]["shipping"] if o["order_id"] == 4137)["finish"], None
        )

    def test_recovery_and_review(self):
        state = self.outage()
        recovered = self.change("recovery", state, now="2027-01-13 10:05", line="B1")
        self.assertEqual(recovered["result"]["downtime"][-1]["end"], "2027-01-13 10:05")
        resumed = self.change(
            "review", recovered, now="2027-01-13 10:05", order=4137, batch=1, decision="resume"
        )
        coat = next(
            t
            for t in resumed["result"]["plan"]["operations"]
            if t["stage"] == "coat" and t["order_id"] == 4137 and t["batch"] == 1 and not t["record"]
        )
        self.assertEqual(coat["line"], "B1")
        self.assertEqual(coat["end"], "2027-01-13 14:10")
        with self.assertRaises(ValueError):
            self.change("replan", recovered, now=NOW)

    def test_expired_hold_and_reprep(self):
        state = self.outage("restart")
        self.assertIn("4137/1", state["holds"])
        repeat = self.change("review", state, order=4137, batch=1, decision="repeat")
        self.assertNotIn("4137/1", repeat["holds"])
        self.assertTrue(
            any(
                t["record"] == "Superseded by repeat preparation"
                for t in repeat["result"]["plan"]["operations"]
            )
        )

    def test_early_and_delayed(self):
        for kind, end in [("early", NOW), ("delay", "2027-01-13 10:50")]:
            result = self.change(kind, line="I1")["result"]
            self.assertTrue(
                any(
                    t["line"] == "I1" and t["start"] < NOW and t["end"] == end
                    for t in result["plan"]["operations"]
                )
            )
        with self.assertRaises(ValueError):
            self.change("delay", line="B1", minutes=960)

    def test_material_and_urgent(self):
        state = self.change("material", order=4110, until="2027-01-15 23:00")
        ops = state["result"]["plan"]["operations"]
        self.assertFalse(
            any(t["order_id"] == 4110 and t["stage"] == "prep" and t["start"] >= NOW for t in ops)
        )
        urgent = self.change("urgent", order=4110, until=NOW[:10])
        self.assertEqual(
            next(t for t in urgent["result"]["shipping"] if t["order_id"] == 4110)["due"], NOW[:10]
        )

    def test_staffing_limit(self):
        with self.assertRaisesRegex(ValueError, "running coats"):
            self.change("staff", maximum=1, until=END)
        state = self.change("staff", now="2027-01-11 06:00", maximum=0, until=END)
        self.assertFalse(
            any(t["stage"] == "coat" and t["start"] < END for t in state["result"]["plan"]["operations"])
        )

    def test_impossible_and_repeated(self):
        state = self.change("staff", now="2027-01-11 06:00", maximum=0, until="2027-01-15 22:00")
        self.assertEqual(state["result"]["metrics"]["completed"], 0)
        next_state = self.change("breakdown", state, line="I2", until=END)
        self.assertEqual(state["limits"], next_state["limits"])
        self.assertEqual(next_state["result"]["metrics"]["parts"], 0)

    def test_version_journal(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(runs, "DB", Path(folder) / "test.db"):
            one = runs.start(runs.Start(week="2027-01-11"))
            run = one["run"]
            revision = runs.Revision(
                version=1,
                event=Event(kind="breakdown", line="B1", now=NOW, until=END, decision="repeat"),
            )
            preview = runs.preview(run, revision)
            self.assertEqual(one, runs.read(run))
            two = runs.approve(run, revision)
            self.assertEqual(preview["result"], two["result"])
            self.assertEqual(runs.read(run, 1)["result"], one["result"])
            self.assertEqual(len(two["history"]), 2)
            with self.assertRaises(HTTPException) as error:
                runs.approve(run, revision)
            self.assertEqual(error.exception.status_code, 409)
