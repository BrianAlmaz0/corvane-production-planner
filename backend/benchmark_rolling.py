"""Reproduce the three rolling policies on six replays and the January plan."""

import csv
import json
from time import perf_counter

from .planning import RESULTS
from .replay import historical
from .rolling import Event, Rolling, initial
from .runs import DEMOS
from .scenarios import Scenario, solve
from .snapshot import load_snapshot


def examples():
    for path in sorted(DEMOS.glob("*.json")):
        data = historical(path.stem)
        stage = json.loads(path.read_text())["stages"][-1]
        yield data, dict(stage, scenario=Scenario().model_dump(mode="json"), downtime=data["downtime"])
    data = load_snapshot()
    yield data, solve(data, Scenario())


def benchmark():
    for data, result in examples():
        for day in (0, 2, 4):
            p = Rolling(data, initial(result), Event(kind="replan", now=data["week_of"] + " 06:00"))
            now = p.stamp(day * 1440 + 600)
            start = perf_counter()
            line = next(
                l
                for l in ("B1", "B2", "B3")
                if not any(d["line"] == l and d["start"] <= now < d["end"] for d in result["downtime"])
            )
            event = Event(
                kind="breakdown", line=line, now=now, until=p.stamp(day * 1440 + 960), decision="repeat"
            )
            outcome = Rolling(data, initial(result), event).run()
            elapsed = round(perf_counter() - start, 3)
            for row in outcome["result"]["comparison"]:
                yield [
                    now,
                    line,
                    row["strategy"],
                    len(data["orders"]),
                    row["on_time"],
                    row["completed"],
                    row["parts"],
                    row["overtime_minutes"],
                    elapsed,
                ]


if __name__ == "__main__":
    RESULTS.mkdir(exist_ok=True)
    with (RESULTS / "rolling_comparison.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "breakdown",
                "line",
                "policy",
                "orders",
                "on_time",
                "finished",
                "inspected_parts",
                "overtime_line_minutes",
                "total_search_seconds",
            ]
        )
        for row in benchmark():
            writer.writerow(row)
            stream.flush()
