"""Audit rendered schedules directly against source facts, without the slot search."""

from collections import defaultdict
from datetime import datetime, timedelta
from math import ceil

from .scheduler import EXTRA_SETUP


def validate(data, plan, overtime=True):
    errors = []
    try:
        _audit(data, plan, overtime, errors)
    except (TypeError, KeyError, ValueError, IndexError, ZeroDivisionError) as exc:
        errors.append(f"Malformed schedule or input: {exc}")
    return errors


def _audit(data, plan, overtime, errors):
    orders = {o["order_id"]: o for o in data["orders"]}
    lines = {l["line"]: l["stage"] for l in data["lines"]}
    speeds = {(r["line"], r["format"]): r["parts_per_hour"] for r in data["rates"]}
    cleans = {(r["on_the_line"], r["coming_next"]): r["minutes"] for r in data["cleandowns"]}
    staff = {(s["line"], s["date"], s["shift"]) for s in data["staffing"] if s["people"] > 0}
    rules = data["rules"]
    quality, cap, ot = (rules[k] for k in ("quality_hold", "coating_limit", "overtime"))
    monday = datetime.fromisoformat(data["week_of"])
    daily = defaultdict(list)
    batches = defaultdict(lambda: defaultdict(list))
    crew, coats = [], []
    parse = datetime.fromisoformat

    for op in plan["operations"]:
        line, stage, oid = op["line"], op["stage"], op["order_id"]
        order = orders[oid]
        start, end = parse(op["start"]), parse(op["end"])
        label = f"#{oid} {line} {op['start']}"
        day = start.date().isoformat()
        opening, closing = rules["normal_hours"]
        if overtime and day >= ot["first_date"]:
            closing = ot["until"]
        if (
            not monday <= start < end <= monday + timedelta(days=5)
            or not parse(day + " " + opening) <= start < end <= parse(day + " " + closing)
            or start.second
            or end.second
            or start.microsecond
            or end.microsecond
        ):
            errors.append(f"{label}: outside working hours or invalid interval")
        split = parse(day + " 14:00")
        if (start < split and (line, day, 1) not in staff) or (
            end > split and (line, day, 2) not in staff
        ):
            errors.append(f"{label}: unstaffed")
        for block in data["downtime"]:
            if block["line"] == line and start < parse(block["end"]) and end > parse(block["start"]):
                errors.append(f"{label}: downtime")
        daily[line, day].append((start, end, op))
        if stage == "clean":
            crew.append((start, end))
            if lines[line] == "inspect" or op["parts"] != 0:
                errors.append(f"{label}: invalid cleaning")
            continue
        if stage == "coat":
            coats.append((start, end))
        if line == quality["line"] and order["alloy"] == quality["alloy"] and not quality["cleared"]:
            errors.append(f"{label}: quality hold")
        speed = speeds.get((line, order["format"]))
        if lines[line] != stage or not speed:
            errors.append(f"{label}: incompatible machine")
            continue
        parts, lot = op["parts"], op["batch"]
        unit = order["parts_per_kit"] if order["unit"] == "kit" else 1
        if type(parts) is not int or parts <= 0 or parts % unit or type(lot) is not int or lot < 1:
            errors.append(f"{label}: invalid lot")
        minutes = ceil(parts * 60 / speed) + (EXTRA_SETUP if stage == "coat" and lot > 1 else 0)
        if end - start != timedelta(minutes=minutes):
            errors.append(f"{label}: incorrect duration")
        batches[oid][lot].append(op)

    crew.sort()
    if any(a[1] > b[0] for a, b in zip(crew, crew[1:])):
        errors.append("Cleaning crew overlap")
    left, right = parse(cap["start"]), parse(cap["end"])
    for point in [left] + [a for a, b in coats if left < a < right]:
        if point < right and sum(a <= point < b for a, b in coats) > cap["maximum"]:
            errors.append(f"Coating staffing limit at {point}")

    for (line, day), intervals in daily.items():
        previous = last_end = None
        pending = []
        for start, end, op in sorted(intervals, key=lambda x: x[0]):
            if last_end and start < last_end:
                errors.append(f"{line} {day}: machine overlap")
            last_end = end
            if op["stage"] == "clean":
                pending.append((end - start, op["order_id"], op["batch"]))
                continue
            current = orders[op["order_id"]]
            required = 0
            if previous and lines[line] != "inspect":
                required = cleans[previous["alloy"], current["alloy"]]
                if previous["chemistry"] == "chromate" and current["chemistry"] == "chrome-free":
                    required = max(required, 45)
            expected = [(timedelta(minutes=required), op["order_id"], op["batch"])] if required else []
            if pending != expected:
                errors.append(f"{line} {day}: wrong cleaning before #{op['order_id']}")
            previous, pending = current, []
        if pending:
            errors.append(f"{line} {day}: orphan cleaning")

    results = {r["order_id"]: r for r in plan["orders"]}
    if results.keys() != orders.keys() or len(results) != len(plan["orders"]):
        errors.append("Missing, duplicate or unexpected order summary")
    for oid, order in orders.items():
        lots = batches[oid]
        finish, total = None, 0
        if set(lots) != set(range(1, len(lots) + 1)):
            errors.append(f"#{oid}: missing batch number")
        for number, route in lots.items():
            route.sort(key=lambda op: op["start"])
            if [t["stage"] for t in route] != ["prep", "coat", "inspect"]:
                errors.append(f"#{oid} lot {number}: missing or unordered stage")
                continue
            prep, coat, inspect = route
            total += prep["parts"]
            wait = parse(coat["start"]) - parse(prep["end"])
            hold = order["hold_hours"]
            if len({t["parts"] for t in route}) != 1:
                errors.append(f"#{oid}: inconsistent lot size")
            if parse(prep["start"]) < parse(order["available_at"]):
                errors.append(f"#{oid}: materials unavailable")
            if wait < timedelta() or (hold is not None and wait > timedelta(hours=hold)):
                errors.append(f"#{oid}: invalid prep-to-coat wait")
            if parse(inspect["start"]) - parse(coat["end"]) < timedelta(hours=order["dry_hours"]):
                errors.append(f"#{oid}: drying time")
            finish = max(finish or "", inspect["end"])
        if lots and total != order["parts"]:
            errors.append(f"#{oid}: incomplete or excess quantity")
        status = "unscheduled" if not finish else "on time" if finish[:10] <= order["due"] else "late"
        r = results.get(oid, {})
        if (r.get("finish"), r.get("status"), r.get("due")) != (finish, status, order["due"]):
            errors.append(f"#{oid}: incorrect completion summary")
