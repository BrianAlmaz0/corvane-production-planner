"""Deadline-first weekly planner. Internal times are half-open minute intervals."""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import ceil
from random import Random

from .snapshot import load_snapshot

EXTRA_SETUP = 16  # minutes per additional coat run, based on machine_log
SEARCH_LIMIT = 1800


def free(start, end, blocked):
    """Yield gaps in a window, handling overlapping and adjacent closures."""
    for a, b in sorted(blocked):
        if a >= end:
            break
        if start < a:
            yield start, a
        start = max(start, b)
    if start < end:
        yield start, end


@dataclass(frozen=True)
class Task:
    line: str
    stage: str
    order_id: int
    start: int
    end: int
    batch: int = 1
    parts: int = 0


@dataclass(frozen=True)
class Slot:
    """Continuous range of valid start times and the cleaning edits it requires."""

    line: str
    stage: str
    first: int
    last: int
    duration: int
    remove: tuple = ()
    add: tuple = ()

    def apply(self, tasks, oid, start, batch=1, parts=0):
        assert self.first <= start <= self.last
        return (
            [t for t in tasks if t not in self.remove]
            + list(self.add)
            + [Task(self.line, self.stage, oid, start, start + self.duration, batch, parts)]
        )


@dataclass
class Booking:
    sequence: list[int]
    booths: dict[int, str]
    # Each entry stores the reservations after one more order was considered.
    history: list[list[Task]]
    missed: list[int]
    score: tuple
    splits: dict[int, tuple]


