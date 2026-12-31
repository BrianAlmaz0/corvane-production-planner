"""Compare rule-based starting sequences under the same resource constraints."""

import csv
from pathlib import Path

from .scheduler import SEARCH_LIMIT, Planner
from .snapshot import load_snapshot

RESULTS = Path(__file__).resolve().parents[1] / "results"


def sequences(p):
    def deadline(i):
        return p.orders[i]["due"], i

    def scarce(i):
        o = p.orders[i]
        booths = {s.line for s in p.slots([], o, "coat")}
        return len(booths), o["hold_hours"] or 24, deadline(i)

    def material(i):
        o = p.orders[i]
        return o["format"], o["alloy"], o["chemistry"], deadline(i)

    def priority(i):
        o = p.orders[i]
        return o.get("tier") != "A", o.get("priority") != "RUSH", deadline(i)

    return {
        name: sorted(p.orders, key=key)
        for name, key in [
            ("Deadline first", deadline),
            ("Scarce capacity", scarce),
            ("Material grouping", material),
            ("Customer priority", priority),
        ]
    }


def candidates(data, overtime=True, attempts=SEARCH_LIMIT):
    p = Planner(data, overtime)
    for name, sequence in sequences(p).items():
        booking = p.book(sequence, {})
        if name == "Deadline first":
            yield "First pass", p.render(booking)
        booking = p.repair(booking, attempts)
        if name == "Deadline first":
            yield "Whole orders", p.render(booking)
        if booking.missed:
            booking = p.refine_batches(booking, attempts)
        yield name, p.render(booking)


def shipping(order, result):
    """Estimate carrier handoff using weekday 05:00 pickups, without promising delivery."""
    from datetime import datetime, timedelta

    finish = result["finish"]
    estimate = arrival = None
    if finish:
        pickup = datetime.fromisoformat(finish).replace(hour=5, minute=0) + timedelta(days=1)
        while pickup.weekday() >= 5:
            pickup += timedelta(days=1)
        estimate = pickup.isoformat(" ", "minutes")
        days = order.get("transit_days")
        if days is not None:
            arrival = (pickup + timedelta(days=int(days + 0.5))).date().isoformat()
    delivery = order.get("on_time_measured_by") == "delivered"
    return dict(
        order_id=order["order_id"],
        customer=order["customer"],
        due=order["due"],
        finish=finish,
        estimated_pickup=estimate,
        estimated_delivery=arrival,
        action="Confirm transit time before promising delivery." if delivery else None,
        delivery_contract=delivery,
    )


def evaluate(data, plan):
    orders = {o["order_id"]: o for o in data["orders"]}
    pickups = [shipping(orders[r["order_id"]], r) for r in plan["orders"]]
    done = [r["order_id"] for r in plan["orders"] if r["finish"]]
    timely = [orders[r["order_id"]] for r in plan["orders"] if r["status"] == "on time"]
    overtime = cleaning = 0
    from datetime import datetime

    for op in plan["operations"]:
        start, end = map(datetime.fromisoformat, (op["start"], op["end"]))
        regular = datetime.fromisoformat(op["start"][:10] + " " + data["rules"]["normal_hours"][1])
        overtime += max(0, int((end - max(start, regular)).total_seconds() / 60))
        if op["stage"] == "clean":
            cleaning += int((end - start).total_seconds() / 60)
    metrics = dict(
        on_time=len(timely),
        completed=len(done),
        parts=sum(orders[i]["parts"] for i in done),
        priority_on_time=sum(o.get("tier") == "A" or o.get("priority") == "RUSH" for o in timely),
        at_risk=len(orders) - len(timely),
        overtime_minutes=overtime,
        cleaning_minutes=cleaning,
        preferred_finish=all(t["end"] <= data["rules"]["preferred_finish"] for t in plan["operations"]),
    )
    return metrics, pickups


def rank(m):
    return (
        m["on_time"],
        m["completed"],
        m["parts"],
        m["priority_on_time"],
        -m["overtime_minutes"],
        -m["cleaning_minutes"],
        m["preferred_finish"],
    )


def select(data, plans, overtime=True, *, targets=()):
    from .validation import validate

    valid, rejected = [], {}
    for name, plan in plans:
        errors = validate(data, plan, overtime)
        if errors:
            rejected[name] = errors
            continue
        metrics, shipping_rows = evaluate(data, plan)
        valid.append((name, plan, metrics, shipping_rows))
    if not valid:
        raise ValueError(f"No valid schedule found. {rejected}")

    def score(item):
        requested = [s for s in item[3] if s["order_id"] in targets]
        production = sum(bool(s["finish"] and s["finish"][:10] <= s["due"]) for s in requested)
        return production, rank(item[2])

    name, plan, metrics, shipping_rows = max(valid, key=score)
    return dict(
        strategy=name,
        plan=plan,
        metrics=metrics,
        shipping=shipping_rows,
        alerts=[r for r in plan["orders"] if r["status"] != "on time"],
        comparison=[dict(strategy=n, **m) for n, _, m, _ in valid],
        rejected=rejected,
    )


def recommend(data, overtime=True, attempts=SEARCH_LIMIT):
    return select(data, candidates(data, overtime, attempts), overtime)


def export(result):
    RESULTS.mkdir(exist_ok=True)
    rows = result["comparison"]
    with (RESULTS / "strategy_comparison.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with (RESULTS / "recommended_schedule.csv").open("w", newline="") as f:
        operations = result["plan"]["operations"]
        writer = csv.DictWriter(
            f, fieldnames=["order_id", "batch", "parts", "stage", "line", "start", "end"]
        )
        writer.writeheader()
        writer.writerows(operations)


if __name__ == "__main__":
    import json

    result = recommend(load_snapshot())
    export(result)
    print(json.dumps(result, indent=2))
