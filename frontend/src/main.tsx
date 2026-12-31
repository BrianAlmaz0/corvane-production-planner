import { useEffect, useState, useRef, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
  LayoutDashboard,
  ChartGantt,
  Package,
  GitBranch,
  CalendarDays,
  Clock3,
  Truck,
  CircleCheck,
  ChevronRight,
  Search,
  X,
  ArrowRight,
  Inbox,
  RotateCcw,
  TriangleAlert,
  LoaderCircle,
  ArrowUpRight,
  Boxes,
  CalendarClock,
} from "lucide-react";
import "@fontsource-variable/inter";
import "./style.css";
import { replays, replayResult, ReplaySteps } from "./Replay";
import { Timeline } from "./Timeline";
import { ShopPanel, useShop } from "./Shop";
import { Scenarios } from "./Scenarios";
import {
  api,
  stamp,
  day,
  duration,
  labels,
  weekDates,
  weekLabel,
  clock,
  type Result,
  type Snapshot,
  type Message,
} from "./model";

const pages = ["Overview", "Schedule", "Orders", "Scenarios"];
const icons = [LayoutDashboard, ChartGantt, Package, GitBranch];
function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="drawer">
        <div className="bar">
          <h2>{title}</h2>
          <button className="icon" aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
function Source({
  item: m,
  expanded = false,
}: {
  item: Message;
  expanded?: boolean;
}) {
  return (
    <details open={expanded || undefined}>
      <summary>{m.summary}</summary>
      <p>
        #{m.id} · {m.sender} · {m.received}
      </p>
      <div className="note whitespace-pre-line">{m.body}</div>
    </details>
  );
}
function Cards({
  data,
  result,
  onRisk,
}: {
  data: Snapshot;
  result: Result;
  onRisk: () => void;
}) {
  const m = result.metrics,
    n = data.orders.length;
  const dates = weekDates(data.week_of);
  const daily = dates.map((d) =>
    result.plan.operations.filter((t) => t.start.startsWith(d)),
  );
  const bars = (numbers: number[], unit = "parts") => (
    <div className="bars">
      {numbers.map((v, i) => (
        <i
          key={i}
          title={day(dates[i]) + " · " + v + " " + unit}
          style={{
            height: Math.max(4, (100 * v) / Math.max(1, ...numbers)) + "%",
          }}
        />
      ))}
    </div>
  );
  return (
    <div className="cards">
      <div className="panel metric green">
        <span>
          <CircleCheck />
          On-time production
        </span>
        <strong>{+((100 * m.on_time) / n).toFixed(1)}%</strong>
        <p>
          {m.on_time} of {n} orders · Target 95%
        </p>
        <div
          className="ring"
          style={{
            background:
              "conic-gradient(currentColor " +
              (100 * m.on_time) / n +
              "%,#ebeff4 0)",
          }}
        >
          <CircleCheck />
        </div>
      </div>
      <div className="panel metric blue">
        <span>
          <Boxes />
          Projected parts
        </span>
        <strong>{m.parts.toLocaleString("en-US")}</strong>
        <p>
          {m.completed} of {n} orders planned
        </p>
        {bars(
          daily.map((ops) =>
            ops.reduce(
              (a, t) => a + (t.stage === "inspect" && !t.record ? t.parts : 0),
              0,
            ),
          ),
        )}
      </div>
      <button
        className={"panel metric " + (m.at_risk ? "orange" : "green")}
        onClick={onRisk}
      >
        <span>
          {m.at_risk ? <TriangleAlert /> : <CircleCheck />}Orders at risk
          <ArrowUpRight />
        </span>
        <strong>{m.at_risk}</strong>
        <p>
          {n - m.completed} unscheduled · {m.completed - m.on_time} late
        </p>
        <div className="ticks">
          {result.plan.orders.map((s) => (
            <i
              key={s.order_id}
              style={{ opacity: s.status === "on time" ? 0.3 : 1 }}
            />
          ))}
        </div>
      </button>
      <div className="panel metric purple">
        <span>
          <Clock3 />
          Overtime
        </span>
        <strong>{duration(m.overtime_minutes)}</strong>
        <p>Across all production lines</p>
        {bars(
          daily.map((ops) =>
            Math.round(
              ops.reduce(
                (a, t) =>
                  a + Math.max(0, clock(t.end) - Math.max(clock(t.start), 20)),
                0,
              ) * 60,
            ),
          ),
          "line-minutes",
        )}
      </div>
    </div>
  );
}
function Workspace({
  data: current,
  base,
  start,
}: {
  data: Snapshot;
  base: Result;
  start: Result;
}) {
  const [week, setWeek] = useState(
    sessionStorage.getItem("simWeek") || current.week_of,
  );
  const shop = useShop(week);
  const sim = shop.active;
  useEffect(() => {
    if (sim) sessionStorage.setItem("simWeek", week);
    else sessionStorage.removeItem("simWeek");
  }, [sim, week]);
  const [step, setStep] = useState(2);
  const [live, setResult] = useState(start);
  const demo = replays.get(week);
  const data = demo?.data ?? current;
  const result = shop.state?.result ?? (demo ? replayResult(demo, step) : live);
  const [page, setPage] = useState(0),
    [query, setQuery] = useState(""),
    [filter, setFilter] = useState("All orders");
  const [detail, setDetail] = useState<number>(),
    [machine, setMachine] = useState(""),
    [updates, setUpdates] = useState(false),
    [scenario, setScenario] = useState(4110);
  const [selectedUpdate, selectUpdate] = useState<number>();
  const custom =
    !sim &&
    !demo &&
    JSON.stringify(result.scenario) !== JSON.stringify(base.scenario);
  const order = data.orders.find((o) => o.order_id === detail),
    ship = result.shipping.find((s) => s.order_id === detail);
  const summary = result.plan.orders.find((s) => s.order_id === detail);
  const risks = result.shipping.filter(
    (s) => !s.finish || s.finish.slice(0, 10) > s.due,
  );
  const deadlines = [...result.shipping].sort((a, b) =>
    a.due.localeCompare(b.due),
  );
  const expedited = result.scenario.deadlines[4110] === "2027-01-12";
  const messages = data.updates.filter(
    (m) => !["superseded", "unverified", "preference"].includes(m.decision),
  );
  function go(n: number, id = 4110) {
    setDetail(undefined);
    setMachine("");
    setUpdates(false);
    setPage(n);
    setScenario(id);
    setQuery("");
    setFilter("All orders");
    window.scrollTo(0, 0);
  }
  function riskView() {
    go(2);
    setFilter("Late or unscheduled");
  }
  function apply(r: Result) {
    sessionStorage.setItem("corvanePlan", JSON.stringify(r.scenario));
    setResult(r);
    go(0);
  }
  const rows = data.orders.filter((o) => {
    const s = result.shipping.find((s) => s.order_id === o.order_id)!;
    const state = result.plan.orders.find((s) => s.order_id === o.order_id)!;
    return (
      ("#" + o.order_id + " " + o.customer + " " + o.name + " " + o.alloy)
        .toLowerCase()
        .includes(query.trim().toLowerCase()) &&
      (filter === "All orders" ||
        (filter === "Late or unscheduled" && state.status !== "on time") ||
        (filter === "Delivery contract" && s.delivery_contract))
    );
  });
  const timeline = (
    <Timeline
      now={sim ? shop.now : undefined}
      key={week}
      data={data}
      result={result}
      full={page === 1}
      open={setDetail}
      machine={setMachine}
      expand={() => go(1)}
    />
  );
  return (
    <>
      <header>
        <div className="shell top">
          <button className="brand" onClick={() => go(0)}>
            <svg width="34" height="32" viewBox="0 0 34 32" fill="currentColor">
              <path d="M10 2H34L30 9H14L10 16L14 23H30L34 30H10L2 16Z" />
              <path d="M16 12H28L24 20H16L14 16Z" opacity=".64" />
            </svg>
            Corvane
          </button>
          <nav>
            {(demo || sim ? pages.slice(0, 3) : pages).map((name, i) => {
              const Icon = icons[i];
              return (
                <button
                  key={name}
                  aria-current={page === i ? "page" : undefined}
                  onClick={() => {
                    if (page !== i) go(i);
                  }}
                >
                  <Icon />
                  {name}
                </button>
              );
            })}
          </nav>
          <div className="user">
            <b>TM</b>
            <span>
              Tessa Moreno<small>Production planner</small>
            </span>
          </div>
        </div>
      </header>
      <main className="shell">
        <div className="title wrap">
          <div>
            <h1>
              {
                [
                  "Weekly overview",
                  "Production schedule",
                  "Customer orders",
                  "What-if scenarios",
                ][page]
              }
            </h1>
            <div className="date">
              <CalendarDays />
              <select
                aria-label="Planning week"
                disabled={shop.busy}
                value={week}
                onChange={(e) => {
                  setWeek(e.target.value);
                  setStep(2);
                  go(page === 3 ? 0 : page);
                }}
              >
                <option value={current.week_of}>
                  {weekLabel(current.week_of)}
                </option>
                <optgroup label="Historical simulations">
                  {[...replays.keys()].sort().map((w) => (
                    <option key={w} value={w}>
                      {weekLabel(w)}
                    </option>
                  ))}
                </optgroup>
              </select>{" "}
              <span className="dot" />{" "}
              {sim
                ? "Shop simulation"
                : demo
                  ? "Historical simulation"
                  : custom
                    ? "Session plan"
                    : "Recommended plan"}
            </div>
          </div>
          <div className="flex gap-2 flex-wrap">
            {custom && (
              <button className="secondary" onClick={() => apply(base)}>
                <RotateCcw />
                Reset plan
              </button>
            )}
            {!sim && !demo && page !== 3 && (
              <>
                <button className="secondary" onClick={() => setUpdates(true)}>
                  <Inbox />
                  Updates
                </button>
                <button className="primary" onClick={() => go(3)}>
                  <GitBranch />
                  New scenario
                </button>
              </>
            )}
          </div>
        </div>
        {page !== 3 && (page === 0 || sim) && (
          <ShopPanel data={data} result={result} step={step} shop={shop} />
        )}
        {demo && !sim && (
          <ReplaySteps demo={demo} index={step} choose={setStep} />
        )}
        {page === 0 && (
          <>
            <Cards data={data} result={result} onRisk={riskView} />
            {timeline}
            <div className="pair">
              {demo ? (
                <section className="panel replay">
                  <h2>What this simulation assumes</h2>
                  <p>
                    Each week starts empty. Materials are assumed ready at 06:00
                    on Monday or the order entry date, whichever is later.
                  </p>
                  <p>
                    The scheduler uses recorded staffing and downtime, rates
                    based on the previous 90 days and optional overtime until
                    22:00 each weekday.
                  </p>
                  <p>
                    On time means final inspection finishes by the due date.
                    Actual shipments can differ.
                  </p>
                </section>
              ) : (
                <section className="panel">
                  <div className="bar">
                    <h2>Planning updates</h2>
                    <button className="link" onClick={() => setUpdates(true)}>
                      View all <ArrowRight />
                    </button>
                  </div>
                  {messages
                    .filter((m) => [9143, 9141, 9137].includes(m.id))
                    .reverse()
                    .map((m) => (
                      <div className="row" key={m.id}>
                        <div className="flex gap-3 items-center">
                          <span className="square">
                            {m.id === 9143 ? (
                              <CalendarClock />
                            ) : m.id === 9137 ? (
                              <Truck />
                            ) : (
                              <Inbox />
                            )}
                          </span>
                          <div>
                            <b>
                              {m.id === 9143
                                ? expedited
                                  ? "Halvard · Confirm Tuesday delivery"
                                  : "Halvard requests Tuesday delivery"
                                : m.summary}
                            </b>
                            <p>
                              {m.sender} · {m.received.slice(11)}
                            </p>
                          </div>
                        </div>
                        {m.id === 9143 && (sim || expedited) ? (
                          <button
                            className="link"
                            onClick={() => setDetail(4110)}
                          >
                            Review <ChevronRight />
                          </button>
                        ) : m.id === 9143 ? (
                          <button className="link" onClick={() => go(3)}>
                            Simulate <ChevronRight />
                          </button>
                        ) : (
                          <button
                            className="link"
                            onClick={() => {
                              selectUpdate(m.id);
                              setUpdates(true);
                            }}
                          >
                            Review <ChevronRight />
                          </button>
                        )}
                      </div>
                    ))}
                </section>
              )}
              <section className="panel">
                <div className="bar">
                  <h2>
                    {risks.length ? (
                      <>
                        Orders at risk{" "}
                        <span className="badge amber">{risks.length}</span>
                      </>
                    ) : (
                      "Upcoming deadlines"
                    )}
                  </h2>
                  <button
                    className="link"
                    onClick={risks.length ? riskView : () => go(2)}
                  >
                    View orders <ArrowRight />
                  </button>
                </div>
                {(risks.length ? risks : deadlines).slice(0, 3).map((s) => (
                  <button
                    key={s.order_id}
                    className="row"
                    onClick={() => setDetail(s.order_id)}
                  >
                    <div>
                      <b>
                        #{s.order_id} · {s.customer}
                      </b>
                      <p>
                        {s.finish
                          ? "Final inspection · " + stamp(s.finish)
                          : "Unscheduled"}
                      </p>
                    </div>
                    <span className={risks.length ? "badge amber" : "badge"}>
                      Due {day(s.due)}
                    </span>
                  </button>
                ))}
              </section>
            </div>
          </>
        )}
        {page === 1 && (
          <>
            {timeline}
            <div className="ruleNote">
              {demo ? (
                "Overtime is available every weekday until 22:00. Each step uses the same staffing and downtime."
              ) : (
                <>
                  Steel is blocked on B2. Only two coating lines can run
                  together after 14:00 on Thursday.{" "}
                  {result.scenario.overtime
                    ? "Overtime is available Wednesday through Friday."
                    : "Overtime is disabled."}
                </>
              )}
            </div>
            <section className="panel">
              <div className="bar">
                <h2>
                  {sim
                    ? "Replanning comparison"
                    : demo
                      ? "Scheduling steps"
                      : "Strategy comparison"}
                </h2>
              </div>
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      {[
                        "Strategy",
                        "On time",
                        "Parts",
                        "At risk",
                        "Overtime",
                        "Cleaning",
                      ].map((t) => (
                        <th key={t}>{t}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {result.comparison.map((c) => (
                      <tr key={c.strategy}>
                        <td>
                          {c.strategy}{" "}
                          {c.strategy === result.strategy && (
                            <span className="badge">Selected</span>
                          )}
                        </td>
                        <td>{c.on_time}</td>
                        <td>{c.parts}</td>
                        <td>{c.at_risk}</td>
                        <td>{duration(c.overtime_minutes)}</td>
                        <td>{duration(c.cleaning_minutes)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </>
        )}
        {page === 2 && (
          <section className="panel">
            <div className="bar wrap">
              <h2>{rows.length} orders</h2>
              <div className="filters">
                <div>
                  <Search />
                  <input
                    aria-label="Search orders"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Search orders, parts, customers"
                  />
                </div>
                <select
                  aria-label="Filter orders"
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                >
                  {[
                    "All orders",

                    "Late or unscheduled",
                    "Delivery contract",
                  ].map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    {[
                      "Order",
                      "Customer",
                      "Product",
                      "Parts",
                      "Due",
                      "Final inspection",
                      "Production",
                    ].map((h) => (
                      <th key={h}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((o) => {
                    const s = result.shipping.find(
                        (s) => s.order_id === o.order_id,
                      )!,
                      r = result.plan.orders.find(
                        (s) => s.order_id === o.order_id,
                      )!;
                    return (
                      <tr
                        className="click"
                        key={o.order_id}
                        onClick={() => setDetail(o.order_id)}
                      >
                        <td>
                          <button className="link">#{o.order_id}</button>
                        </td>
                        <td>{o.customer}</td>
                        <td>{o.name}</td>
                        <td>{o.parts}</td>
                        <td>{day(s.due)}</td>
                        <td>{stamp(s.finish)}</td>
                        <td>
                          <span
                            className={
                              "badge " + (r.status === "on time" ? "" : "amber")
                            }
                          >
                            {r.status}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {!rows.length && (
              <div className="empty">
                No orders match these filters.
                <button className="link" onClick={() => go(2)}>
                  Clear filters
                </button>
              </div>
            )}
          </section>
        )}
        {page === 3 && (
          <Scenarios
            data={data}
            result={result}
            apply={apply}
            initial={scenario}
          />
        )}
      </main>
      {order && ship && (
        <Modal title={"Order #" + detail} close={() => setDetail(undefined)}>
          <h2>{order.customer}</h2>
          <p>
            {order.name} · {order.parts} parts{" "}
            {order.unit === "kit" ? " · " + order.qty + " kits" : ""}
          </p>
          <div className="note">
            <b>
              Due {day(ship.due)} · {summary?.status}
            </b>
            {ship.due !== order.original_due && (
              <p>Original deadline {day(order.original_due)}</p>
            )}
            <p>
              Final inspection · {stamp(ship.finish)}
              {!demo && (
                <>
                  <br />
                  Estimated pickup · {stamp(ship.estimated_pickup)}
                  {ship.estimated_delivery && (
                    <>
                      <br />
                      Estimated delivery · {day(ship.estimated_delivery)}
                    </>
                  )}
                </>
              )}
            </p>
            {summary?.reason && <p>{summary.reason}</p>}
          </div>
          {!sim && !demo && (
            <>
              <p className="mb-4">
                Transport estimates use weekday 05:00 pickups and average
                customer transit times. {ship.action}
              </p>
              <button className="primary" onClick={() => go(3, order.order_id)}>
                <GitBranch />
                Simulate deadline change
              </button>
            </>
          )}
          <h3>Production requirements</h3>
          <p>
            {order.alloy} · {order.format} · {order.chemistry}
            <br />
            {order.raw_stock} available{" "}
            {stamp(shop.state?.releases[order.order_id] ?? order.available_at)}
            <br />
            {order.hold_hours
              ? order.hold_hours + "h maximum hold"
              : "No specified hold limit"}{" "}
            · {order.dry_hours}h drying
          </p>
          <h3>Production journey</h3>
          {result.plan.operations
            .filter((t) => t.order_id === detail)
            .map((t, i) => (
              <div className="row" key={i}>
                <div>
                  <b>
                    {labels[t.stage]} · {t.line}
                  </b>
                  <p>
                    {stamp(t.start)} – {t.end.slice(11)}
                  </p>
                </div>
                <span>
                  Lot {t.batch} {t.record}
                  {t.parts ? " · " + t.parts + " parts" : ""}
                </span>
              </div>
            ))}
          {data.updates
            .filter((m) => m.orders.includes(order.order_id))
            .map((m) => (
              <Source item={m} key={m.id} />
            ))}
        </Modal>
      )}
      {machine && (
        <Modal
          title={
            machine + " · " + data.lines.find((l) => l.line === machine)?.name
          }
          close={() => setMachine("")}
        >
          <h3>Planning rates</h3>
          {data.rates
            .filter((r) => r.line === machine)
            .map((r) => (
              <p key={r.format}>
                {r.format} · {r.parts_per_hour.toFixed(1)} parts/hour
              </p>
            ))}
          {!demo && machine === "B2" && (
            <div className="note warning">
              Steel blocked pending quality approval. Stainless is allowed.
            </div>
          )}
          {!demo && machine.startsWith("B") && (
            <p>Only two coating lines may run together after 14:00 Thursday.</p>
          )}
          {result.downtime
            .filter((t) => t.line === machine)
            .map((t, i) => (
              <div key={i} className="note">
                {t.reason} · {stamp(t.start)} – {stamp(t.end)}
              </div>
            ))}
          <h3>Assigned work</h3>
          {result.plan.operations
            .filter((t) => t.line === machine)
            .map((t, i) => (
              <button
                key={i}
                className="row"
                onClick={() => {
                  setMachine("");
                  setDetail(t.order_id);
                }}
              >
                #{t.order_id} · {labels[t.stage]}
                <p>
                  {stamp(t.start)} – {t.end.slice(11)}
                </p>
              </button>
            ))}
        </Modal>
      )}
      {updates && (
        <Modal
          title="Planning updates"
          close={() => {
            selectUpdate(undefined);
            setUpdates(false);
          }}
        >
          <p>
            Reviewed messages · January 4–8, 2027. Open an update to see its
            source.
          </p>
          {[...data.updates]
            .reverse()
            .sort(
              (a, b) =>
                Number(b.id === selectedUpdate) -
                Number(a.id === selectedUpdate),
            )
            .map((m) => (
              <div key={m.id} className="update">
                <span
                  className={
                    "badge " +
                    (["request", "unverified", "ambiguous"].includes(m.decision)
                      ? "amber"
                      : "")
                  }
                >
                  {m.decision}
                </span>
                <Source item={m} expanded={selectedUpdate === m.id} />
                <div className="flex gap-4">
                  {m.orders
                    .filter((id) => data.orders.some((o) => o.order_id === id))
                    .map((id) => (
                      <button
                        key={id}
                        className="link"
                        onClick={() => {
                          setUpdates(false);
                          selectUpdate(undefined);
                          setDetail(id);
                        }}
                      >
                        #{id} <ArrowUpRight />
                      </button>
                    ))}
                </div>
              </div>
            ))}
        </Modal>
      )}
    </>
  );
}
function App() {
  const [ready, setReady] = useState<{
      data: Snapshot;
      base: Result;
      start: Result;
    }>(),
    [error, setError] = useState("");
  useEffect(() => {
    (async () => {
      const [data, base] = await Promise.all([
        api<Snapshot>("snapshot"),
        api<Result>("schedule"),
      ]);
      const saved = sessionStorage.getItem("corvanePlan");
      setReady({
        data,
        base,
        start: saved ? await api<Result>("plan", JSON.parse(saved)) : base,
      });
    })().catch((e) => setError(e.message));
  }, []);
  return ready ? (
    <Workspace {...ready} />
  ) : (
    <div className="empty min-h-screen">
      {error ? (
        <>
          <TriangleAlert />
          <h2>{error}</h2>
          <button
            className="secondary"
            onClick={() => {
              sessionStorage.removeItem("corvanePlan");
              location.reload();
            }}
          >
            Retry original plan
          </button>
        </>
      ) : (
        <>
          <LoaderCircle className="animate-spin" />
          <h2>Preparing your weekly plan…</h2>
          <p>Checking production schedules.</p>
        </>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
