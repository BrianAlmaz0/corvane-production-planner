import unittest

from backend.scheduler import Planner, Task, free
from backend.snapshot import load_snapshot


class SchedulingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_snapshot()
        cls.planner = Planner(cls.data)
        cls.baseline = cls.planner.run(repair_attempts=0, batch_attempts=0)
        cls.whole = cls.planner.run(batch_attempts=0)
        cls.plan = cls.planner.run()
        cls.ops = cls.plan["operations"]

    def test_repair_improves_service_and_volume(self):
        def performance(plan):
            done = [o for o in plan["orders"] if o["finish"]]
            return (
                sum(o["status"] == "on time" for o in done),
                len(done),
                sum(self.planner.orders[o["order_id"]]["parts"] for o in done),
            )

        self.assertEqual(performance(self.baseline), (16, 19, 2167))
        self.assertEqual(performance(self.whole), (20, 21, 2449))
        self.assertEqual(performance(self.plan), (22, 22, 2584))

    def test_repaired_plan_keeps_restrictions(self):
        for t in self.ops:
            o = self.planner.orders[t["order_id"]]
            if t["stage"] == "coat" and o["alloy"] == "steel":
                self.assertNotEqual(t["line"], "B2")
            close = "20:00" if t["start"][:10] < "2027-01-13" else "22:00"
            self.assertEqual(t["start"][:10], t["end"][:10])
            self.assertGreaterEqual(t["start"][11:], "06:00")
            self.assertLessEqual(t["end"][11:], close)
        coats = [t for t in self.ops if t["stage"] == "coat"]
        for time in ["2027-01-14 14:00"] + [t["start"] for t in coats]:
            if "2027-01-14 14:00" <= time < "2027-01-14 22:00":
                self.assertLessEqual(sum(t["start"] <= time < t["end"] for t in coats), 2)

    def test_complete_or_no_reservation(self):
        self.assertEqual(len(self.plan["orders"]), 22)
        for result in self.plan["orders"]:
            route = [t for t in self.ops if t["order_id"] == result["order_id"]]
            if result["status"] == "unscheduled":
                self.assertFalse(route)
                self.assertTrue(result["reason"])
                continue
            batches = {t["batch"] for t in route}
            order = self.planner.orders[result["order_id"]]
            self.assertEqual(sum(t["parts"] for t in route if t["stage"] == "inspect"), order["parts"])
            self.assertEqual(result["finish"], max(t["end"] for t in route if t["stage"] == "inspect"))
            for batch in batches:
                lot = [t for t in route if t["stage"] != "clean" and t["batch"] == batch]
                self.assertEqual([t["stage"] for t in lot], ["prep", "coat", "inspect"])
                self.assertEqual(len({t["parts"] for t in lot}), 1)
                if order["unit"] == "kit":
                    self.assertEqual(lot[0]["parts"] % order["parts_per_kit"], 0)

    def test_extra_setup_and_rollback(self):
        p = self.planner
        item = dict(p.orders[4122], parts=30)
        first = next(p.slots([], item, "coat"))
        second = next(p.slots([], dict(item, batch=2), "coat"))
        self.assertEqual(second.duration - first.duration, 16)
        blocked = Planner(self.data)
        blocked.orders[4122] = dict(item, parts=60, available_at="2027-01-15 18:00")
        self.assertIsNone(blocked.place([], dict(blocked.orders[4122], parts=30))[1])
        self.assertEqual(blocked.book([4122], {}, splits={4122: (30, 30)}).history[-1], [])

    def test_lugs_and_castings(self):
        self.assertEqual(
            [
                (t["line"], t["start"][11:], t["end"][11:])
                for t in self.baseline["operations"]
                if t["order_id"] == 4122
            ],
            [("P1", "06:00", "07:35"), ("B1", "07:35", "10:27"), ("I1", "10:27", "12:16")],
        )
        prep = next(t for t in self.ops if t["order_id"] == 4113 and t["stage"] == "prep")
        self.assertGreaterEqual(prep["start"], "2027-01-13 10:00")
        self.assertFalse(prep["line"] == "P1" and prep["start"] < "2027-01-13 14:00")

    def test_line_and_crew_availability(self):
        last = {}
        for t in self.ops:
            for resource in [t["line"]] + (["crew"] if t["stage"] == "clean" else []):
                self.assertGreaterEqual(t["start"], last.get(resource, ""))
                last[resource] = t["end"]
            for block in self.data["downtime"]:
                if t["line"] == block["line"]:
                    self.assertTrue(t["end"] <= block["start"] or t["start"] >= block["end"])

    def test_insert_replaces_incoming_clean(self):
        # Insert titanium between two steel jobs on Monday.
        tasks = [Task("P1", "prep", 4122, 360, 455), Task("P1", "prep", 4116, 1050, 1190)]
        order = self.planner.orders[4128]
        slot = next(self.planner.slots(tasks, order, "prep"))
        self.assertEqual([t.end - t.start for t in slot.add], [150, 15])
        tasks = slot.apply(tasks, 4128, slot.first)
        # Insert another steel job after titanium. The old 15-minute clean now
        # belongs to the new incoming steel job.
        slot = next(self.planner.slots(tasks, self.planner.orders[4122], "prep"))
        self.assertEqual([t.order_id for t in slot.remove], [4116])
        self.assertEqual([t.order_id for t in slot.add], [4122])

    def test_chemistry_and_quality(self):
        steel = self.planner.orders[4122]
        self.assertEqual(self.planner.changeover(self.planner.orders[4137], steel), 45)
        self.assertEqual({s.line for s in self.planner.slots([], steel, "coat")}, {"B1"})
        self.assertEqual(
            {s.line for s in self.planner.slots([], self.planner.orders[4110], "coat")}, {"B1", "B2"}
        )

    def test_staffing_cap(self):
        start = self.planner.minute("2027-01-14 14:00")
        tasks = [
            Task("B1", "coat", 4137, start - 100, start + 90),
            Task("B2", "coat", 4110, start - 120, start + 120),
        ]
        self.assertEqual(self.planner.full_coating_windows(tasks), [(start, start + 90)])
        for s in self.planner.slots(tasks, self.planner.orders[4104], "coat"):
            self.assertTrue(s.first >= start + 90 or s.last + s.duration <= start)

    def test_timing(self):
        m = self.planner.minute
        for oid, lot in {(t["order_id"], t["batch"]) for t in self.ops}:
            route = [
                t
                for t in self.ops
                if t["order_id"] == oid and t["batch"] == lot and t["stage"] != "clean"
            ]
            if not route:
                continue
            p, c, i = route
            order = self.planner.orders[oid]
            self.assertGreaterEqual(p["start"], order["available_at"])
            wait = m(c["start"]) - m(p["end"])
            self.assertGreaterEqual(wait, 0)
            if order["hold_hours"] is not None:
                self.assertLessEqual(wait, 60 * order["hold_hours"])
            self.assertGreaterEqual(m(i["start"]) - m(c["end"]), 60 * order["dry_hours"])

    def test_no_overtime(self):
        for t in Planner(self.data, overtime=False).run(repair_attempts=30, batch_attempts=20)[
            "operations"
        ]:
            self.assertLessEqual(t["end"][11:], "20:00")

    def test_gaps(self):
        self.assertEqual(
            list(free(10, 90, [(40, 55), (7, 20), (45, 60), (70, 100)])), [(20, 40), (60, 70)]
        )

    def test_cannot_split_a_kit_or_lose_parts(self):
        with self.assertRaises(ValueError):
            self.planner.book([4110], {}, splits={4110: (61, 59)})
        with self.assertRaises(ValueError):
            self.planner.book([4110], {}, splits={4110: (64, 48)})

    def test_batch_changeovers_remain_attached(self):
        p = self.planner
        for line, stage in p.stages.items():
            if stage == "inspect":
                continue
            prior = None
            clean = []
            for task in (t for t in self.ops if t["line"] == line):
                if task["stage"] == "clean":
                    clean.append(task)
                    continue
                same_day = prior and prior["start"][:10] == task["start"][:10]
                needed = p.changeover(
                    p.orders[prior["order_id"]] if same_day else None, p.orders[task["order_id"]]
                )
                self.assertEqual(len(clean), int(needed > 0))
                if needed:
                    self.assertEqual(clean[0]["order_id"], task["order_id"])
                    self.assertEqual(clean[0]["batch"], task["batch"])
                    self.assertEqual(p.minute(clean[0]["end"]) - p.minute(clean[0]["start"]), needed)
                prior, clean = task, []
            self.assertFalse(clean)
