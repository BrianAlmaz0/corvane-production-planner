"""Pure, session-independent scenarios. The browser owns accepted vs preview inputs."""

import json
from copy import deepcopy
from datetime import date, datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from .expedite import targeted
from .planning import candidates, select
from .snapshot import load_snapshot
from .validation import validate


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Outage(Input):
    line: str
    start: datetime
    end: datetime

    @model_validator(mode="after")
    def check(self):
        if any(t.tzinfo or t.second or t.microsecond for t in (self.start, self.end)):
            raise ValueError("Use shop-local timestamps with minute precision")
        if self.start >= self.end:
            raise ValueError("Outage end must follow its start")
        return self


class Scenario(Input):
    deadlines: dict[int, date] = Field(default_factory=dict)
    outages: list[Outage] = Field(default_factory=list, max_length=40)
    overtime: StrictBool = True


class Preview(Input):
    current: Scenario = Field(default_factory=Scenario)
    proposed: Scenario


def apply(data, scenario):
    data = deepcopy(data)
    week = date.fromisoformat(data["week_of"])
    end = week + timedelta(days=5)
    orders = {o["order_id"]: o for o in data["orders"]}
    lines = {line["line"] for line in data["lines"]}
    for oid, due in scenario.deadlines.items():
        if oid not in orders or not week <= due < end:
            raise ValueError(f"Use an open order and a date in the planning week for #{oid}")
        orders[oid]["due"] = due.isoformat()
    for outage in scenario.outages:
        if (
            outage.line not in lines
            or outage.start.date() < week
            or outage.end > datetime.combine(end, datetime.min.time())
        ):
            raise ValueError("Use a known machine and an outage inside the planning week")
        data["downtime"].append(
            dict(
                line=outage.line,
                reason="Scenario outage",
                start=outage.start.isoformat(" ", "minutes"),
                end=outage.end.isoformat(" ", "minutes"),
            )
        )
    return data


HERE = Path(__file__).parent
CACHE = HERE / ".plans"
VERSION = sha256(
    b"".join(
        (HERE / name).read_bytes()
        for name in ("scheduler.py", "planning.py", "validation.py", "scenarios.py", "expedite.py")
    )
).digest()
locks = [Lock() for _ in range(32)]


@lru_cache(maxsize=32)
def _solve(encoded, overtime):
    data = json.loads(encoded)
    key = sha256(VERSION + encoded.encode() + bytes([overtime])).hexdigest()
    path = CACHE / (key + ".json")
    with locks[int(key[:2], 16) % len(locks)]:
        if path.exists():
            try:
                result = json.loads(path.read_text())
                if not validate(data, result["plan"], overtime):
                    return result
            except (ValueError, TypeError, KeyError):
                pass
        targets = tuple(o["order_id"] for o in data["orders"] if o["due"] < o["original_due"])
        plans = list(candidates(data, overtime))
        if targets:
            plans.extend(targeted(data, overtime, targets))
        result = select(data, plans, overtime, targets=targets)
        CACHE.mkdir(exist_ok=True)
        with NamedTemporaryFile(mode="w", dir=CACHE, delete=False) as f:
            json.dump(result, f)
        Path(f.name).replace(path)
        return result


def solve(data, scenario):
    adjusted = apply(data, scenario)
    result = _solve(json.dumps(adjusted, sort_keys=True), scenario.overtime)
    return dict(result, scenario=scenario.model_dump(mode="json"), downtime=adjusted["downtime"])


EXAMPLES = {
    "current": Scenario(),
    "halvard": Scenario(deadlines={4110: "2027-01-12"}),
    "outage": Scenario(outages=[dict(line="B1", start="2027-01-11 08:00", end="2027-01-11 14:00")]),
    "regular": Scenario(overtime=False),
}


def warm(name):
    result = solve(load_snapshot(), EXAMPLES[name])
    print(
        name, result["metrics"], next(o for o in result["shipping"] if o["order_id"] == 4110), flush=True
    )


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(max_workers=4) as pool:
        list(pool.map(warm, EXAMPLES))
