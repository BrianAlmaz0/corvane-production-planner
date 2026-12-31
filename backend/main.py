"""Local Corvane planning API."""

from fastapi import FastAPI, HTTPException

from .planning import evaluate
from .runs import router
from .scenarios import EXAMPLES, Preview, Scenario, apply, solve
from .snapshot import load_snapshot

app = FastAPI(title="Corvane production planner", version="0.1")
app.include_router(router)


def checked(data, scenario):
    try:
        return apply(data, scenario)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def calculate(data, scenario):
    checked(data, scenario)
    try:
        return solve(data, scenario)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


def against_commitments(current_data, result):
    """Rescore the proposed production times using unchanged customer commitments."""
    orders = {o["order_id"]: o for o in current_data["orders"]}
    rows = []
    for r in result["plan"]["orders"]:
        due = orders[r["order_id"]]["due"]
        status = "unscheduled" if not r["finish"] else "on time" if r["finish"][:10] <= due else "late"
        rows.append(dict(r, due=due, status=status))
    return evaluate(current_data, dict(result["plan"], orders=rows))


def compare(data, preview):
    current = checked(data, preview.current)
    checked(data, preview.proposed)
    before = calculate(data, preview.current)
    after = calculate(data, preview.proposed)
    common, _ = against_commitments(current, after)
    delta = {k: v - before["metrics"][k] for k, v in common.items() if type(v) is int}
    old = {r["order_id"]: r for r in before["shipping"]}
    requests, changed, newly_late, recovered = [], [], [], []
    for row in after["shipping"]:
        oid = row["order_id"]
        previous = old[oid]

        def meets(item):
            return bool(item["finish"] and item["finish"][:10] <= previous["due"])

        if meets(previous) and not meets(row):
            newly_late.append(oid)
        if meets(row) and not meets(previous):
            recovered.append(oid)
        if previous["due"] != row["due"]:
            requests.append(
                dict(
                    row,
                    previous_due=previous["due"],
                    production_met=bool(row["finish"] and row["finish"][:10] <= row["due"]),
                    delivery_confirmed=False,
                )
            )
        if previous["finish"] != row["finish"] or previous["due"] != row["due"]:
            changed.append(
                dict(
                    order_id=oid,
                    customer=row["customer"],
                    before=previous["finish"],
                    after=row["finish"],
                    committed_due=previous["due"],
                    proposed_due=row["due"],
                )
            )
    return dict(
        current=before,
        proposed=after,
        requests=requests,
        changed_orders=changed,
        commitments=dict(
            before=before["metrics"],
            after=common,
            delta=delta,
            newly_late=newly_late,
            recovered=recovered,
        ),
    )


@app.get("/api/snapshot")
def snapshot():
    return dict(load_snapshot(), examples=EXAMPLES)


@app.post("/api/plan")
def plan(scenario: Scenario):
    """Return a validated plan for complete session inputs, including alerts and strategies."""
    return calculate(load_snapshot(), scenario)


@app.get("/api/schedule")
def schedule():
    return plan(Scenario())


@app.get("/api/dashboard")
def dashboard():
    data = load_snapshot()
    result = calculate(data, Scenario())
    return dict(
        week_of=data["week_of"],
        total_orders=len(data["orders"]),
        updates=data["updates"],
        **{k: result[k] for k in ("metrics", "alerts", "strategy", "comparison")},
    )


@app.get("/api/orders")
def orders():
    data = load_snapshot()
    result = calculate(data, Scenario())
    shipping = {s["order_id"]: s for s in result["shipping"]}
    rows = {r["order_id"]: r for r in result["plan"]["orders"]}
    return [
        dict(o, production=rows[o["order_id"]], shipping=shipping[o["order_id"]]) for o in data["orders"]
    ]


@app.get("/api/orders/{order_id}")
def order_detail(order_id: int):
    data = load_snapshot()
    item = next((o for o in data["orders"] if o["order_id"] == order_id), None)
    if not item:
        raise HTTPException(404, "Open order not found")
    result = calculate(data, Scenario())
    return dict(
        item,
        production=next(r for r in result["plan"]["orders"] if r["order_id"] == order_id),
        shipping=next(r for r in result["shipping"] if r["order_id"] == order_id),
        operations=[t for t in result["plan"]["operations"] if t["order_id"] == order_id],
        messages=[m for m in data["updates"] if order_id in m["orders"]],
    )


@app.post("/api/scenarios/compare")
def simulate(preview: Preview):
    """Preview a change without mutating the user's current plan or the source database."""
    return compare(load_snapshot(), preview)
