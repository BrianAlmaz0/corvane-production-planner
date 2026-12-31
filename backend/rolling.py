"""Rolling shop schedule. All operations before the cut are immutable evidence."""

import itertools
from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
from datetime import datetime
from random import Random
from typing import Literal

from pydantic import Field

from .planning import evaluate
from .scenarios import Input
from .scheduler import Planner, Task


class Event(Input):
    kind: Literal[
        "breakdown", "recovery", "delay", "early", "material", "urgent", "staff", "review", "replan"
    ]
    now: str
    line: str = ""
    until: str = ""
    order: int = 0
    batch: int = 0
    minutes: int = Field(default=30, ge=1, le=960)
    maximum: int = Field(default=2, ge=0, le=3)
    decision: Literal["", "resume", "restart", "repeat", "hold"] = ""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def key(t):
    return f"{t.order_id}/{t.batch}"


def initial(result):
    lots = {}
    for t in result["plan"]["operations"]:
        if t["parts"]:
            lots.setdefault(str(t["order_id"]), {})[str(t["batch"])] = t["parts"]
    return {
        "result": result,
        "lots": lots,
        "holds": {},
        "resumes": {},
        "limits": [],
        "releases": {},
        "now": "",
    }


class Rolling(Planner):
    def __init__(self, data, previous, event):
        self.state = deepcopy(previous)
        self.old = self.state.pop("result")
        self.data = deepcopy(data)
        # Build shift closures once. Add machine outages after applying any early recovery.
        self.data["downtime"] = []
        super().__init__(self.data, self.old["scenario"]["overtime"])
        self.data["downtime"] = self.old["downtime"]
        require(len(event.now) == 16 and event.now[10] == " ", "Use local shop time to the minute.")
        self.now = self.minute(event.now)
        require(
            360 <= self.now <= self.days[-1][0] + 960
            and event.now == self.stamp(self.now)
            and event.now >= previous["now"],
            "Choose a shop time in this week at or after the last approval.",
        )
        self.state["now"] = event.now
        self.event = event
        self.fixed = []
        self.archive = {}
        self.before = []
        self.holds = self.state["holds"]
        self.resumes = self.state["resumes"]
        self.lots = self.state["lots"]
        for o in self.orders.values():
            self.lots.setdefault(str(o["order_id"]), {"1": o["parts"]})
        for op in self.old["plan"]["operations"]:
            t = Task(
                op["line"],
                op["stage"],
                op["order_id"],
                self.minute(op["start"]),
                self.minute(op["end"]),
                op["batch"],
                op["parts"],
            )
            self.before.append(t)
            if t.start < self.now:
                self.fixed.append(t)
                if op.get("record"):
                    self.archive[t] = op["record"]
        self.change()
        for line in self.closures:
            self.closures[line].append((0, self.now))
        for d in self.data["downtime"]:
            self.closures[d["line"]].append((self.minute(d["start"]), self.minute(d["end"])))
        for t in self.fixed:
            if t.stage == "clean":
                self.closures[t.line].append((t.start, t.end))
        self.progress = defaultdict(dict)
        for t in self.fixed:
            if t.stage != "clean" and t not in self.archive:
                self.progress[key(t)][t.stage] = t
        self.work = []
        for oid, order in self.orders.items():
            for b, parts in self.lots[str(oid)].items():
                k = f"{oid}/{b}"
                route = self.progress[k]
                if "inspect" in route or k in self.holds:
                    continue
                if (
                    "prep" in route
                    and "coat" not in route
                    and order["hold_hours"] is not None
                    and self.now > route["prep"].end + order["hold_hours"] * 60
                ):
                    self.holds[k] = "Preparation expired. Repeat preparation or hold for review."
                    continue
                self.work.append((oid, int(b), parts))
        self.original = self.group(self.before)

    def change(self):
        e = self.event
        active = [t for t in self.fixed if t.end > self.now]
        running = next((t for t in active if t.line == e.line), None)
        blocks = self.data["downtime"]
        order = self.orders.get(e.order)
        if e.kind in ("material", "staff", "breakdown"):
            require(len(e.until) == 16 and e.until[10] == " ", "Provide a local end time to the minute.")
            end = self.minute(e.until)
            require(
                self.now < end <= 7200 and self.stamp(end) == e.until,
                "Choose an end after shop time, no later than Saturday at midnight.",
            )
        if e.kind == "breakdown":
            require(e.line in self.stages, "Choose a machine.")
            require(
                not any(
                    d["line"] == e.line and self.minute(d["start"]) <= self.now < self.minute(d["end"])
                    for d in blocks
                ),
                "That machine is already unavailable.",
            )
            blocks.append({"line": e.line, "start": e.now, "end": e.until, "reason": "Breakdown"})
            if running:
                self.fixed.remove(running)
                piece = replace(running, end=self.now)
                self.fixed.append(piece)
                self.archive[piece] = "Interrupted"
                if running.stage != "clean":
                    self.resolve(key(running), running)
        elif e.kind == "recovery":
            block = next(
                (
                    d
                    for d in blocks
                    if d["line"] == e.line
                    and d["reason"] in ("Breakdown", "Scenario outage")
                    and self.minute(d["start"]) < self.now < self.minute(d["end"])
                ),
                None,
            )
            require(
                block, "Select an active breakdown or scenario outage that started before shop time."
            )
            block["end"] = e.now
        elif e.kind in ("delay", "early"):
            require(running and running.stage != "clean", "Select an active production operation.")
            end = self.now if e.kind == "early" else running.end + e.minutes
            require(
                any(a <= running.start < end <= b for a, b in self.days)
                and not any(a < end and b > running.start for a, b in self.closures[running.line])
                and not any(
                    d["line"] == running.line
                    and self.minute(d["start"]) < end
                    and self.minute(d["end"]) > running.start
                    for d in blocks
                ),
                "The extension crosses a closure or shift. Report an interruption instead.",
            )
            self.fixed.remove(running)
            self.fixed.append(replace(running, end=end))
        elif e.kind == "material":
            started = {
                str(t.batch)
                for t in self.fixed
                if t.order_id == e.order and t.stage == "prep" and t not in self.archive
            }
            require(
                order and set(self.lots[str(e.order)]) - started,
                "Choose an order with unstarted preparation.",
            )
            require(
                e.until > self.state["releases"].get(str(e.order), order["available_at"]),
                "Choose a later material availability time.",
            )
            self.state["releases"][str(e.order)] = e.until
        elif e.kind == "urgent":
            completed = next(
                (r["finish"] for r in self.old["shipping"] if r["order_id"] == e.order), None
            )
            require(
                order
                and (not completed or completed > e.now)
                and self.stamp(self.now)[:10] <= e.until < order["due"],
                "Choose an earlier deadline on or after the current shop date.",
            )
            require(
                datetime.strptime(e.until, "%Y-%m-%d").date().isoformat() == e.until, "Use YYYY-MM-DD."
            )
            order["due"] = e.until
            self.deadlines[e.order] = self.minute(e.until) + 1440
            self.old["scenario"]["deadlines"][str(e.order)] = e.until
        elif e.kind == "staff":
            self.state["limits"].append({"start": e.now, "end": e.until, "maximum": e.maximum})
        elif e.kind == "review":
            k = f"{e.order}/{e.batch}"
            require(k in self.holds, "Choose a held batch.")
            self.resolve(k, None)
        for oid, stamp in self.state["releases"].items():
            self.orders[int(oid)]["available_at"] = stamp
        require(
            not self.overstaffed(self.fixed),
            "The limit conflicts with running coats. Start the reduction after one finishes.",
        )

    def resolve(self, k, running):
        decision = self.event.decision
        require(decision, "Choose how to handle the interrupted batch.")
        if running:
            self.resumes[k] = {
                "line": running.line,
                "stage": running.stage,
                "minutes": running.end - self.now,
            }
        if decision == "hold":
            self.holds[k] = "Awaiting a recovery decision."
            return
        self.holds.pop(k, None)
        if decision == "resume":
            require(k in self.resumes, "No interrupted operation to resume.")
        else:
            self.resumes.pop(k, None)
        if decision == "repeat":
            for t in self.fixed:
                if key(t) == k and t.stage != "clean" and t not in self.archive:
                    self.archive[t] = "Superseded by repeat preparation"

    def duration(self, order, stage, rate):
        recovery = self.resumes.get(f"{order['order_id']}/{order.get('batch', 1)}")
        if recovery and recovery["stage"] == stage:
            return recovery["minutes"] if recovery["line"] == rate["line"] else None
        return super().duration(order, stage, rate)

    def limits(self):
        return [self.rules["coating_limit"], *self.state["limits"]]

    def full_coating_windows(self, tasks):
        windows = []
        for cap in self.limits():
            a, b = self.minute(cap["start"]), self.minute(cap["end"])
            coats = [t for t in tasks if t.stage == "coat" and a < t.end and t.start < b]
            points = sorted({a, b} | {p for t in coats for p in (t.start, t.end) if a < p < b})
            windows.extend(
                (x, y)
                for x, y in itertools.pairwise(points)
                if sum(t.start <= x < t.end for t in coats) >= cap["maximum"]
            )
        return windows

    def overstaffed(self, tasks):
        coats = [t for t in tasks if t.stage == "coat"]
        for cap in self.limits():
            a, b = self.minute(cap["start"]), self.minute(cap["end"])
            if a < b and any(
                sum(t.start <= x < t.end for t in coats) > cap["maximum"]
                for x in [a] + [t.start for t in coats if a < t.start < b]
            ):
                return True
        return False

    def place_lot(self, tasks, item, booth=None):
        oid, b, parts = item
        order = dict(self.orders[oid], batch=b, parts=parts)
        route = self.progress[f"{oid}/{b}"]
        if not route:
            return self.place(tasks, order, booth=booth)[0]
        dry = order["dry_hours"] * 60
        best = None
        answer = tasks
        if "coat" in route:
            options = [(tasks, route["coat"].end + dry)]
        else:
            options = []
            for s in self.slots(tasks, order, "coat"):
                start = max(s.first, route["prep"].end)
                hold = order["hold_hours"]
                if start > s.last or hold is not None and start - route["prep"].end > hold * 60:
                    continue
                options.append((s.apply(tasks, oid, start, b, parts), start + s.duration + dry))
        for candidate, ready in options:
            for s in self.slots(candidate, order, "inspect"):
                start = max(s.first, ready)
                if start <= s.last and (best is None or start + s.duration < best):
                    best = start + s.duration
                    answer = s.apply(candidate, oid, start, b, parts)
        return answer

    @staticmethod
    def group(tasks):
        grouped = defaultdict(set)
        for t in tasks:
            grouped[t.order_id].add(t)
        return grouped

    def retain(self, tasks, item):
        """Keep this lot's remaining reservations if each still fits exactly."""
        oid, b, parts = item
        order = dict(self.orders[oid], batch=b, parts=parts)
        route = self.progress[f"{oid}/{b}"].copy()
        for stage in ("prep", "coat", "inspect"):
            if stage in route:
                continue
            t = next(
                (
                    t
                    for t in self.original[oid]
                    if t.batch == b and t.stage == stage and t.start >= self.now
                ),
                None,
            )
            if not t or t.parts != parts or not self.legal(order, t, route):
                return None
            slot = next(
                (
                    s
                    for s in self.slots(tasks, order, stage, window=(t.start, t.end))
                    if s.line == t.line
                    and s.first <= t.start <= s.last
                    and s.duration == t.end - t.start
                ),
                None,
            )
            if not slot:
                return None
            tasks = slot.apply(tasks, oid, t.start, b, parts)
            route[stage] = t
        return tasks

    def legal(self, o, t, route):
        if t.stage == "prep":
            return t.start >= self.minute(o["available_at"])
        if t.stage == "coat":
            gap = t.start - route["prep"].end
            return gap >= 0 and (o["hold_hours"] is None or gap <= 60 * o["hold_hours"])
        return t.start >= route["coat"].end + 60 * o["dry_hours"]

    def audit(self, tasks, lots):
        """Check immutable history, lot conservation, routes and remaining resources."""
        require(
            set(self.fixed) == {t for t in tasks if t.start < self.now}, "Production history changed."
        )
        require(
            all(t in tasks for t in self.before if t.end <= self.now), "Completed operation changed."
        )
        lines = defaultdict(list)
        routes = defaultdict(dict)
        crew = []
        require(not self.overstaffed(tasks), "Coating capacity exceeded.")
        for t in sorted(tasks, key=lambda t: t.start):
            o = self.orders[t.order_id]
            day = t.start // 1440
            line = lines[t.line, day]
            require(not line or line[-1].end <= t.start, "Machine overlap.")
            if t.stage == "clean":
                require(not crew or crew[-1].end <= t.start, "Cleaning crew overlap.")
                crew.append(t)
            if t.start >= self.now:
                require(
                    any(a <= t.start < t.end <= b for a, b in self.days)
                    and all(t.start >= b or t.end <= a for a, b in self.closures[t.line]),
                    "Unavailable machine.",
                )
                if t.stage != "clean":
                    prior = next((v for v in reversed(line) if v.stage != "clean"), None)
                    if prior and t.stage != "inspect":
                        minutes = self.changeover(self.orders[prior.order_id], o)
                        require(
                            not minutes
                            or any(
                                c.stage == "clean"
                                and c.start >= prior.end
                                and c.end - c.start >= minutes
                                and key(c) == key(t)
                                and c not in self.archive
                                for c in line
                            ),
                            "Missing cleaning.",
                        )
                    rate = next(
                        (r for r in self.rates if r["line"] == t.line and r["format"] == o["format"]),
                        None,
                    )
                    hold = self.rules["quality_hold"]
                    require(
                        rate
                        and self.stages[t.line] == t.stage
                        and not (
                            t.line == hold["line"]
                            and o["alloy"] == hold["alloy"]
                            and not hold["cleared"]
                        ),
                        "Incompatible machine.",
                    )
                    require(
                        self.duration(dict(o, parts=t.parts, batch=t.batch), t.stage, rate)
                        == t.end - t.start,
                        "Incorrect remaining duration.",
                    )
            line.append(t)
            if t.stage != "clean" and t not in self.archive:
                route = routes[key(t)]
                require(
                    t.parts == lots[str(t.order_id)][str(t.batch)] and t.stage not in route,
                    "Duplicate stage or incorrect quantity.",
                )
                require(t.stage == ("prep", "coat", "inspect")[len(route)], "Missing predecessor.")
                if t.start >= self.now:
                    require(self.legal(o, t, route), "Material, preparation hold or drying violation.")
                route[t.stage] = t
        for oid, sizes in lots.items():
            o = self.orders[int(oid)]
            unit = o["parts_per_kit"] if o["unit"] == "kit" else 1
            require(
                sum(sizes.values()) == o["parts"]
                and all(n > 0 and n % unit == 0 for n in sizes.values()),
                "Incorrect batch sizes.",
            )

    def assess(self, tasks, lots):
        grouped = self.group(tasks)
        rows = []
        for oid, o in self.orders.items():
            inspections = [t for t in grouped[oid] if t.stage == "inspect" and t not in self.archive]
            done = sum(t.parts for t in inspections) == o["parts"]
            finish = self.stamp(max(t.end for t in inspections)) if done else None
            status = "unscheduled" if not done else "on time" if finish[:10] <= o["due"] else "late"
            reason = None
            if not done:
                reason = next(
                    (msg for k, msg in self.holds.items() if k.startswith(f"{oid}/")),
                    "Remaining work does not fit this week. Review capacity and preparation limits.",
                )
            elif status == "late":
                reason = "Final inspection finishes after the production deadline."
            rows.append(
                {"order_id": oid, "due": o["due"], "finish": finish, "status": status, "reason": reason}
            )
        changed = [i for i in self.orders if grouped[i] != self.original[i]]
        ops = []
        for t in sorted(tasks, key=lambda t: (t.start, t.line)):
            ops.append(
                {
                    "line": t.line,
                    "stage": t.stage,
                    "parts": t.parts,
                    "order_id": t.order_id,
                    "batch": t.batch,
                    "start": self.stamp(t.start),
                    "end": self.stamp(t.end),
                    "record": self.archive.get(t),
                    "moved": t.start >= self.now and t not in self.original[t.order_id],
                }
            )
        plan = {"operations": ops, "orders": rows}
        m, shipping = evaluate(self.data, plan)
        m["parts"] = sum(t.parts for t in tasks if t.stage == "inspect" and t not in self.archive)
        score = (
            m["on_time"],
            m["completed"],
            m["parts"],
            m["priority_on_time"],
            -len(changed),
            -m["overtime_minutes"],
            -m["cleaning_minutes"],
        )
        return score, {
            "plan": plan,
            "metrics": m,
            "shipping": shipping,
            "changed": changed,
            "completed_changes": sum(
                t.end <= self.now and t not in grouped[t.order_id] for t in self.before
            ),
        }

    def run(self, attempts=140):
        rng = Random(7)
        best = None
        comparison = []

        def consider(name, tasks, lots, report=False):
            nonlocal best
            score, result = self.assess(tasks, lots)
            if report:
                comparison.append(dict(strategy=name, **result["metrics"]))
            if best is None or score > best[0]:
                self.audit(tasks, lots)
                best = score, result, lots, tasks

        # Retain the exact plan, including original clean times, whenever feasible.
        same = self.fixed + [t for t in self.before if t.start >= self.now]
        try:
            self.audit(same, self.lots)
            require(not any(key(t) in self.holds and t.start >= self.now for t in same), "Held work")
        except ValueError:
            pass
        else:
            consider("Unchanged", same, self.lots)
        work = sorted(
            self.work, key=lambda x: (not self.progress[f"{x[0]}/{x[1]}"], self.deadlines[x[0]], x)
        )
        kept = self.fixed
        pending = []
        for item in work:
            candidate = self.retain(kept, item)
            if candidate is None:
                pending.append(item)
            else:
                kept = candidate
        if best and not pending and best[0][4] == 0:
            kept = best[3]
        consider("Keep unaffected work", kept, self.lots, True)
        for item in pending:
            kept = self.place_lot(kept, item)
        consider("Refit affected lots", kept, self.lots, True)
        flexible = [
            i
            for i in sorted({w[0] for w in work})
            if not any(t.order_id == i for t in self.fixed)
            and not any(k.startswith(f"{i}/") for k in self.holds)
        ]
        booths = sorted(l for l, s in self.stages.items() if s == "coat")
        for step in range(attempts if work else 0):
            if (
                best[0][4] == 0
                and (best[0][0] == len(self.orders) or self.event.kind == "replan")
                and self.event.kind != "urgent"
            ):
                break
            seq = work.copy()
            lots = self.lots.copy()
            if step:
                for _ in range(rng.randint(1, 4)):
                    seq.insert(rng.randrange(len(seq)), seq.pop(rng.randrange(len(seq))))
                if flexible and step % 2:
                    oid = rng.choice(flexible)
                    o = self.orders[oid]
                    count = min(rng.randint(1, 4), o["qty"])
                    unit = o["parts"] // o["qty"]
                    sizes = {
                        str(j + 1): unit * (o["qty"] // count + int(j < o["qty"] % count))
                        for j in range(count)
                    }
                    lots[str(oid)] = sizes
                    pos = next(i for i, w in enumerate(seq) if w[0] == oid)
                    seq = [w for w in seq if w[0] != oid]
                    seq[pos:pos] = [(oid, int(b), n) for b, n in sizes.items()]
            tasks = self.fixed
            # Alternate full searches with local repairs that pin most unaffected lots.
            if step % 3:
                displaced = []
                for item in seq:
                    keep = rng.random() < (0.85 if step % 3 == 1 else 0.55)
                    pinned = self.retain(tasks, item) if keep else None
                    if pinned is None:
                        displaced.append(item)
                    else:
                        tasks = pinned
                seq = displaced
            for item in seq:
                booth = rng.choice(booths) if step and rng.random() < 0.13 else None
                placed = self.place_lot(tasks, item, booth)
                tasks = self.place_lot(tasks, item) if booth and placed is tasks else placed
            consider("Search", tasks, lots)
        _, result, lots, tasks = best
        for item in work:
            oid, b, _ = item
            k = f"{oid}/{b}"
            route = self.progress[k]
            if (
                "prep" in route
                and "coat" not in route
                and self.orders[oid]["hold_hours"] is not None
                and not any(key(t) == k and t.stage == "coat" and t not in self.archive for t in tasks)
            ):
                self.holds[k] = (
                    "No coating slot found within the preparation limit. Review or repeat preparation."
                )
                next(r for r in result["plan"]["orders"] if r["order_id"] == oid)["reason"] = self.holds[
                    k
                ]
        comparison.append(dict(strategy="Optimized", **result["metrics"]))
        result.update(
            strategy="Optimized",
            comparison=comparison,
            scenario=self.old["scenario"],
            downtime=self.data["downtime"],
            alerts=[r for r in result["plan"]["orders"] if r["status"] != "on time"],
        )
        return dict(self.state, result=result, lots=lots)
