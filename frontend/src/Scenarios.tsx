import { useRef, useState, useEffect } from "react";
import {
  CircleCheck,
  Clock3,
  CalendarClock,
  Wrench,
  Play,
  LoaderCircle,
} from "lucide-react";
import {
  api,
  day,
  weekDates,
  duration,
  stamp,
  type Inputs,
  type Result,
  type Snapshot,
  type Preview,
} from "./model";
type Props = {
  data: Snapshot;
  result: Result;
  apply: (p: Result) => void;
  initial: number;
};
export function Scenarios({ data, result, apply, initial }: Props) {
  const dates = weekDates(data.week_of);
  const [mode, setMode] = useState(0),
    [oid, setOid] = useState(initial),
    [due, setDue] = useState("2027-01-12");
  const [line, setLine] = useState("B1"),
    [start, setStart] = useState("2027-01-11T08:00"),
    [end, setEnd] = useState("2027-01-11T14:00");
  const [preview, setPreview] = useState<Preview>(),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const cur = result.scenario;
  const proposed: Inputs =
    mode === 0
      ? { ...cur, deadlines: { ...cur.deadlines, [oid]: due } }
      : mode === 1
        ? { ...cur, outages: [...cur.outages, { line, start, end }] }
        : { ...cur, overtime: !cur.overtime };
  const order = result.shipping.find((o) => o.order_id === oid)!;
  const disabled =
    mode === 0
      ? due === order.due
      : mode === 1
        ? !start || !end || start >= end
        : false;
  async function run() {
    const c = new AbortController();
    request.current = c;
    setError("");
    setBusy(true);
    try {
      setPreview(
        await api<Preview>(
          "scenarios/compare",
          { current: cur, proposed },
          c.signal,
        ),
      );
    } catch (e) {
      if (!c.signal.aborted) setError((e as Error).message);
    } finally {
      if (request.current === c) setBusy(false);
    }
  }
  const change = preview?.commitments;
  const candidate = preview?.proposed;
  return (
    <div className="scenarioLayout">
      <section className="panel pad">
        <h2>What would you like to change?</h2>
        <fieldset disabled={busy || !!preview} className="space-y-4 mt-5">
          {[CalendarClock, Wrench, Clock3].map((Icon, i) => (
            <button
              key={i}
              className="choice"
              aria-pressed={mode === i}
              onClick={() => {
                setMode(i);
                setError("");
              }}
            >
              <Icon />
              {["Order deadline", "Machine outage", "Overtime"][i]}
            </button>
          ))}
          {mode === 0 ? (
            <>
              <label>
                Order
                <select value={oid} onChange={(e) => setOid(+e.target.value)}>
                  {data.orders.map((o) => (
                    <option key={o.order_id} value={o.order_id}>
                      #{o.order_id} · {o.customer}
                    </option>
                  ))}
                </select>
              </label>
              <p>Current deadline · {day(order.due)}</p>
              <label>
                Requested deadline
                <select value={due} onChange={(e) => setDue(e.target.value)}>
                  {dates.map((d) => (
                    <option key={d} value={d}>
                      {day(d)}
                    </option>
                  ))}
                </select>
              </label>
              {oid === 4110 && (
                <p>
                  Halvard wants its thruster brackets by Tuesday. Confirm
                  transit time before promising delivery.
                </p>
              )}
            </>
          ) : mode === 1 ? (
            <>
              <label>
                Machine
                <select value={line} onChange={(e) => setLine(e.target.value)}>
                  {data.lines.map((l) => (
                    <option value={l.line} key={l.line}>
                      {l.line} · {l.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Unavailable from
                <input
                  type="datetime-local"
                  min={dates[0] + "T00:00"}
                  max={dates[4] + "T23:59"}
                  value={start}
                  onChange={(e) => setStart(e.target.value)}
                />
              </label>
              <label>
                Available again
                <input
                  type="datetime-local"
                  min={start}
                  max={dates[4] + "T23:59"}
                  value={end}
                  onChange={(e) => setEnd(e.target.value)}
                />
              </label>
              <p>
                Replans the entire week. Use for outages known before production
                begins.
              </p>
            </>
          ) : (
            <div className="note">
              <b>
                {cur.overtime ? "Remove overtime" : "Allow permitted overtime"}
              </b>
              <p>
                {cur.overtime
                  ? "End production by 20:00 every day."
                  : "Allow production until 22:00 Wednesday through Friday."}
              </p>
            </div>
          )}
          {disabled && (
            <p role="alert">
              {mode === 0
                ? "Select a different deadline to run the simulation."
                : "Choose an end time after the outage begins."}
            </p>
          )}
          <button className="primary w-full" disabled={disabled} onClick={run}>
            <Play />
            Run simulation
          </button>
        </fieldset>
        {error && (
          <p role="alert" className="warning">
            {error}
          </p>
        )}
      </section>
      <section className="panel pad">
        {preview && candidate && change ? (
          <>
            <div className="bar">
              <h2>Impact on current commitments</h2>
              <span className="badge">Preview</span>
            </div>
            {preview.requests.map((r) => (
              <div key={r.order_id} className="note">
                <b>
                  #{r.order_id} · {r.customer} · Due {day(r.due)}
                </b>
                <p>Production {stamp(r.finish)}</p>
                <p>{r.action}</p>
              </div>
            ))}
            <div className="flex flex-wrap gap-2 my-3">
              {change.newly_late.map((id) => (
                <span key={id} className="badge amber">
                  Newly late · #{id}{" "}
                  {data.orders.find((o) => o.order_id === id)?.customer}
                </span>
              ))}
            </div>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Measure</th>
                    <th>Current</th>
                    <th>Proposed</th>
                  </tr>
                </thead>
                <tbody>
                  {(
                    [
                      ["on_time", "On time"],
                      ["completed", "Completed orders"],
                      ["parts", "Completed parts"],
                      ["at_risk", "Orders at risk"],
                      ["overtime_minutes", "Overtime"],
                      ["cleaning_minutes", "Cleaning"],
                    ] as const
                  ).map(([k, v]) => (
                    <tr key={k}>
                      <td>{v}</td>
                      {[change.before, change.after].map((m, i) => (
                        <td key={i}>
                          {k.endsWith("minutes") ? duration(m[k]) : m[k]}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p>
              Both columns use current deadlines. With the proposed dates,{" "}
              {candidate.metrics.on_time} orders finish on time.
            </p>
            <h3 className="mt-5">
              {change.newly_late.length} newly late · {change.recovered.length}{" "}
              recovered
            </h3>
            <div className="changes">
              {[...preview.changed_orders]
                .sort(
                  (a, b) =>
                    Number(change.newly_late.includes(b.order_id)) -
                    Number(change.newly_late.includes(a.order_id)),
                )
                .map((c) => (
                  <div key={c.order_id} className="row">
                    <div>
                      <b>
                        #{c.order_id} · {c.customer}
                      </b>
                      <p>
                        {stamp(c.before)} → {stamp(c.after)}
                      </p>
                    </div>
                    {change.newly_late.includes(c.order_id) ? (
                      <span className="badge amber">Late</span>
                    ) : (
                      change.recovered.includes(c.order_id) && (
                        <span className="badge">Recovered</span>
                      )
                    )}
                  </div>
                ))}
            </div>
            <div className="flex gap-3 justify-end mt-5">
              <button
                className="secondary"
                onClick={() => setPreview(undefined)}
              >
                Discard
              </button>
              <button className="primary" onClick={() => apply(candidate)}>
                <CircleCheck />
                Apply plan
              </button>
            </div>
          </>
        ) : busy ? (
          <div role="status" className="empty">
            <LoaderCircle className="animate-spin" />
            <h2>Checking production options…</h2>
            <p>
              A new schedule can take a few minutes. Your current plan stays in
              place.
            </p>
            <button
              className="secondary"
              onClick={() => {
                request.current?.abort();
                setBusy(false);
              }}
            >
              Cancel preview
            </button>
          </div>
        ) : (
          <>
            <h2>Current plan</h2>
            <p>{result.strategy} · January 11–15</p>
            {Object.entries({
              "On-time orders":
                result.metrics.on_time + " / " + data.orders.length,
              "Completed parts": result.metrics.parts.toLocaleString(),
              "Orders at risk": result.metrics.at_risk,
              Overtime: duration(result.metrics.overtime_minutes),
              Cleaning: duration(result.metrics.cleaning_minutes),
            }).map(([k, v]) => (
              <div key={k} className="row">
                <span>{k}</span>
                <b>{v}</b>
              </div>
            ))}
            {cur.outages.map((o, i) => (
              <p key={i}>
                {o.line} unavailable {stamp(o.start)} – {stamp(o.end)}
              </p>
            ))}
            {Object.entries(cur.deadlines).map(([id, d]) => (
              <p key={id}>
                #{id} deadline · {day(d)}
              </p>
            ))}
            <p>
              Overtime{" "}
              {cur.overtime ? "permitted Wednesday through Friday" : "disabled"}
            </p>
            <div className="note">
              Run a simulation to see changes in completion times and overtime
              before applying a plan.
            </div>
          </>
        )}
      </section>
    </div>
  );
}
