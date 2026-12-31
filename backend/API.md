# Corvane planning API

From the repository root with Python 3.11 or later, run the following commands. The warm-up computes four examples and can take several minutes. It is optional.

```sh
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
backend/.venv/bin/python -m backend.scenarios
backend/.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8432
```

[Explore the API locally](http://127.0.0.1:8432/docs). Use another terminal for the smoke checks and unit tests.

```sh
backend/.venv/bin/python -m backend.check_api
backend/.venv/bin/python -m unittest discover -s backend/tests
```

| Route | Purpose |
|---|---|
| GET /api/snapshot | Source facts, restrictions, review messages and example inputs |
| GET /api/dashboard | Starting metrics, alerts and strategy results |
| GET /api/schedule | Full starting plan and shipping estimates |
| GET /api/orders | Open orders with starting completion estimates |
| GET /api/orders/{order_id} | One order's operations, pickup and source messages |
| POST /api/plan | Validated plan for a complete set of session inputs |
| POST /api/scenarios/compare | Current and proposed plans, deadline requests, affected orders and changes against fixed commitments |

## Preview an earlier date

```sh
curl -s http://127.0.0.1:8432/api/scenarios/compare \
  -H 'Content-Type: application/json' \
  -d '{"current":{},"proposed":{"deadlines":{"4110":"2027-01-12"}}}'
```

Each scenario is a **complete** set of overrides. Defaults are no deadline changes, no extra outages and overtime enabled only where permitted. The following example combines two changes.

```json
{
  "overtime": false,
  "outages": [{"line":"B1","start":"2027-01-11 08:00","end":"2027-01-11 14:00"}]
}
```

Use local minute timestamps and the supplied Monday–Friday horizon. The pre-week endpoints above rebuild the whole week. Use the simulation endpoints below to lock work in progress. Earlier deadlines get explicit priority for production completion, then normal plant objectives decide ties. A pickup estimate cannot confirm delivery. In the comparison, commitments.after uses the current dates for both schedules. proposed.metrics uses the proposed dates.

The client keeps accepted inputs and preview inputs separate. To apply, retain proposed.scenario and use it as current for the next preview. To discard, keep current. To reset, submit {} to POST /api/plan. The pre-week GET routes describe the starting snapshot. The source database stays read-only. No endpoint contacts customers or books freight.

Cold scenarios run the full search synchronously. Allow a long request timeout. Matching inputs reuse a memory cache and local files in backend/.plans, keyed by the snapshot, settings and planner source. Restart the service after code changes. The cache is disposable and ignored by Git. This is a local demo with no authentication.

## Midweek simulations

| Route | Purpose |
|---|---|
| POST /api/runs | Start a run with a Monday `week`, optional January `scenario` or historical `step` from 0 to 2 |
| GET /api/runs/{run} | Read the latest approved state and event list. Add `?version=1` to view a prior plan |
| POST /api/runs/{run}/preview | Apply the event in memory and return the proposed state |
| POST /api/runs/{run}/approve | Recompute the proposal from the same stored inputs and append an approved version |

Send the same revision body to preview and approve. Use the latest approved version. A stale revision returns HTTP 409 and invalid shop events return HTTP 422.

```json
{
  "version": 1,
  "event": {
    "kind": "breakdown",
    "line": "B1",
    "now": "2027-01-13 10:00",
    "until": "2027-01-13 16:00",
    "decision": "repeat"
  }
}
```

All times are shop-local. A running production interruption requires `hold`, `resume`, `restart` or `repeat`. Review requires order and batch. Use the local OpenAPI schema for accepted fields. Each run has independent source facts and an append-only version history in `backend/shop.sqlite3`. Run IDs are for local convenience. Keep the demo on localhost.
