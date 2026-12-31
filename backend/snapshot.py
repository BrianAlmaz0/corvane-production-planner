"""Corvane's Friday planning snapshot. All timestamps are shop local."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "data" / "corvane.db"
START = "2027-01-11"
END = "2027-01-16"  # exclusive

# Hand-reviewed decisions for this export. Attach the original evidence on load.
REVIEW = {
    9117: ("confirmed", "Masked parts expected Tuesday morning", []),
    9120: ("confirmed", "4099 cancelled, 4122 still due Tuesday", [4099, 4122]),
    9132: ("superseded", "Maintenance moved by message 9147", []),
    9133: ("restriction", "No steel in B2 until quality signs off", []),
    9134: ("preference", "Finish Friday by 18:00 if feasible", []),
    9136: ("confirmed", "Signed quantity increase to 135", [4116]),
    9137: ("confirmed", "Castings delayed until Wednesday at 10:00", [4113, 4152]),
    9138: ("restriction", "No Monday or Tuesday overtime", []),
    9140: ("unverified", "Keep Merrow pins active pending confirmation", [4137]),
    9141: ("ambiguous", "Confirm which latch orders move to Thursday", [4131, 4143]),
    9143: ("request", "Tuesday requested, Thursday still committed", [4110]),
    9144: ("restriction", "Two coating lines at once Thursday after 14:00", []),
    9147: ("confirmed", "P1 maintenance Wednesday 06:00–14:00", []),
}


def connect(path=DB):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def rows(db, query, args=()):
    return [dict(row) for row in db.execute(query, args)]


def rates(db, start="2026-10-01", end="2027-01-01"):
    # Group minutes first so a coating setup never duplicates the order quantity.
    return rows(
        db,
        """
        WITH jobs AS (
            SELECT line, order_id, sum(minutes) AS minutes
            FROM machine_log
            WHERE state IN ('RUN','SETUP') AND ts >= ? AND ts < ?
            GROUP BY line, order_id
            HAVING sum(state='RUN') > 0 AND sum(minutes) > 0
        ), observed AS (
            SELECT line, format, count(*) samples,
                   60.0 * sum(qty * CASE unit WHEN 'kit' THEN parts_per_kit ELSE 1 END)
                   / sum(minutes) AS effective_rate
            FROM jobs JOIN orders USING(order_id) JOIN products USING(product_code)
            GROUP BY line, format
        )
        SELECT r.line, r.format, r.effective, r.parts_per_hour AS listed_rate,
               coalesce(samples,0) AS samples,
               coalesce(effective_rate,r.parts_per_hour) AS parts_per_hour,
               CASE WHEN effective_rate IS NULL THEN 'listed' ELSE ? END AS source
        FROM rates r LEFT JOIN observed USING(line,format)
        WHERE r.effective = (SELECT max(effective) FROM rates
            WHERE line=r.line AND format=r.format AND effective < ?)
        ORDER BY r.line, r.format
    """,
        (start, end, "Q4 2026" if start == "2026-10-01" else "prior 90 days", end),
    )


def open_orders(db):
    orders = rows(
        db,
        """
        SELECT o.*, p.name, p.format, p.alloy, p.chemistry, p.parts_per_kit,
               p.hold_hours, p.dry_hours, p.raw_stock, s.status AS stock_status,
               s.arrives AS original_arrival, c.tier, c.ships_by,
               k.on_time_measured_by, k.days_allowed, k.late_penalty_pct_per_day
        FROM orders o LEFT JOIN products p USING(product_code)
        LEFT JOIN stock s ON s.stock=p.raw_stock
        LEFT JOIN customers c USING(customer)
        LEFT JOIN contracts k USING(customer)
        WHERE o.status='open' ORDER BY o.due, o.order_id
    """,
    )
    transit = dict(
        db.execute("""
        SELECT customer, round(avg(julianday(date(delivered))-julianday(date(picked_up))), 1)
        FROM shipments JOIN orders USING(order_id)
        WHERE delivered IS NOT NULL AND due BETWEEN '2026-10-01' AND '2026-12-31'
        GROUP BY customer
    """)
    )
    for order in orders:
        order["transit_days"] = transit.get(order["customer"])
        oid = order["order_id"]
        order["original_qty"] = order["qty"]
        order["original_due"] = order["due"]
        if oid == 4116:
            if order["qty"] not in (100, 135):
                raise ValueError("Recheck #4116 against message 9136 before changing quantity")
            order["qty"] = 135
        if order["unit"] not in ("part", "kit") or not order["format"]:
            raise ValueError(f"Check product and unit for #{oid}")
        multiplier = order["parts_per_kit"] if order["unit"] == "kit" else 1
        if not multiplier or not order["qty"]:
            raise ValueError(f"Missing quantity conversion for #{oid}")
        order["parts"] = order["qty"] * multiplier
        if order["raw_stock"] == "stainless castings":
            order["available_at"] = "2027-01-13 10:00"
        elif order["stock_status"] == "on site":
            order["available_at"] = START + " 06:00"
        elif order["original_arrival"]:
            order["available_at"] = order["original_arrival"]
        else:
            raise ValueError(f"Confirm material availability for #{oid}")
    return orders


def load_snapshot(path=DB):
    with closing(connect(path)) as db:
        messages = {m["id"]: m for m in rows(db, "SELECT * FROM inbox")}
        updates = [
            dict(messages[mid], decision=status, summary=label, orders=ids.copy())
            for mid, (status, label, ids) in REVIEW.items()
        ]
        downtime = rows(db, 'SELECT * FROM downtime WHERE start < ? AND "end" > ?', (END, START))
        downtime.append(
            dict(
                line="P1",
                start="2027-01-13 06:00",
                end="2027-01-13 14:00",
                reason="Agitator seal",
                source=9147,
            )
        )
        return {
            "week_of": START,
            "orders": open_orders(db),
            "lines": rows(db, "SELECT * FROM lines ORDER BY line"),
            "rates": rates(db),
            "cleandowns": rows(db, "SELECT * FROM cleandowns"),
            "staffing": rows(db, "SELECT * FROM crew_plan WHERE date >= ? AND date < ?", (START, END)),
            "downtime": downtime,
            "updates": updates,
            "rules": {
                "normal_hours": ["06:00", "20:00"],
                "overtime": dict(first_date="2027-01-13", until="22:00", source=9138),
                "coating_limit": dict(
                    start="2027-01-14 14:00", end="2027-01-14 22:00", maximum=2, source=9144
                ),
                "quality_hold": dict(
                    line="B2", alloy="steel", expected="2027-01-14 12:00", cleared=False, source=9133
                ),
                "preferred_finish": "2027-01-15 18:00",
            },
        }


if __name__ == "__main__":
    print(json.dumps(load_snapshot(), indent=2))
