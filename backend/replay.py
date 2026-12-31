"""Matched workload replays, not reconstructions of historical factory state."""

import csv
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from .planning import RESULTS
from .scheduler import SEARCH_LIMIT, Planner
from .snapshot import connect, load_snapshot, rates, rows

ROOT = Path(__file__).resolve().parents[1]


def historical(week):
    start = date.fromisoformat(week)
    end = (start + timedelta(days=5)).isoformat()
    data = load_snapshot()
    data.update(week_of=week, updates=[])
    with closing(connect()) as db:
        data["orders"] = rows(
            db,
            """
            SELECT o.*,p.name,p.format,p.alloy,p.chemistry,p.hold_hours,p.dry_hours,p.parts_per_kit,
                   p.raw_stock,c.tier,k.on_time_measured_by,o.due AS original_due,o.qty AS original_qty,
                   qty * CASE unit WHEN 'kit' THEN parts_per_kit ELSE 1 END AS parts
            FROM orders o JOIN products p USING(product_code)
            LEFT JOIN customers c USING(customer) LEFT JOIN contracts k USING(customer)
            WHERE o.status='shipped' AND due>=? AND due<? ORDER BY due,order_id
        """,
            (week, end),
        )
        data["staffing"] = rows(db, "SELECT * FROM crew_plan WHERE date>=? AND date<?", (week, end))
        data["downtime"] = rows(db, 'SELECT * FROM downtime WHERE start<? AND "end">?', (end, week))
        # Rates trained only on earlier production, using the same method as snapshot.
        data["rates"] = rates(db, (start - timedelta(days=90)).isoformat(), week)
    for order in data["orders"]:
        order["available_at"] = max(week, order["entered"]) + " 06:00"
    rules = data["rules"]
    rules["quality_hold"]["cleared"] = True
    rules["overtime"]["first_date"] = week
    rules["preferred_finish"] = end
    rules["coating_limit"].update(start=end, end=end)
    return data


def summarize(p, plan):
    done = [o for o in plan["orders"] if o["finish"]]
    overtime = cleaning = lots = 0
    for op in plan["operations"]:
        a, b = p.minute(op["start"]), p.minute(op["end"])
        overtime += max(0, b - max(a, p.minute(op["start"][:10] + " 20:00")))
        cleaning += (b - a) if op["stage"] == "clean" else 0
        lots += op["stage"] == "inspect"
    return [
        len(p.orders),
        sum(o["parts"] for o in p.orders.values()),
        sum(o["status"] == "on time" for o in done),
        len(done),
        sum(p.orders[o["order_id"]]["parts"] for o in done),
        lots - len(done),
        overtime,
        cleaning,
    ]


def compare(data):
    p = Planner(data)
    sequence = sorted(p.orders, key=lambda i: (p.orders[i]["due"], i))
    old = p.repair(p.book(sequence, {}), SEARCH_LIMIT)
    new = p.refine_batches(old, SEARCH_LIMIT) if old.missed else old
    for mode, booking in [("whole", old), ("split allowed", new)]:
        plan = p.render(booking)
        yield [data["week_of"], mode, *summarize(p, plan)]
        if mode == "split allowed" and data["week_of"] == "2027-01-11":
            with (RESULTS / "batch_schedule.csv").open("w", newline="") as output:
                writer = csv.writer(output)
                writer.writerow(
                    [
                        "order",
                        "customer",
                        "due",
                        "status",
                        "lot",
                        "parts",
                        "stage",
                        "line",
                        "start",
                        "end",
                    ]
                )
                results = {o["order_id"]: o for o in plan["orders"]}
                for t in plan["operations"]:
                    oid = t["order_id"]
                    writer.writerow(
                        [
                            oid,
                            p.orders[oid]["customer"],
                            p.orders[oid]["due"],
                            results[oid]["status"],
                            t["batch"],
                            t["parts"],
                            t["stage"],
                            t["line"],
                            t["start"],
                            t["end"],
                        ]
                    )


if __name__ == "__main__":
    RESULTS.mkdir(exist_ok=True)
    with (RESULTS / "week_comparison.csv").open("w", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(
            [
                "week",
                "mode",
                "orders",
                "parts",
                "on_time",
                "completed",
                "completed_parts",
                "extra_lots",
                "overtime_line_minutes",
                "cleaning_minutes",
            ]
        )
        for n in range(6):
            data = historical((date(2026, 11, 9) + timedelta(weeks=n)).isoformat())
            writer.writerows(compare(data))
            output.flush()
        writer.writerows(compare(load_snapshot()))
