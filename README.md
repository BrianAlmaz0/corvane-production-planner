# Corvane production planner

A weekly scheduling tool for a flight-parts finishing shop. Tessa, the planner, can see which orders are at risk, trace a batch across eight machines, and test a rush request or breakdown before changing the schedule.

For January 11–15, 2027, the first pass schedules **16 of 22 orders on time**. Reordering whole jobs gets to **20**, and splitting work into smaller lots gets to **22**. An order counts as on time when every lot finishes inspection by the due date. Carrier pickup and customer delivery remain estimates.

![Weekly overview showing projected completions, the machine schedule and planning updates](docs/overview.png)

## Run locally

Use Python 3.11+ and Node.js 22.12+ with npm. The sample database is included. Start both terminals in the repository root.

**Terminal 1 — FastAPI**

```sh
python3 -m venv backend/.venv
source backend/.venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m backend.scenarios
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8432
```

The fourth command precomputes the four demo scenarios. Allow a few minutes on the first run. You can skip it and let the API calculate plans on demand. On Windows, use `py` to create the environment and `backend\.venv\Scripts\Activate.ps1` to activate it in PowerShell.

**Terminal 2 — React**

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [the planner](http://127.0.0.1:5173). Stop each service with Ctrl+C.

## Three decisions to explore

1. **Can Halvard have order #4110 by Tuesday?** On Overview, select **Simulate** beside the request and run the simulation. The proposed plan finishes #4110 on Monday evening but pushes #4116 and #4137 past their deadlines. Discard the preview to keep the existing commitments.
2. **When does splitting a batch help?** Select November 9–13 in the date menu. Compare **First pass**, **Whole orders** and **Batch splitting**. In Orders, search for #3621. Splitting 80 pins into lots of 27, 27 and 26 brings the final inspection forward from Tuesday at 08:26 to Monday at 21:55.
3. **What if a booth fails midweek?** Return to January, select **Start simulation** → **Wed 10 AM** → **Report disruption**. Leave B1 unavailable until 16:00. Choose **Repeat preparation** and **Simulate impact**. Compare the revised timeline, then discard or approve it. **Plan history** lets you revisit earlier versions.

## Explore the project

- [Results and before-and-after schedules](results/) for the January plan, six historical workloads and 21 breakdown simulations
- [Design decisions](docs/design.md) covering source conflicts, scheduling constraints, scoring and limitations
- [API guide](backend/API.md) and [interactive API documentation](http://127.0.0.1:8432/docs)
- [Original exercise](docs/exercise.md), [shop description](the-shop.md) and [source data inventory](data/tables.csv)

## Verify

With the Python environment active, run these commands from the repository root. The API smoke check and browser tests require the running services. The browser tests use Google Chrome.

```sh
python -m unittest discover -s backend/tests
python -m backend.check_api
cd frontend
npm run build
npm test
```
