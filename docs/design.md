# Planning decisions

## What Tessa needs to decide

The [shop description](../the-shop.md) identifies two recurring problems. Friday planning takes hours, and a disruption can make that plan obsolete. Overview puts projected on-time orders, inspected parts and overtime beside the machine timeline. An order opens its production route. A machine opens its rates, downtime and assigned work. Changes stay in preview until the planner accepts them.

The exercise targets 95% on-time shipments. Among 253 shipped orders due in Q4 2026, 205 met the current due date using the internal shipped date. That matches the reported 81%. Measuring against the original date gives 185, and using carrier pickup against the current date gives 139. For planning, final inspection serves as the earliest time the shop can consider an order ready. Late and unscheduled orders stay in the denominator. January needs 21 of 22 on time to reach 95%.

Transport estimates use the next weekday 05:00 pickup and the customer’s rounded Q4 average transit time. Halvard measures delivery. Tessa still needs carrier confirmation before promising Tuesday delivery, even if production finishes Monday.

## From source records to a schedule

[Snapshot loading](../backend/snapshot.py) opens the supplied SQLite database read-only. Product format and the line-rate table determine compatible machines. Kits convert to parts for timing. January estimates use Q4 parts processed per hour of run and setup time, with the published rate as a fallback. Durations round up to whole minutes.

Confirmed inbox changes are applied explicitly. An ambiguous message stays visible so Tessa can follow up without silently changing a commitment.

| Evidence | Planning decision |
|---|---|
| Stock and inbox #9117, #9137 | Masked parts arrive Tue 08:00. Stainless castings arrive Wed 10:00. Apply to the matching raw stock only. |
| Inbox #9136 | Set #4116 to 135 parts, retaining 100 as the original quantity. |
| Inbox #9147 supersedes #9132, downtime table | Block P1 Wed 06:00–14:00 and I2 Wed 06:00–10:00. |
| Inbox #9133 | B2 cannot process steel until quality signs off. Keep it blocked by default. Thu noon is the expected release, subject to confirmation. Stainless is allowed. |
| Inbox #9138, #9144 | Overtime starts Wed at the earliest. From Thu 14:00 through close, at most two coating lines may run simultaneously. |
| Inbox #9140, #9141 | Keep #4137 active pending cancellation confirmation. Flag both Larkmoor latch orders #4131 and #4143 for clarification. Leave dates unchanged. |
| Inbox #9143, #9134 | Preview Halvard's request before accepting. Treat the Fri 18:00 finish as a preference. |

## Scheduling and validation

1. [Reserve a complete route](../backend/scheduler.py). Start with the earliest due date. Find a compatible coating window, fit preparation after material release and within the maximum wait, then find inspection capacity after drying. Reserve changeovers on both the machine and the shared cleaning crew.
2. [Improve the sequence](../backend/planning.py). Try alternative order positions and booth assignments, then split missed work into smaller lots where helpful. The planner also tries starting sequences based on scarce capacity, material grouping and customer priority.
3. [Audit the candidates](../backend/validation.py). Check line and labor conflicts, material timing, cleaning, hold limits, drying and quantities. Rank feasible candidates by on-time orders, finished orders, parts and priority commitments, then lower overtime and cleaning. A requested expedite receives explicit priority in its preview. Show displaced commitments beside it.

The search uses a fixed seed and a bounded number of attempts so a scenario can be reproduced. It can miss feasible solutions. The [comparison files](../results/) show the benefit and cost of each strategy on the same inputs.

**Shop assumptions.** A lot stays in whole kits or parts. Splitting permits overlapping stages, with 16 minutes of extra setup per additional coating run. All lots must finish before the order is ready. Machines start each day clean. Prep and coating changeovers use the greater of the directional alloy cleaning time and the 45-minute chromate-to-chrome-free minimum when applicable. Drying happens off the line. These assumptions need shop confirmation before deployment.

## Midweek replanning

[Rolling scheduling](../backend/rolling.py) assumes the approved plan ran until the simulated clock. Operations that have finished stay locked. Running operations continue unless an event affects them. Work starting exactly at the clock is adjustable. A lot that has started keeps its identity, quantities and completed stages.

An interrupted lot can resume its remaining minutes on the same machine, restart its operation, repeat preparation or wait for review. Tessa must confirm the recovery choice. Expired preparation triggers a hold. Interrupted cleaning receives no partial credit. Staffing reductions must accommodate running coats. A delay crossing a machine closure or shift needs an interruption decision.

The engine compares retaining feasible reservations, refitting displaced lots and searching up to 140 alternatives. After production and priority targets, it prefers changing fewer orders before reducing overtime and cleaning. It checks the revised plan against frozen history, remaining capacity and route constraints.

## Architecture and limits

React and TypeScript share the current plan across views. FastAPI keeps scheduling rules in Python so the interface, tests and offline comparisons use the same engine. Pre-week scenarios use a local calculation cache. The January workspace keeps its accepted scenario in the browser tab.

[Simulation runs](../backend/runs.py) capture source facts and approved versions in a separate local SQLite journal. Previews do not create revisions. Version checks prevent a stale preview from overwriting a newer approval. The browser keeps a resume link for the latest simulation per week.

This is a local, single-planner demo. A deployment would need live operation records, shop-approved interruption rules, authenticated access and a background worker for longer searches. The historical weeks start empty and do not carry work forward from the previous week.