class Planner:
    def __init__(self, data, overtime=True):
        self.origin = datetime.fromisoformat(data["week_of"])
        self.orders = {o["order_id"]: o for o in data["orders"]}
        self.deadlines = {i: self.minute(o["due"]) + 1440 for i, o in self.orders.items()}
        self.rules = data["rules"]
        self.stages = {l["line"]: l["stage"] for l in data["lines"]}
        self.rates = data["rates"]
        self.clean = {(c["on_the_line"], c["coming_next"]): c["minutes"] for c in data["cleandowns"]}
        self.closures = {line: [] for line in self.stages}
        for d in data["downtime"]:
            self.closures[d["line"]].append((self.minute(d["start"]), self.minute(d["end"])))
        staff = {(s["date"], s["line"], s["shift"]) for s in data["staffing"] if s["people"] > 0}
        self.days = []
        ot = self.rules["overtime"]
        for offset in range(5):
            day = (self.origin + timedelta(days=offset)).date().isoformat()
            opening, closing = self.rules["normal_hours"]
            if overtime and day >= ot["first_date"]:
                closing = ot["until"]
            begin = self.minute(f"{day} {opening}")
            end = self.minute(f"{day} {closing}")
            split = self.minute(f"{day} 14:00")
            self.days.append((begin, end))
            for line in self.stages:
                for shift, a, b in [(1, begin, split), (2, split, end)]:
                    if (day, line, shift) not in staff:
                        self.closures[line].append((a, b))

    def minute(self, stamp):
        return int((datetime.fromisoformat(stamp) - self.origin).total_seconds() // 60)

    def stamp(self, minute):
        return (self.origin + timedelta(minutes=minute)).isoformat(" ", "minutes")

    def changeover(self, prev, following):
        if prev is None or following is None:
            return 0
        metal = self.clean[prev["alloy"], following["alloy"]]
        chemistry = prev["chemistry"] == "chromate" and following["chemistry"] == "chrome-free"
        return max(metal, 45 if chemistry else 0)

    def full_coating_windows(self, tasks):
        limit = self.rules["coating_limit"]
        start, end = self.minute(limit["start"]), self.minute(limit["end"])
        coats = [t for t in tasks if t.stage == "coat" and t.start < end and start < t.end]
        points = sorted({start, end} | {p for t in coats for p in (t.start, t.end) if start < p < end})
        return [
            (a, b)
            for a, b in zip(points, points[1:])
            if sum(t.start <= a < t.end for t in coats) >= limit["maximum"]
        ]

    def duration(self, order, stage, rate):
        minutes = ceil(order["parts"] * 60 / rate["parts_per_hour"])
        return minutes + (EXTRA_SETUP if stage == "coat" and order.get("batch", 1) > 1 else 0)

    def slots(self, tasks, order, stage, *, window=None):
        """Insert in any daily gap, replacing the next job's incoming clean."""
        extra = self.full_coating_windows(tasks) if stage == "coat" else []
        hold = self.rules["quality_hold"]
        for rate in self.rates:
            line = rate["line"]
            if self.stages[line] != stage or rate["format"] != order["format"]:
                continue
            if line == hold["line"] and order["alloy"] == hold["alloy"] and not hold["cleared"]:
                continue
            duration = self.duration(order, stage, rate)
            if duration is None:
                continue
            for opening, closing in self.days:
                if window and (opening >= window[1] or closing < window[0]):
                    continue
                jobs = sorted(
                    (
                        t
                        for t in tasks
                        if t.line == line and t.stage == stage and opening <= t.start < closing
                    ),
                    key=lambda t: t.start,
                )
                for prev, nxt in zip([None] + jobs, jobs + [None]):
                    lo = prev.end if prev else opening
                    hi = nxt.start if nxt else closing
                    if hi - lo < duration:
                        continue
                    remove, add = (), []
                    if stage != "inspect":
                        remove = tuple(
                            t
                            for t in tasks
                            if nxt
                            and t.stage == "clean"
                            and lo <= t.start
                            and t.end <= hi
                            and t.start >= getattr(self, "now", 0)
                            and t.line == line
                            and t.order_id == nxt.order_id
                            and t.batch == nxt.batch
                        )
                        busy = self.closures[line] + [
                            (t.start, t.end) for t in tasks if t.stage == "clean" and t not in remove
                        ]
                        # Earliest preceding clean and latest following clean leave
                        # the widest possible production window for this insertion.
                        before = self.changeover(prev and self.orders[prev.order_id], order)
                        after = self.changeover(order, nxt and self.orders[nxt.order_id])
                        if before:
                            a = next((a for a, b in free(lo, hi, busy) if b - a >= before), None)
                            if a is None:
                                continue
                            lo = a + before
                            add.append(
                                Task(line, "clean", order["order_id"], a, lo, order.get("batch", 1))
                            )
                        if after:
                            b = max((b for a, b in free(lo, hi, busy) if b - a >= after), default=None)
                            if b is None:
                                continue
                            hi = b - after
                            add.append(Task(line, "clean", nxt.order_id, hi, b, nxt.batch))
                    for a, b in free(lo, hi, self.closures[line] + extra):
                        if a + duration <= b:
                            yield Slot(line, stage, a, b - duration, duration, remove, tuple(add))

    def place(self, tasks, order, *, booth=None):
        oid = order["order_id"]
        lot = (order.get("batch", 1), order["parts"])
        release = self.minute(order["available_at"])
        hold = order["hold_hours"]
        dry = 60 * order["dry_hours"]
        inspections = list(self.slots(tasks, order, "inspect"))
        best = None
        has_coat = False
        earliest_ready = None
        for coat in self.slots(tasks, order, "coat"):
            if booth is not None and coat.line != booth:
                continue
            has_coat = True
            if best and coat.first + coat.duration + dry >= best[0]:
                continue
            earliest = max(release, coat.first - 60 * hold) if hold is not None else release
            # Reserve tentative coating cleans so prep cannot double-book the crew.
            tentative = coat.apply(tasks, oid, coat.first)
            for prep in self.slots(tentative, order, "prep", window=(earliest, coat.last)):
                coat_start = max(coat.first, max(prep.first, release) + prep.duration)
                prep_start = min(prep.last, coat_start - prep.duration)
                if coat_start > coat.last or prep_start < release:
                    continue
                wait = coat_start - prep_start - prep.duration
                if hold is not None and wait > 60 * hold:
                    continue
                ready = coat_start + coat.duration + dry
                if earliest_ready is None or ready < earliest_ready:
                    earliest_ready = ready
                for inspect in inspections:
                    start = max(ready, inspect.first)
                    if start > inspect.last:
                        continue
                    finish = start + inspect.duration
                    key = (finish, ready, wait, prep.duration, coat.line, prep.line, inspect.line)
                    if best is None or key < best:
                        best = key
                        candidate = coat.apply(tasks, oid, coat_start, *lot)
                        candidate = prep.apply(candidate, oid, prep_start, *lot)
                        candidate = inspect.apply(candidate, oid, start, *lot)
        if best is None:
            if earliest_ready is not None:
                reason = (
                    f"Earliest inspection readiness found: {self.stamp(earliest_ready)}. "
                    "No remaining inspection window fits the whole batch."
                )
            elif has_coat:
                reason = (
                    "No prep and coating pair fits after material release "
                    f"at {order['available_at']} with cleaning and hold limits."
                )
            else:
                reason = "No compatible coating window long enough this week."
            return tasks, reason
        return candidate, None

    def book(self, sequence, booths, prefix=None, splits=None):
        """Replay only the displaced suffix. Commit an order only if all lots fit."""
        splits = splits or {}
        for oid, sizes in splits.items():
            order = self.orders[oid]
            unit = order["parts_per_kit"] if order["unit"] == "kit" else 1
            if sum(sizes) != order["parts"] or any(n <= 0 or n % unit for n in sizes):
                raise ValueError(f"Invalid lot quantities for #{oid}")
        history = prefix or [[]]
        for oid in sequence[len(history) - 1 :]:
            order = self.orders[oid]
            tasks = history[-1]
            for batch, parts in enumerate(splits.get(oid, (order["parts"],)), 1):
                lot = dict(order, batch=batch, parts=parts)
                placed, error = self.place(tasks, lot, booth=booths.get(oid))
                if error and oid in booths:
                    placed, error = self.place(tasks, lot)
                if error:
                    tasks = history[-1]
                    break
                tasks = placed
            history.append(tasks)
        ends = {}
        for task in history[-1]:
            if task.stage == "inspect":
                ends[task.order_id] = max(ends.get(task.order_id, 0), task.end)
        late = {i: end - self.deadlines[i] for i, end in ends.items() if end > self.deadlines[i]}
        missed = [i for i in sequence if i not in ends or i in late]
        score = (
            len(ends) - len(late),
            len(ends),
            sum(self.orders[i]["parts"] for i in ends),
            -sum(late.values()),
        )
        return Booking(sequence, booths, history, missed, score, splits)

    def repair(self, initial, attempts):
        """Reopen reservations to give blocked work another chance at a full route.

        Keep a small set of distinct partial improvements so a single locally
        attractive move cannot lock us into one particular machine assignment.
        """
        rng = Random(3)  # Repeatable search for an unchanged snapshot.
        options = {}
        for oid in initial.sequence:
            lines = sorted({s.line for s in self.slots([], self.orders[oid], "coat")})
            if len(lines) > 1:
                options[oid] = lines
        flexible = list(options)
        pool = [initial]
        seen = set()
        for _ in range(attempts):
            if not pool[0].missed:
                break
            prior = rng.choice(pool)
            sequence, booths = prior.sequence.copy(), prior.booths.copy()
            first = len(sequence)
            # Try up to three linked displacements. A booth change alone may
            # require releasing another job's prep or inspection time as well.
            for _ in range(rng.randint(1, 3)):
                if flexible and rng.random() < 0.3:
                    oid = rng.choice(flexible)
                    booths[oid] = rng.choice(options[oid])
                    first = min(first, sequence.index(oid))
                    continue
                if rng.random() < 0.6 and prior.missed:
                    src = sequence.index(rng.choice(prior.missed))
                else:
                    src = rng.randrange(len(sequence))
                earlier = rng.random() < 0.7 and src > 0
                dest = rng.randrange(src + 1 if earlier else len(sequence))
                if src != dest:
                    sequence.insert(dest, sequence.pop(src))
                    first = min(first, src, dest)
            if first == len(sequence):
                continue
            trial = self.book(sequence, booths, prior.history[: first + 1])
            if len(pool) >= 20 and trial.score < pool[-1].score:
                continue
            key = frozenset(trial.history[-1])
            if key not in seen:
                seen.add(key)
                pool.append(trial)
                pool.sort(key=lambda item: item.score, reverse=True)
                del pool[20:]
        return pool[0]

    def refine_batches(self, initial, attempts):
        """Try splitting orders in whole sales units, with a fixed seed for reproducibility."""
        rng = Random(1)
        pool = [initial]
        seen = set()
        for _ in range(attempts):
            if not pool[0].missed:
                break
            prior = rng.choice(pool)
            sequence, splits = prior.sequence.copy(), prior.splits.copy()
            first = len(sequence)
            for _ in range(rng.randint(1, 3)):
                oid = rng.choice(prior.missed if prior.missed and rng.random() < 0.45 else sequence)
                src = sequence.index(oid)
                first = min(first, src)
                if rng.random() < 0.45:
                    dest = rng.randrange(len(sequence))
                    sequence.insert(dest, sequence.pop(src))
                    first = min(first, dest)
                else:
                    order = self.orders[oid]
                    count = order["qty"]
                    size = order["parts"] // count
                    n = min(count, rng.choice([2, 2, 2, 3, 4]))
                    if oid in splits and rng.random() < 0.4:
                        splits.pop(oid)
                    elif n > 1:
                        if n == 2:
                            cut = max(1, min(count - 1, round(count * rng.randint(1, 9) / 10)))
                            splits[oid] = (cut * size, (count - cut) * size)
                        else:
                            splits[oid] = tuple(
                                (count // n + int(i < count % n)) * size for i in range(n)
                            )
            trial = self.book(sequence, prior.booths, prior.history[: first + 1], splits)
            if len(pool) >= 16 and trial.score < pool[-1].score:
                continue
            key = frozenset(trial.history[-1])
            if key in seen:
                continue
            seen.add(key)
            pool.append(trial)
            pool.sort(key=lambda b: b.score, reverse=True)
            del pool[16:]
        return self.consolidate(pool[0])

    def consolidate(self, booking):
        """Undo unnecessary splits without losing completions or increasing lateness."""

        def overhead(b):
            # Minutes of extra setup, cleaning and overtime across all lines.
            minutes = 0
            for t in b.history[-1]:
                if t.stage == "clean":
                    minutes += t.end - t.start
                if t.stage == "coat" and t.batch > 1:
                    minutes += EXTRA_SETUP
                minutes += max(0, t.end - max(t.start, t.start // 1440 * 1440 + 1200))
            return minutes

        for oid in reversed(booking.sequence):
            while oid in booking.splits:
                lots = booking.splits[oid]
                options = [(sum(lots),)]
                if len(lots) > 2:
                    options.extend(
                        lots[:i] + (lots[i] + lots[i + 1],) + lots[i + 2 :] for i in range(len(lots) - 1)
                    )
                best = booking
                for merged in options:
                    sizes = booking.splits.copy()
                    if len(merged) == 1:
                        del sizes[oid]
                    else:
                        sizes[oid] = merged
                    prefix = booking.history[: booking.sequence.index(oid) + 1]
                    trial = self.book(booking.sequence, booking.booths, prefix, sizes)
                    if trial.score > best.score or (
                        trial.score == best.score and overhead(trial) <= overhead(best)
                    ):
                        best = trial
                if best is booking:
                    break
                booking = best
        # One final adjacent exchange pass to reduce changeovers and overtime.
        for k in range(len(booking.sequence) - 1):
            sequence = booking.sequence.copy()
            sequence[k], sequence[k + 1] = sequence[k + 1], sequence[k]
            trial = self.book(sequence, booking.booths, booking.history[: k + 1], booking.splits)
            if trial.score > booking.score or (
                trial.score == booking.score and overhead(trial) < overhead(booking)
            ):
                booking = trial
        return booking

    def run(self, *, repair_attempts=SEARCH_LIMIT, batch_attempts=SEARCH_LIMIT):
        """Start in deadline order. Set both attempt counts to zero for the first pass."""
        sequence = sorted(self.orders, key=lambda i: (self.orders[i]["due"], i))
        first = self.book(sequence, {})
        booking = self.repair(first, repair_attempts) if repair_attempts and first.missed else first
        if batch_attempts and booking.missed:
            booking = self.refine_batches(booking, batch_attempts)
        return self.render(booking)

    def render(self, booking):
        sequence = sorted(self.orders, key=lambda i: (self.orders[i]["due"], i))
        tasks = booking.history[-1]
        results = []
        for oid in sequence:
            order = self.orders[oid]
            reason = None
            route = {}
            for t in tasks:
                if t.order_id == oid and t.stage != "clean":
                    if t.stage not in route or route[t.stage].end < t.end:
                        route[t.stage] = t
            finish = None
            status = "unscheduled"
            if route:
                finish = self.stamp(route["inspect"].end)
                status = "on time" if finish[:10] <= order["due"] else "late"
                if status == "late":
                    # Describe the actual bottleneck in this route, not a proof of infeasibility.
                    stage = next(
                        s
                        for s in ("prep", "coat", "inspect")
                        if self.stamp(route[s].end)[:10] > order["due"]
                    )
                    t = route[stage]
                    reason = (
                        f"First stage past due: {stage} on {t.line}, "
                        f"{self.stamp(t.start)} to {self.stamp(t.end)}."
                    )
            else:
                _, reason = self.place(tasks, order)
                reason = reason or "No complete batch allocation found in this pass."
            results.append(
                dict(order_id=oid, due=order["due"], status=status, finish=finish, reason=reason)
            )
        return {
            "orders": results,
            "operations": [
                dict(
                    line=t.line,
                    stage=t.stage,
                    order_id=t.order_id,
                    batch=t.batch,
                    parts=t.parts,
                    start=self.stamp(t.start),
                    end=self.stamp(t.end),
                )
                for t in sorted(tasks, key=lambda t: (t.start, t.line))
            ],
        }


if __name__ == "__main__":
    print(json.dumps(Planner(load_snapshot()).run(), indent=2))
