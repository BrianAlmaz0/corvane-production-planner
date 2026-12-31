# Schedule comparisons

## January 11–15, 2027

Each strategy uses the same 22 orders, material arrivals, staffing and downtime. The deadline-first sequence is shown at three stages. An order only counts as finished once the entire quantity passes inspection.

| Stage | On time | Finished | Parts finished | Overtime across lines |
|---|---:|---:|---:|---:|
| [First pass](baseline.csv) | 16 | 19 | 2,167 | 11h 17m |
| [Resequence whole orders](revised_schedule.csv) | 20 | 21 | 2,449 | 11h 10m |
| [Allow batch splitting](batch_schedule.csv) | 22 | 22 | 2,584 | 9h 04m |

[Compare all six candidates](strategy_comparison.csv) or [inspect the selected machine schedule](recommended_schedule.csv). The batch schedule includes customer names and due dates. The machine schedule lists the selected operations by line and time. Cleaning rows have zero parts. Sum inspection rows only to count parts once.

[Scenario comparison](scenario_comparison.csv) shows the original plan, Halvard's earlier deadline, a six-hour B1 outage and a week without overtime. The two on-time columns distinguish current commitments from proposed dates.

## Historical workloads

[Week-by-week comparison](week_comparison.csv) pairs whole-order scheduling and batch splitting on the same workloads. Across the six 2026 weeks, on-time production rises from **108 to 112 of 113 orders**. The January row pair is separate. On December 14–18, splitting finishes one additional order, but it still misses the deadline.

These simulations group shipped orders by due week. Each week starts empty, with materials assumed available at 06:00 on Monday or the order entry date, whichever comes later. They use recorded staffing and downtime, rates from the prior 90 days and optional overtime through 22:00 on all five days. Actual historical production and delivery can differ.

## Midweek breakdowns

[Breakdown results](rolling_comparison.csv) cover 21 independent simulations. Each of the seven weeks is tested on Monday, Wednesday and Friday from 10:00 to 16:00. The test uses B1 when available and otherwise selects another booth. Interrupted production receives approval to repeat preparation. The 405 order instances count each workload three times.

| Approach | On time | Finished | Inspected parts |
|---|---:|---:|---:|
| Keep feasible lots in place | 375 | 378 | 40,007 |
| Also refit displaced lots | 379 | 395 | 41,540 |
| Optimize remaining work | 385 | 398 | 41,980 |

Midweek throughput includes inspected lots from partially finished orders. On-time and finished counts still require every lot. Search time is recorded once per disruption and repeated on its three rows.

## Reproduce the comparisons

From the repository root with the [Python environment](../README.md#run-locally) active, run the following commands.

| Command | Output |
|---|---|
| `python -m backend.report` | Strategy and scenario comparisons, recommended machine schedule |
| `python -m backend.replay` | Weekly comparison and January batch schedule |
| `python -m backend.demo_weeks` | Six interactive replay files under `frontend/src/replays/` |
| `python -m backend.benchmark_rolling` | Breakdown comparison using those replay files and January |

The baseline and whole-order CSVs are saved snapshots of the first two candidates. The strategy comparison reports their current metrics.
