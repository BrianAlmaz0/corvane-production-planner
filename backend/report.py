"""Refresh the production recommendation and matched scenario exports."""

import csv

from .main import Preview, compare
from .planning import RESULTS, export
from .scenarios import EXAMPLES, solve
from .snapshot import load_snapshot

if __name__ == "__main__":
    data = load_snapshot()
    export(solve(data, EXAMPLES["current"]))
    path = RESULTS / "scenario_comparison.csv"
    with path.open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "scenario",
                "on_time_current_deadlines",
                "on_time_proposed_deadlines",
                "completed",
                "parts",
                "at_risk",
                "overtime_line_minutes",
                "cleaning_minutes",
                "newly_late",
                "recovered",
                "4110_finish",
            ]
        )
        for name, scenario in EXAMPLES.items():
            result = compare(data, Preview(proposed=scenario))
            proposed = result["proposed"]
            metrics = proposed["metrics"]
            commitments = result["commitments"]
            halvard = next(o for o in proposed["plan"]["orders"] if o["order_id"] == 4110)
            writer.writerow(
                [
                    name,
                    commitments["after"]["on_time"],
                    metrics["on_time"],
                    metrics["completed"],
                    metrics["parts"],
                    metrics["at_risk"],
                    metrics["overtime_minutes"],
                    metrics["cleaning_minutes"],
                    commitments["newly_late"],
                    commitments["recovered"],
                    halvard["finish"],
                ]
            )
