"""Separate local SQLite journal for approved shop simulations."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field

from .replay import historical
from .rolling import Event, Rolling, initial
from .scenarios import Input, Scenario, apply, solve
from .snapshot import load_snapshot

DB = Path(__file__).with_name("shop.sqlite3")
DEMOS = DB.parent.parent / "frontend" / "src" / "replays"
router = APIRouter(prefix="/api/runs")


class Start(Input):
    week: str
    scenario: Scenario = Field(default_factory=Scenario)
    step: int = Field(default=2, ge=0, le=2)


class Revision(Input):
    version: int = Field(ge=1)
    event: Event


def connect():
    db = sqlite3.connect(DB)
    db.execute("""CREATE TABLE IF NOT EXISTS versions(
        run TEXT, version INTEGER, week TEXT, event TEXT, snapshot TEXT,
        PRIMARY KEY(run,version))""")
    db.execute("CREATE TABLE IF NOT EXISTS inputs(run TEXT PRIMARY KEY, facts TEXT NOT NULL)")
    return db


def store(run, version, week, event, state, facts=None):
    with closing(connect()) as db:
        try:
            with db:
                if facts is not None:
                    db.execute("INSERT INTO inputs VALUES(?,?)", (run, json.dumps(facts)))
                db.execute(
                    "INSERT INTO versions VALUES(?,?,?,?,?)",
                    (run, version, week, json.dumps(event), json.dumps(state)),
                )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "This plan has changed. Reload before applying another revision.")
    return read(run, version)


@router.get("/{run}")
def read(run: str, version: int | None = None):
    with closing(connect()) as db:
        history = [
            {"version": n, "event": json.loads(event)}
            for n, event in db.execute(
                "SELECT version,event FROM versions WHERE run=? ORDER BY version", (run,)
            )
        ]
        if not history:
            raise HTTPException(404, "Unknown simulation.")
        n = version or history[-1]["version"]
        row = db.execute(
            "SELECT week,snapshot FROM versions WHERE run=? AND version=?", (run, n)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Unknown plan version.")
    return dict(run=run, version=n, week=row[0], history=history, **json.loads(row[1]))


@router.post("")
def start(request: Start):
    data = load_snapshot()
    if request.week == data["week_of"]:
        try:
            result = solve(data, request.scenario)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    else:
        path = next((p for p in DEMOS.glob("*.json") if p.stem == request.week), None)
        if not path:
            raise HTTPException(422, "Unknown planning week.")
        data = historical(request.week)
        demo = json.loads(path.read_text())
        stages = demo["stages"]
        result = dict(
            stages[request.step],
            scenario=Scenario().model_dump(mode="json"),
            downtime=demo["data"]["downtime"],
            comparison=[dict(strategy=s["strategy"], **s["metrics"]) for s in stages],
        )
    state = initial(result)
    state["now"] = request.week + " 06:00"
    return store(uuid4().hex, 1, request.week, {"kind": "start", "now": state["now"]}, state, data)


def revise(run, request):
    previous = read(run)
    if previous["version"] != request.version:
        raise HTTPException(409, "Stale plan. Reload and review the latest revision.")
    # Keep staffing, rates and orders consistent between preview and approval.
    with closing(connect()) as db:
        row = db.execute("SELECT facts FROM inputs WHERE run=?", (run,)).fetchone()
    if not row:
        raise HTTPException(409, "Missing initial shop records. Start a new simulation.")
    data = json.loads(row[0])
    try:
        data = apply(data, Scenario.model_validate(previous["result"]["scenario"]))
        state = {k: v for k, v in previous.items() if k not in ("run", "version", "week", "history")}
        return previous["week"], Rolling(data, state, request.event).run()
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/{run}/preview")
def preview(run: str, request: Revision):
    return revise(run, request)[1]


@router.post("/{run}/approve")
def approve(run: str, request: Revision):
    week, state = revise(run, request)
    return store(run, request.version + 1, week, request.event.model_dump(), state)
