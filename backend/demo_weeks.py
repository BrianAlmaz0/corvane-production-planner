"""Build read-only UI examples from the six workloads in week_comparison.csv."""

import json
from datetime import date, timedelta
from itertools import islice

from .planning import candidates, select
from .replay import ROOT, historical


def replay(week):
    data = historical(week)
    # Only compare the deadline-first sequence at each of its three stages.
    stages = []
    for name, plan in islice(candidates(data), 3):
        result = select(data, [(name, plan)])
        stages.append({key: result[key] for key in ("strategy", "metrics", "shipping", "plan")})
    snapshot = {key: data[key] for key in ("week_of", "orders", "lines", "rates", "downtime")}
    snapshot.update(updates=[], examples={}, rules={"overtime": data["rules"]["overtime"]})
    return dict(data=snapshot, stages=stages)


if __name__ == "__main__":
    output = ROOT / "frontend" / "src" / "replays"
    output.mkdir(parents=True, exist_ok=True)
    for n in range(6):
        week = (date(2026, 11, 9) + timedelta(weeks=n)).isoformat()
        demo = replay(week)
        print(
            week,
            [(s["metrics"]["on_time"], s["metrics"]["completed"]) for s in demo["stages"]],
            flush=True,
        )
        (output / f"{week}.json").write_text(json.dumps(demo, separators=(",", ":")) + "\n")
