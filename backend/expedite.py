"""Give requested production dates precedence only in an explicit expedite simulation."""

from .scheduler import SEARCH_LIMIT, Planner


class ExpeditePlanner(Planner):
    def __init__(self, data, overtime, targets):
        super().__init__(data, overtime)
        self.targets = targets

    def book(self, *args, **kwargs):
        booking = super().book(*args, **kwargs)
        last = {}
        for op in booking.history[-1]:
            if op.stage == "inspect" and op.order_id in self.targets:
                last[op.order_id] = max(last.get(op.order_id, 0), op.end)
        met = sum(end <= self.deadlines[i] for i, end in last.items())
        booking.score = (met, *booking.score)
        return booking


def targeted(data, overtime, targets):
    p = ExpeditePlanner(data, overtime, targets)
    sequence = sorted(p.orders, key=lambda i: (i not in targets, p.orders[i]["due"], i))
    booking = p.book(sequence, {})
    results = [("Requested orders first", p.render(booking))]
    booking = p.repair(booking, SEARCH_LIMIT)
    results.append(("Requested orders repaired", p.render(booking)))
    if booking.missed:
        results.append(("Requested orders split", p.render(p.refine_batches(booking, SEARCH_LIMIT))))
    return results
