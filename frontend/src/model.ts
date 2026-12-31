export type Outage = {
  line: string;
  start: string;
  end: string;
  reason?: string;
};
export type Inputs = {
  overtime: boolean;
  deadlines: Record<number, string>;
  outages: Outage[];
};
export type Order = {
  order_id: number;
  customer: string;
  name: string;
  parts: number;
  unit: string;
  qty: number;
  original_qty: number;
  original_due: string;
  format: string;
  alloy: string;
  chemistry: string;
  hold_hours: number | null;
  dry_hours: number;
  raw_stock: string;
  available_at: string;
  priority: string;
  tier: string;
};
export type Message = {
  id: number;
  decision: string;
  summary: string;
  sender: string;
  received: string;
  body: string;
  orders: number[];
};
export type Snapshot = {
  week_of: string;
  rules: { overtime: { first_date: string } };
  orders: Order[];
  lines: { line: string; name: string; stage: string }[];
  updates: Message[];
  examples: Record<string, Inputs>;
  rates: { line: string; format: string; parts_per_hour: number }[];
};
export type Operation = Outage & {
  record?: string;
  moved?: boolean;
  order_id: number;
  batch: number;
  stage: string;
  parts: number;
};
export type Shipping = {
  order_id: number;
  customer: string;
  finish: string | null;
  due: string;
  estimated_delivery: string | null;
  action: string | null;
  estimated_pickup: string | null;
  delivery_contract: boolean;
};
export type Metrics = {
  on_time: number;
  parts: number;
  completed: number;
  priority_on_time: number;
  at_risk: number;
  overtime_minutes: number;
  cleaning_minutes: number;
};
export type Result = {
  strategy: string;
  scenario: Inputs;
  downtime: Outage[];
  metrics: Metrics;
  comparison: (Metrics & { strategy: string })[];
  shipping: Shipping[];
  plan: {
    orders: { order_id: number; status: string; reason: string }[];
    operations: Operation[];
  };
};
export type Preview = {
  proposed: Result;
  requests: Shipping[];
  commitments: {
    before: Metrics;
    after: Metrics;
    newly_late: number[];
    recovered: number[];
  };
  changed_orders: {
    order_id: number;
    customer: string;
    before: string | null;
    after: string | null;
  }[];
};
export async function api<T>(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const r = await fetch(
    "/api/" + path,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
          signal,
        }
      : { signal },
  );
  if (!r.ok) {
    const d = await r.json().catch(() => ({}));
    throw Error(
      typeof d.detail === "string"
        ? d.detail
        : d.detail?.[0]?.msg ||
            "Planner unavailable. Check that the backend is running.",
    );
  }
  return r.json();
}
export const days = ["Mon", "Tue", "Wed", "Thu", "Fri"];
export function weekDates(monday: string) {
  return days.map((_, i) => {
    const d = new Date(monday + "T12:00:00Z");
    d.setUTCDate(d.getUTCDate() + i);
    return d.toISOString().slice(0, 10);
  });
}
export function weekLabel(monday: string) {
  const dates = weekDates(monday);
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  }).formatRange(new Date(monday), new Date(dates[4]));
}
export const day = (s: string) =>
  new Date(s.slice(0, 10) + "T12:00").toLocaleDateString("en-US", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
export const stamp = (s?: string | null) =>
  s ? day(s) + " · " + s.slice(11, 16) : "Unscheduled";
export const duration = (m: number) =>
  Math.floor(m / 60) + "h " + (m % 60) + "m";
export const clock = (s: string) =>
  Number(s.slice(11, 13)) + Number(s.slice(14, 16)) / 60;
export const labels: Record<string, string> = {
  prep: "Prep",
  coat: "Coating",
  inspect: "Inspection",
  clean: "Cleaning",
  down: "Downtime",
};
