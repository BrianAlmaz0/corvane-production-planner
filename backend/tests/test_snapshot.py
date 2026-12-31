import sqlite3
import unittest
from contextlib import closing

from backend.snapshot import connect, load_snapshot, rates


class SnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_snapshot()
        cls.orders = {o["order_id"]: o for o in cls.data["orders"]}

    def test_source_read_only(self):
        with closing(connect()) as db:
            with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
                db.execute("CREATE TABLE readonly_probe (x)")
            self.assertEqual(db.execute("SELECT qty FROM orders WHERE order_id=4116").fetchone()[0], 100)

    def test_workload(self):
        self.assertEqual(len(self.data["orders"]), 22)
        self.assertEqual(len(self.orders), 22)
        self.assertEqual(sum(o["parts"] for o in self.orders.values()), 2584)
        self.assertEqual(sum(o["unit"] == "kit" for o in self.orders.values()), 5)
        self.assertEqual(self.orders[4110]["parts"], 120)
        self.assertEqual(self.orders[4110]["on_time_measured_by"], "delivered")
        self.assertEqual(self.orders[4116]["original_qty"], 100)
        self.assertEqual(self.orders[4116]["qty"], 135)

    def test_pending_changes_preserve_commitments(self):
        self.assertIn(4137, self.orders)
        self.assertNotIn(4099, self.orders)
        self.assertEqual(self.orders[4131]["due"], "2027-01-13")
        self.assertEqual(self.orders[4143]["due"], "2027-01-15")
        self.assertEqual(self.orders[4110]["due"], "2027-01-14")
        updates = {m["id"]: m for m in self.data["updates"]}
        self.assertEqual(updates[9141]["decision"], "ambiguous")
        self.assertIn("latch", updates[9141]["body"])

    def test_materials(self):
        waiting = {
            i: o["available_at"]
            for i, o in self.orders.items()
            if o["available_at"] > "2027-01-11 06:00"
        }
        self.assertEqual(
            waiting,
            {
                **dict.fromkeys([4137, 4140, 4158, 4155, 4164], "2027-01-12 08:00"),
                **dict.fromkeys([4113, 4152], "2027-01-13 10:00"),
            },
        )
        self.assertEqual(self.orders[4113]["original_arrival"], "2027-01-11 14:00")

    def test_resources(self):
        self.assertEqual(len(self.data["lines"]), 8)
        self.assertEqual(len(self.data["staffing"]), 80)
        self.assertEqual(len(self.data["cleandowns"]), 16)
        self.assertEqual(
            {(d["line"], d["start"], d["end"]) for d in self.data["downtime"]},
            {
                ("P1", "2027-01-13 06:00", "2027-01-13 14:00"),
                ("I2", "2027-01-13 06:00", "2027-01-13 10:00"),
            },
        )
        self.assertFalse(self.data["rules"]["quality_hold"]["cleared"])

    def test_rates(self):
        lookup = {(r["line"], r["format"]): r for r in self.data["rates"]}
        self.assertEqual(len(lookup), 12)
        b1 = lookup["B1", "primer"]
        self.assertEqual(b1["listed_rate"], 24)
        self.assertEqual(b1["samples"], 88)
        self.assertAlmostEqual(b1["parts_per_hour"], 21.04, places=2)

    def test_fallback_without_history(self):
        with closing(connect()) as source, closing(sqlite3.connect(":memory:")) as copy:
            source.backup(copy)
            copy.row_factory = sqlite3.Row
            copy.execute("DELETE FROM machine_log WHERE line='B1'")
            b1 = next(r for r in rates(copy) if r["line"] == "B1")
            self.assertEqual((b1["source"], b1["parts_per_hour"]), ("listed", 24))
