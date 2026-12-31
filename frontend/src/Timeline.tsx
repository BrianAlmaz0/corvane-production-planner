import { useState } from "react";
import { ArrowUpRight, ChevronLeft, ChevronRight } from "lucide-react";
import {
  clock,
  weekDates,
  days,
  labels,
  type Result,
  type Snapshot,
  type Operation,
} from "./model";

type Props = {
  data: Snapshot;
  result: Result;
  now?: string;
  full: boolean;
  open: (id: number) => void;
  expand: () => void;
  machine: (id: string) => void;
};
export function Timeline({
  now,
  data,
  result,
  full,
  open,
  expand,
  machine,
}: Props) {
  const dates = weekDates(data.week_of);
  const [focus, setFocus] = useState(-1);
  const [tip, setTip] = useState<{
    op: Operation;
    x: number;
    y: number;
  } | null>(null);
  const indices = focus < 0 ? [0, 1, 2, 3, 4] : [focus];
  const tasks: Operation[] = [
    ...result.plan.operations,
    ...result.downtime.map((d) => ({
      ...d,
      order_id: 0,
      stage: "down",
      batch: 0,
      parts: 0,
    })),
  ];
  const selected = data.orders.find((o) => o.order_id === tip?.op.order_id);
  const lines = [...data.lines].sort(
    (a, b) =>
      ["prep", "coat", "inspect"].indexOf(a.stage) -
        ["prep", "coat", "inspect"].indexOf(b.stage) ||
      a.line.localeCompare(b.line),
  );
  return (
    <section
      className={
        "panel timeline " + (now ? "shopTimeline " : "") + (full ? "full" : "")
      }
    >
      <div className="bar wrap">
        <h2>{full ? "Machine timeline" : "Production schedule"}</h2>
        <div className="flex items-center gap-2">
          {focus >= 0 && (
            <>
              <button
                className="icon"
                aria-label="Previous day"
                disabled={!focus}
                onClick={() => setFocus(focus - 1)}
              >
                <ChevronLeft />
              </button>
              <b>
                {days[focus]} {Number(dates[focus].slice(-2))}
              </b>
              <button
                className="icon"
                aria-label="Next day"
                disabled={focus === 4}
                onClick={() => setFocus(focus + 1)}
              >
                <ChevronRight />
              </button>
            </>
          )}
          <div className="segment">
            <button aria-pressed={focus < 0} onClick={() => setFocus(-1)}>
              Week
            </button>
            <button aria-pressed={focus >= 0} onClick={() => setFocus(0)}>
              Day
            </button>
          </div>
          {!full && (
            <button
              className="icon"
              title="Open full schedule"
              aria-label="Open full schedule"
              onClick={expand}
            >
              <ArrowUpRight />
            </button>
          )}
        </div>
      </div>
      <div className="scroll">
        <div
          className={"gridChart " + (focus >= 0 ? "daily" : "")}
          style={{
            gridTemplateColumns:
              "var(--machine) repeat(" + indices.length + ", 1fr)",
          }}
        >
          <span className="th machine">Machine</span>
          {focus < 0 ? (
            indices.map((i) => (
              <button key={i} onClick={() => setFocus(i)} className="th">
                {days[i]} <strong>{Number(dates[i].slice(-2))}</strong>
              </button>
            ))
          ) : (
            <div className="hours th">
              {Array.from({ length: 8 }, (_, i) => (
                <span key={i}>{(i * 2 + 6 + "").padStart(2, "0")}:00</span>
              ))}
            </div>
          )}
          {lines.map((l) => (
            <div className="contents" key={l.line}>
              <button className="machine" onClick={() => machine(l.line)}>
                <strong className={l.stage}>{l.line}</strong>
                {l.name}
              </button>
              {indices.map((i) => (
                <div key={i} className="cell">
                  {dates[i] < data.rules.overtime.first_date ||
                  !result.scenario.overtime ? (
                    <div className="closed" title="Overtime unavailable" />
                  ) : (
                    <div
                      className="extra"
                      title="Permitted overtime · 20:00–22:00"
                    />
                  )}
                  {now && dates[i] === now.slice(0, 10) && (
                    <div
                      className="shopClock"
                      title={"Shop time " + now}
                      style={{
                        left:
                          Math.min(100, Math.max(0, (clock(now) - 6) * 6.25)) +
                          "%",
                      }}
                    />
                  )}
                  {tasks
                    .filter(
                      (t) =>
                        t.line === l.line &&
                        t.start.slice(0, 10) <= dates[i] &&
                        t.end.slice(0, 10) >= dates[i],
                    )
                    .map((t, j) => {
                      const a = Math.max(
                        6,
                        t.start.slice(0, 10) < dates[i] ? 6 : clock(t.start),
                      );
                      const b = Math.min(
                        22,
                        t.end.slice(0, 10) > dates[i] ? 22 : clock(t.end),
                      );
                      if (b <= a) return null;
                      const status =
                        !now || !t.order_id
                          ? ""
                          : t.record
                            ? "interrupted"
                            : t.end <= now
                              ? "completed"
                              : t.start < now
                                ? "running"
                                : t.moved
                                  ? "moved"
                                  : "";
                      const desc =
                        (status ? status + " · " : "") +
                        labels[t.stage] +
                        " " +
                        (t.order_id
                          ? "#" + t.order_id + " · Lot " + t.batch
                          : t.reason) +
                        " · " +
                        t.start.slice(11, 16) +
                        "–" +
                        t.end.slice(11, 16);
                      return (
                        <button
                          key={j}
                          aria-label={desc}
                          className={
                            "job " +
                            t.stage +
                            " " +
                            status +
                            (tip?.op.order_id && tip.op.order_id !== t.order_id
                              ? " fade"
                              : "")
                          }
                          style={{
                            left: (a - 6) * 6.25 + "%",
                            width: (b - a) * 6.25 + "%",
                          }}
                          onMouseEnter={(e) => {
                            const rect =
                              e.currentTarget.getBoundingClientRect();
                            setTip({
                              op: t,
                              x: Math.min(
                                innerWidth - 264,
                                Math.max(8, rect.left),
                              ),
                              y:
                                rect.top > 150 ? rect.top - 8 : rect.bottom + 8,
                            });
                          }}
                          onMouseLeave={() => setTip(null)}
                          onClick={() => {
                            setTip(null);
                            t.order_id ? open(t.order_id) : machine(t.line);
                          }}
                        >
                          {t.stage !== "clean" &&
                            (b - a) * (focus < 0 ? 1 : 5) > 3.4 &&
                            (t.order_id ? t.order_id : "Down")}
                        </button>
                      );
                    })}
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
      <div className="legend">
        {Object.entries(labels).map(([key, v]) => (
          <span key={key}>
            <i className={key} />
            {v}
          </span>
        ))}
        <span>
          <i className="off" />
          Closed
        </span>
        {result.scenario.overtime && (
          <span>
            <i className="extraKey" />
            Overtime
          </span>
        )}
        {now && (
          <>
            <span>
              <i className="completed" />
              Locked
            </span>
            <span>
              <i className="running" />
              Running
            </span>
            <span>
              <i className="moved" />
              Rescheduled
            </span>
            <span>
              <i className="interrupted" />
              Interrupted / repeated
            </span>
            <span>Shop time {now.slice(11)}</span>
          </>
        )}
        <small>06:00 – 22:00 · Shop time</small>
      </div>
      {tip && (
        <div
          className="tooltip"
          style={{
            left: tip.x,
            top: tip.y,
            transform: tip.y > 142 ? "translateY(-100%)" : "",
          }}
        >
          <b>
            {selected
              ? "#" + selected.order_id + " · " + selected.customer
              : tip.op.reason}
          </b>
          <br />
          {selected && (
            <>
              {selected.name} · Lot {tip.op.batch}
              <br />
            </>
          )}
          {labels[tip.op.stage]} · {tip.op.line} · {tip.op.start.slice(11, 16)}–
          {tip.op.end.slice(11, 16)}
        </div>
      )}
    </section>
  );
}
