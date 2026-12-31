import unittest
from copy import deepcopy

from backend.planning import candidates, rank, select, shipping
from backend.snapshot import load_snapshot
from backend.validation import validate


class PlanningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_snapshot()
        cls.plans = list(candidates(cls.data, attempts=0))
        cls.good = cls.plans[0][1]

    def test_selection(self):
        result = select(self.data, self.plans)
        self.assertFalse(result["rejected"])
        self.assertEqual(len(result["comparison"]), 6)
        self.assertGreaterEqual(rank(result["metrics"]), rank(result["comparison"][0]))

    def test_invalid_schedules_rejected(self):
        bad = deepcopy(self.good)
        bad["operations"].pop(0)
        self.assertIn("bad", select(self.data, [("bad", bad), ("good", self.good)])["rejected"])
        with self.assertRaisesRegex(ValueError, "No valid schedule"):
            select(self.data, [("bad", bad)])

    def test_shared_cleaner(self):
        bad = deepcopy(self.good)
        cleans = [t for t in bad["operations"] if t["stage"] == "clean"]
        other = next(t for t in cleans if t["line"] != cleans[0]["line"])
        other.update(start=cleans[0]["start"], end=cleans[0]["end"])
        self.assertIn("Cleaning crew overlap", validate(self.data, bad))

    def test_coating_cap_including_jobs_started_before_1400(self):
        bad = deepcopy(self.good)
        for line in ("B1", "B2", "B3"):
            op = next(t for t in bad["operations"] if t["line"] == line and t["stage"] == "coat")
            op.update(start="2027-01-14 13:30", end="2027-01-14 14:15")
        self.assertIn("Coating staffing limit", " ".join(validate(self.data, bad)))

    def test_temporal_and_quantity_errors(self):
        bad = deepcopy(self.good)
        t = bad["operations"][0]
        t.update(parts=t["parts"] + 10, start="2027-01-11 05:00")
        errors = " ".join(validate(self.data, bad))
        for msg in ["working hours", "duration", "materials unavailable", "inconsistent lot size"]:
            self.assertIn(msg, errors)
        self.assertIn("working hours", " ".join(validate(self.data, self.good, overtime=False)))

    def test_quality_and_cleaning(self):
        bad = deepcopy(self.good)
        next(t for t in bad["operations"] if t["order_id"] == 4122 and t["stage"] == "coat")["line"] = (
            "B2"
        )
        bad["operations"].remove(next(t for t in bad["operations"] if t["stage"] == "clean"))
        errors = " ".join(validate(self.data, bad))
        self.assertIn("quality hold", errors)
        self.assertIn("wrong cleaning", errors)

    def test_due_day_finish_is_not_a_risk(self):
        result = select(self.data, self.plans)
        ids = {s["order_id"] for s in result["alerts"]}
        self.assertEqual(
            ids, {r["order_id"] for r in result["plan"]["orders"] if r["status"] != "on time"}
        )
        self.assertNotIn(4113, ids)
        self.assertEqual(len(ids), result["metrics"]["at_risk"])

    def test_weekend_and_delivery(self):
        order = next(o for o in self.data["orders"] if o["order_id"] == 4110)
        result = shipping(dict(order, due="2027-01-18"), dict(finish="2027-01-15 17:00"))
        self.assertEqual(result["estimated_pickup"], "2027-01-18 05:00")
        self.assertEqual(result["estimated_delivery"], "2027-01-21")
        self.assertIn("transit time", result["action"])
