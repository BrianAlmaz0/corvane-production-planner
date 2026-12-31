import { useEffect, useState } from "react";
import {
  api,
  day,
  stamp,
  duration,
  weekDates,
  type Result,
  type Snapshot,
} from "./model";
import { Clock3, Wrench } from "lucide-react";

const events = {
  breakdown: "Machine breakdown",
  recovery: "Early machine recovery",
  delay: "Production delay",
  early: "Early completion",
  material: "Material delay",
  urgent: "Urgent order",
  staff: "Staffing shortage",
  review: "Review held batch",
  replan: "Advance and replan",
};
type Kind = keyof typeof events;
type Event = {
  kind: Kind;
  now: string;
  line: string;
  until: string;
  decision: string;
  maximum: number;
  minutes: number;
  order: number;
  batch: number;
};
type State = {
  result: Result & { changed?: number[]; completed_changes?: number };
  now: string;
  holds: Record<string, string>;
  releases: Record<string, string>;
  limits: { start: string; end: string; maximum: number }[];
};
type Run = State & {
  week: string;
  run: string;
  version: number;
  history: { version: number; event: Event & { kind: string } }[];
};
const local = (stamp: string) => stamp.replace(" ", "T");
const shopTime = (stamp: string) => stamp.replace("T", " ");
function describe(e: Event) {
  const label = events[e.kind] ?? "Starting plan";
  return [
    label,
    e.line,
    e.order ? "#" + e.order + (e.batch ? " lot " + e.batch : "") : "",
    e.kind === "delay" ? e.minutes + " min" : "",
    e.kind === "staff" ? e.maximum + " booths" : "",
    e.until,
    e.decision,
  ]
    .filter(Boolean)
    .join(" · ");
}
export function useShop(week: string) {
  const storage = "shop-" + week;
  const [run, setRun] = useState<Run>();
  const [draft, setDraft] = useState<State>();
  const [time, setTime] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [editing, edit] = useState(false);
  const [request, saveRequest] = useState<Event>();
  const [saved, setSaved] = useState(localStorage.getItem(storage));
  const active = run?.week === week ? run : undefined;
  const now = time || active?.now || week + " 06:00";
  const state = active && (draft ?? active);
  function load(r: Run) {
    setRun(r);
    setDraft(undefined);
    edit(false);
    setError("");
    setTime(sessionStorage.getItem(r.run + "-" + r.version) || r.now);
    localStorage.setItem("shop-" + r.week, r.run);
    setSaved(r.run);
    sessionStorage.setItem("active-" + r.week, r.run);
  }
  useEffect(() => {
    let disposed = false;
    setRun(undefined);
    setTime("");
    setDraft(undefined);
    edit(false);
    setError("");
    setSaved(localStorage.getItem(storage));
    const id = sessionStorage.getItem("active-" + week);
    if (id) {
      setBusy(true);
      api<Run>("runs/" + id)
        .then((r) => {
          if (!disposed) load(r);
        })
        .catch((e) => {
          if (!disposed) setError(e.message);
        })
        .finally(() => {
          if (!disposed) setBusy(false);
        });
    }
    return () => {
      disposed = true;
    };
  }, [week]);
  async function action(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function close() {
    sessionStorage.removeItem("active-" + week);
    setRun(undefined);
    setDraft(undefined);
    edit(false);
    setError("");
    setTime("");
  }
  function changeTime(t: string) {
    if (!active || !t || t < active.now || t > weekDates(week)[4] + " 22:00") {
      setError(
        "Time must be within this week and at or after the selected version.",
      );
      return;
    }
    setTime(t);
    sessionStorage.setItem(active.run + "-" + active.version, t);
    setError("");
    edit(false);
  }
  return {
    active,
    now,
    state,
    busy,
    error,
    draft,
    editing,
    saved,
    close,
    changeTime,
    start: (result: Result, step: number) =>
      action(async () =>
        load(await api<Run>("runs", { week, scenario: result.scenario, step })),
      ),
    open: (version?: number) =>
      action(async () =>
        load(
          await api<Run>(
            "runs/" + saved + (version ? "?version=" + version : ""),
          ),
        ),
      ),
    report: () => {
      edit(true);
      setError("");
    },
    discard: () => {
      setDraft(undefined);
      setError("");
      edit(false);
    },
    simulate: (event: Event) =>
      action(async () => {
        const response = await api<State>("runs/" + active!.run + "/preview", {
          version: active!.version,
          event,
        });
        saveRequest(event);
        setDraft(response);
        edit(false);
      }),
    approve: () =>
      action(async () =>
        load(
          await api<Run>("runs/" + active!.run + "/approve", {
            version: active!.version,
            event: request,
          }),
        ),
      ),
  };
}
type Shop = ReturnType<typeof useShop>;

export function ShopPanel({
  shop: s,
  data,
  result,
  step,
}: {
  shop: Shop;
  data: Snapshot;
  result: Result;
  step: number;
}) {
  const { active: r, now, state, draft, busy } = s;
  const dates = weekDates(data.week_of);
  const error = s.error && (
    <p role="alert" className="note warning">
      {s.error}
    </p>
  );
  if (!r || !state)
    return (
      <section className="panel shop shopRow">
        <div>
          <h2>Midweek simulation</h2>
          <p>
            Set the shop clock and test a disruption without changing this plan.
          </p>
          {error}
        </div>
        <div className="flex gap-2 flex-wrap">
          {s.saved && (
            <button
              className="secondary"
              disabled={busy}
              onClick={() => s.open()}
            >
              Resume simulation
            </button>
          )}
          <button
            className="secondary"
            disabled={busy}
            onClick={() => s.start(result, step)}
          >
            <Clock3 />
            {s.saved ? "Start new simulation" : "Start simulation"}
          </button>
        </div>
      </section>
    );
  const ops = result.plan.operations.filter((t) => !t.record);
  const finished = ops.reduce(
    (a, t) => a + (t.stage === "inspect" && t.end <= now ? t.parts : 0),
    0,
  );
  const activeOrders = new Set(
    result.plan.operations
      .filter(
        (t) =>
          t.stage !== "clean" &&
          t.start < now &&
          !result.shipping.some(
            (row) =>
              row.order_id === t.order_id && row.finish && row.finish <= now,
          ),
      )
      .map((t) => t.order_id),
  );
  const latest = r.version === r.history.length;
  const disruptions = [
    ...result.downtime
      .filter((d) => d.start <= now && d.end > now)
      .map((d) => d.line + " · " + d.reason + " until " + stamp(d.end)),
    ...state.limits
      .filter((d) => d.start <= now && d.end > now)
      .map((d) => d.maximum + " coating lines until " + stamp(d.end)),
    ...r.history
      .slice(0, r.version)
      .filter(
        ({ event: e }) =>
          e.kind === "delay" &&
          ops.some((t) => t.line === e.line && t.start < e.now && now < t.end),
      )
      .map(
        ({ event: e }) =>
          e.line + " · " + e.minutes + " minute production delay",
      ),
    ...Object.entries(state.releases)
      .filter(([, d]) => d > now)
      .map(([id, d]) => "#" + id + " material due " + stamp(d)),
  ];
  return (
    <section className="panel shop">
      <div className="shopRow">
        <div>
          <h2>
            {draft ? "Proposed revision" : "Simulated shop time"} · V
            {r.version + (draft ? 1 : 0)}
          </h2>
          <p>Assumes approved work ran as scheduled up to the clock.</p>
        </div>
        <div className="flex gap-2 flex-wrap items-center">
          <input
            aria-label="Shop time"
            type="datetime-local"
            min={local(r.now)}
            max={dates[4] + "T22:00"}
            value={local(now)}
            disabled={busy || !!draft}
            onChange={(e) => s.changeTime(shopTime(e.target.value))}
          />
          <button
            className="secondary"
            disabled={busy || !!draft}
            onClick={() => s.changeTime(dates[2] + " 10:00")}
            hidden={r.now > dates[2] + " 10:00"}
          >
            Wed 10 AM
          </button>
          {latest && !draft && !s.editing && (
            <button className="primary" disabled={busy} onClick={s.report}>
              <Wrench />
              Report disruption
            </button>
          )}
        </div>
      </div>
      <div className="shopStats">
        <span>
          <b>{finished}</b> parts inspected
        </span>
        <span>
          <b>{result.metrics.parts - finished}</b> more projected
        </span>
        <span>
          <b>{activeOrders.size}</b> orders in production
        </span>
        <span>
          <b>{disruptions.length}</b> active disruptions
        </span>
      </div>
      {disruptions.map((d, i) => (
        <p key={i}>{d}</p>
      ))}
      {Object.entries(state.holds).map(([k, msg]) => (
        <div key={k} className="note warning">
          #{k.replace("/", " · Lot ")} · {msg}
        </div>
      ))}
      {error}
      {s.editing && (
        <EventForm key={now} shop={s} data={data} result={r.result} />
      )}
      {draft && <Comparison before={r.result} after={draft.result} shop={s} />}
      {!s.editing && !draft && (
        <div className="shopRow">
          <label>
            Plan history{" "}
            <select
              aria-label="Plan history"
              value={r.version}
              disabled={busy}
              onChange={(e) => s.open(Number(e.target.value))}
            >
              {r.history.map((h) => (
                <option key={h.version} value={h.version}>
                  V{h.version} · {stamp(h.event.now)} · {describe(h.event)}
                </option>
              ))}
            </select>
          </label>
          {!latest && (
            <button className="link" onClick={() => s.open()}>
              Return to latest plan
            </button>
          )}
          <button className="link" disabled={busy} onClick={s.close}>
            Exit simulation
          </button>
        </div>
      )}
    </section>
  );
}

function EventForm({
  shop: s,
  data,
  result,
}: {
  shop: Shop;
  data: Snapshot;
  result: Result;
}) {
  const { now, busy } = s;
  const [kind, setKind] = useState<Kind>("breakdown");
  const [line, setLine] = useState("B1");
  const [decision, choose] = useState("");
  const [minutes, setMinutes] = useState(30);
  const [maximum, setMaximum] = useState(2);
  const [order, setOrder] = useState(0);
  const [held, setHeld] = useState("");
  const dates = weekDates(data.week_of);
  const [until, setUntil] = useState(
    now.slice(0, 11) + (Number(now.slice(11, 13)) < 16 ? "16:00" : "22:00"),
  );
  const [due, setDue] = useState(now.slice(0, 10));
  const timed = ["breakdown", "material", "staff"].includes(kind);
  const machine = ["breakdown", "recovery", "delay", "early"].includes(kind);
  const running = result.plan.operations.find(
    (t) => t.line === line && t.start < now && now < t.end,
  );
  const needsDecision =
    kind === "review" ||
    (kind === "breakdown" && running && running.stage !== "clean");
  const ids = held.split("/").map(Number);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        s.simulate({
          kind,
          now,
          line: machine ? line : "",
          decision: needsDecision ? decision : "",
          maximum,
          minutes,
          order:
            kind === "review"
              ? ids[0]
              : ["urgent", "material"].includes(kind)
                ? order
                : 0,
          batch: kind === "review" ? ids[1] : 0,
          until: timed ? until : kind === "urgent" ? due : "",
        });
      }}
    >
      <fieldset disabled={busy} className="eventFields">
        <label>
          Event type
          <select
            value={kind}
            onChange={(e) => {
              setKind(e.target.value as Kind);
              choose("");
            }}
          >
            {Object.entries(events).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        {machine && (
          <label>
            Machine
            <select
              value={line}
              onChange={(e) => {
                setLine(e.target.value);
                choose("");
              }}
            >
              {data.lines.map((l) => (
                <option key={l.line} value={l.line}>
                  {l.line} · {l.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {timed && (
          <label>
            {kind === "material"
              ? "Material available"
              : kind === "staff"
                ? "Shortage ends"
                : "Expected recovery"}
            <input
              required
              type="datetime-local"
              min={local(now)}
              max={dates[4] + "T23:59"}
              value={local(until)}
              onChange={(e) => setUntil(shopTime(e.target.value))}
            />
          </label>
        )}
        {kind === "delay" && (
          <label>
            Extra minutes
            <input
              required
              type="number"
              min="1"
              max="960"
              value={minutes}
              onChange={(e) => setMinutes(+e.target.value)}
            />
          </label>
        )}
        {kind === "staff" && (
          <label>
            Maximum simultaneous coating lines
            <input
              required
              type="number"
              min="0"
              max="3"
              value={maximum}
              onChange={(e) => setMaximum(+e.target.value)}
            />
          </label>
        )}
        {["material", "urgent"].includes(kind) && (
          <label>
            Order
            <select
              required
              value={order || ""}
              onChange={(e) => setOrder(+e.target.value)}
            >
              <option value="">Choose order</option>
              {result.shipping
                .filter((o) => !o.finish || o.finish > now)
                .map((o) => (
                  <option key={o.order_id} value={o.order_id}>
                    #{o.order_id} · {o.customer} · due {day(o.due)}
                  </option>
                ))}
            </select>
          </label>
        )}
        {kind === "urgent" && (
          <label>
            New deadline
            <input
              type="date"
              required
              min={now.slice(0, 10)}
              max={dates[4]}
              value={due}
              onChange={(e) => setDue(e.target.value)}
            />
          </label>
        )}
        {kind === "review" && (
          <label>
            Held batch
            <select
              required
              value={held}
              onChange={(e) => setHeld(e.target.value)}
            >
              <option value="">Choose batch</option>
              {Object.keys(s.active!.holds).map((k) => (
                <option key={k} value={k}>
                  #{k.replace("/", " · Lot ")}
                </option>
              ))}
            </select>
          </label>
        )}
        {needsDecision && (
          <label>
            Batch recovery
            <select
              required
              value={decision}
              onChange={(e) => choose(e.target.value)}
            >
              <option value="">Choose a decision</option>
              <option value="hold">Hold for review</option>
              <option value="resume">Resume on same machine</option>
              <option value="restart">Restart operation</option>
              <option value="repeat">Repeat preparation</option>
            </select>
          </label>
        )}
      </fieldset>
      {machine && (
        <p>
          {running
            ? "#" +
              running.order_id +
              " · Lot " +
              running.batch +
              " · " +
              running.stage +
              " in progress until " +
              stamp(running.end)
            : "No running operation on " + line + " at this time."}
        </p>
      )}
      {needsDecision && (
        <p>
          Only authorize recovery if the shop has confirmed it is safe. If
          uncertain, hold the batch.
        </p>
      )}
      {kind === "early" && (
        <p>The running operation will finish at the selected shop time.</p>
      )}
      {kind === "staff" && (
        <p>
          Existing coats must fit the limit. If necessary, advance the clock
          until a booth finishes.
        </p>
      )}
      <div className="flex gap-2 mt-3 flex-wrap">
        <button className="primary" disabled={busy}>
          {busy ? "Scheduling…" : "Simulate impact"}
        </button>
        <button
          type="button"
          className="secondary"
          disabled={busy}
          onClick={s.discard}
        >
          Cancel
        </button>
      </div>
    </form>
  );
}

function Comparison({
  before,
  after,
  shop: s,
}: {
  before: Result;
  after: State["result"];
  shop: Shop;
}) {
  const a = before.metrics,
    b = after.metrics;
  const changed = after.shipping.filter(
    (t) =>
      after.changed?.includes(t.order_id) ||
      before.shipping.find((o) => o.order_id === t.order_id)?.due !== t.due,
  );
  return (
    <div>
      <div className="note">
        On time {a.on_time} → {b.on_time} · Orders finished {a.completed} →{" "}
        {b.completed} · Inspected parts {a.parts} → {b.parts} · Overtime{" "}
        {duration(a.overtime_minutes)} → {duration(b.overtime_minutes)} · At
        risk {a.at_risk} → {b.at_risk}
        <br />
        {after.changed?.length} orders rescheduled · {after.completed_changes}{" "}
        completed operations changed
      </div>
      {changed.length > 0 && (
        <div className="scroll changes">
          <table>
            <thead>
              <tr>
                <th>Order</th>
                <th>Approved finish</th>
                <th>Proposed finish</th>
                <th>Deadline</th>
                <th>Impact</th>
              </tr>
            </thead>
            <tbody>
              {changed.map((row) => {
                const old = before.shipping.find(
                  (o) => o.order_id === row.order_id,
                )!;
                return (
                  <tr key={row.order_id}>
                    <td>
                      #{row.order_id} · {row.customer}
                    </td>
                    <td>{stamp(old.finish)}</td>
                    <td>{stamp(row.finish)}</td>
                    <td>
                      {old.due !== row.due ? day(old.due) + " → " : ""}
                      {day(row.due)}
                    </td>
                    <td
                      className={
                        !row.finish || row.finish.slice(0, 10) > row.due
                          ? "impactRisk"
                          : ""
                      }
                    >
                      {!row.finish
                        ? "Unscheduled"
                        : row.finish.slice(0, 10) > row.due
                          ? old.finish && old.finish.slice(0, 10) <= old.due
                            ? "Newly late"
                            : "Late"
                          : !old.finish || old.finish.slice(0, 10) > old.due
                            ? "Recovered"
                            : "On time"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <div className="flex gap-2 flex-wrap mt-3">
        <button disabled={s.busy} className="primary" onClick={s.approve}>
          Apply revised plan
        </button>
        <button
          className="secondary"
          disabled={s.busy}
          onClick={() => {
            s.discard();
            s.report();
          }}
        >
          Try another scenario
        </button>
        <button className="secondary" disabled={s.busy} onClick={s.discard}>
          Discard changes
        </button>
      </div>
    </div>
  );
}
