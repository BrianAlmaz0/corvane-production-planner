import unittest
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from backend.main import Preview, Scenario, apply, checked, compare
from backend.planning import select
from backend.scheduler import Planner
from backend.snapshot import load_snapshot


class ScenarioTests(unittest.TestCase):
    def setUp(self):
        self.data = load_snapshot()

    def test_invalid_changes(self):
        with self.assertRaises(ValidationError):
            Scenario(outages=[dict(line="B2", start="2027-01-11T10:30Z", end="2027-01-11T11:00Z")])
        with self.assertRaises(HTTPException):
            checked(self.data, Scenario(deadlines={4110: "2027-01-17"}))
        with self.assertRaises(HTTPException):
            checked(
                self.data,
                Scenario(outages=[dict(line="X", start="2027-01-11 11:00", end="2027-01-11 12:00")]),
            )

    def test_no_shared_mutations(self):
        inputs = Scenario(
            deadlines={4110: "2027-01-12"},
            overtime=False,
            outages=[dict(line="B1", start="2027-01-11 08:00", end="2027-01-11 14:00")],
        )
        changed = apply(self.data, inputs)
        order = next(o for o in changed["orders"] if o["order_id"] == 4110)
        self.assertEqual(order["due"], "2027-01-12")
        self.assertEqual(order["original_due"], "2027-01-14")
        self.assertEqual(len(changed["downtime"]), len(self.data["downtime"]) + 1)
        self.assertEqual(self.data, load_snapshot())

    def test_equal_commitment_dates(self):
        p = Planner(self.data)
        plan = p.run(repair_attempts=0, batch_attempts=0)

        # Hold the times fixed while changing one due date.
        def unchanged(data, scenario):
            import copy

            result = copy.deepcopy(plan)
            updated = apply(data, scenario)
            for r in result["orders"]:
                if r["order_id"] in scenario.deadlines:
                    r["due"] = scenario.deadlines[r["order_id"]].isoformat()
                    r["status"] = "late"
            return select(updated, [("fixture", result)])

        preview = Preview(proposed=Scenario(deadlines={4116: "2027-01-11"}))
        with patch("backend.main.calculate", side_effect=unchanged):
            diff = compare(self.data, preview)
        self.assertEqual(diff["commitments"]["delta"]["on_time"], 0)
        self.assertEqual(diff["commitments"]["newly_late"], [])
        self.assertFalse(diff["requests"][0]["production_met"])
