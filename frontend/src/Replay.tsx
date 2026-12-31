import type { Result, Snapshot, Outage } from "./model";

type Replay = {
  data: Snapshot & { downtime: Outage[] };
  stages: Pick<Result, "plan" | "metrics" | "strategy" | "shipping">[];
};
const files = import.meta.glob<string>("./replays/*.json", {
  query: "?raw",
  import: "default",
  eager: true,
});
export const replays = new Map(
  Object.values(files).map((raw) => {
    const demo: Replay = JSON.parse(raw);
    return [demo.data.week_of, demo];
  }),
);
const names = ["First pass", "Whole orders", "Batch splitting"];
const descriptions = [
  "Start with the earliest deadlines. Find available machines for prep, coating and inspection.",
  "Try different order sequences and coating lines to fit more work. Keep each order together.",
  "If orders still miss deadlines, try smaller lots. The last lot must pass inspection by the due date.",
];
export function replayResult(demo: Replay, index: number): Result {
  return {
    ...demo.stages[index],
    strategy: names[index],
    downtime: demo.data.downtime,
    scenario: { deadlines: {}, outages: [], overtime: true },
    comparison: demo.stages.map((s, i) => ({
      ...s.metrics,
      strategy: names[i],
    })),
  };
}
export function ReplaySteps({
  demo,
  index,
  choose,
}: {
  demo: Replay;
  index: number;
  choose: (i: number) => void;
}) {
  return (
    <section className="panel replay">
      <h2>How the schedule was built</h2>
      <p>
        Real orders due this week, simulated production. Select a step to see
        its schedule.
      </p>
      <div className="steps">
        {demo.stages.map(({ metrics }, i) => (
          <button key={i} aria-pressed={index === i} onClick={() => choose(i)}>
            <b>
              {i + 1}. {names[i]}
            </b>
            <span>
              {metrics.on_time} of {demo.data.orders.length} on time ·{" "}
              {metrics.completed} finished
            </span>
          </button>
        ))}
      </div>
      <p aria-live="polite">{descriptions[index]}</p>
    </section>
  );
}
