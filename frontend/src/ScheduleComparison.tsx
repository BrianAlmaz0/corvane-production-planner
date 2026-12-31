import { duration, type Result } from "./model";

const steps: Record<string, string> = {
  "First pass": "First pass",
  "Whole orders": "Reorder whole orders",
  "Deadline first": "Allow batch splitting",
  "Batch splitting": "Allow batch splitting",
};
const priorities: Record<string, string> = {
  "Deadline first": "Earliest due dates first",
  "Scarce capacity": "Fewest compatible booths first",
  "Material grouping": "Similar materials together",
  "Customer priority": "Tier A customers, then rush orders within each group",
};
const expedite: Record<string, string> = {
  "Requested orders first": "First pass",
  "Requested orders repaired": "Reorder whole orders",
  "Requested orders split": "Allow batch splitting",
};

export function ScheduleComparison({
  result,
  total,
}: {
  result: Result;
  total: number;
}) {
  const rows = result.comparison;
  const strategies = rows.filter((c) => c.strategy in priorities);
  const showStrategies = strategies.length > 1;
  const selectedInStrategies = showStrategies && result.strategy in priorities;

  function table(
    title: string,
    column: string,
    description: string,
    items: typeof rows,
    labels: Record<string, string> = {},
    mark = true,
  ) {
    if (!items.length) return null;
    return (
      <section className="panel">
        <div className="bar">
          <div>
            <h2>{title}</h2>
            <p className="comparisonHint">{description}</p>
          </div>
        </div>
        <div className="scroll">
          <table aria-label={title}>
            <thead>
              <tr>
                {[
                  column,
                  "On time",
                  "Late",
                  "Unscheduled",
                  "Parts",
                  "Overtime",
                  "Cleaning",
                ].map((t) => (
                  <th key={t} scope="col">
                    {t}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map((c) => (
                <tr key={c.strategy}>
                  <td>
                    {labels[c.strategy] ?? c.strategy}{" "}
                    {mark && result.strategy === c.strategy && (
                      <span className="badge">Selected</span>
                    )}
                    {column === "Strategy" && (
                      <p className="comparisonHint">{priorities[c.strategy]}</p>
                    )}
                  </td>
                  <td>{c.on_time}</td>
                  <td>{c.completed - c.on_time}</td>
                  <td>{total - c.completed}</td>
                  <td>{c.parts}</td>
                  <td>{duration(c.overtime_minutes)}</td>
                  <td>{duration(c.cleaning_minutes)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    );
  }
  return (
    <>
      {table(
        "Optimization improvements",
        "Step",
        "Start with the earliest deadlines, then adjust the sequence and try smaller batches.",
        rows.filter((c) => c.strategy in steps),
        steps,
        !selectedInStrategies,
      )}
      {showStrategies &&
        table(
          "Strategy comparison",
          "Strategy",
          "Each strategy gives different orders first choice of machine time. Deadline first uses the final step above.",
          strategies,
        )}
      {table(
        "Rush request",
        "Step",
        "These plans reserve capacity for the requested orders first.",
        rows.filter((c) => c.strategy in expedite),
        expedite,
      )}
      {table(
        "Replanning comparison",
        "Approach",
        "Compare ways to reschedule the remaining work after a disruption.",
        rows.filter(
          (c) =>
            !(
              c.strategy in steps ||
              c.strategy in priorities ||
              c.strategy in expedite
            ),
        ),
      )}
      <p className="ruleNote">
        Late orders finish after their due date. Unscheduled orders have no
        complete route through final inspection this week.
      </p>
    </>
  );
}
