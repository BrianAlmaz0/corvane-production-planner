import { expect, test } from "@playwright/test";

test("overview, timeline, source records, search and filters", async ({
  page,
}) => {
  page.on("pageerror", (e) => {
    throw e;
  });
  await page.goto("/");
  const btn = (name: string) => page.getByRole("button", { name, exact: true });
  await expect(page.getByText("100%")).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: "test-results/overview.png", fullPage: true });
  await btn("Updates").click();
  await page.getByText("Tuesday requested, Thursday still committed").click();
  await expect(page.getByText(/I need to call him back/)).toBeVisible();
  await page.keyboard.press("Escape");
  await btn("Day").click();
  await btn("Next day").click();
  await expect(page.getByText("Tue 12")).toBeVisible();
  await btn("Week").click();
  await page.locator(".job.prep").first().click();
  await expect(page.getByText("Production journey")).toBeVisible();
  await btn("Close").click();
  await page.locator("button.machine").first().click();
  await expect(page.getByText("Planning rates")).toBeVisible();
  await btn("Close").click();
  await btn("Open full schedule").click();
  const steps = page.getByRole("table", { name: "Optimization improvements" });
  const strategies = page.getByRole("table", { name: "Strategy comparison" });
  await expect(steps.locator("tbody tr")).toHaveCount(3);
  await expect(strategies.locator("tbody tr")).toHaveCount(4);
  for (const table of [steps, strategies]) {
    await expect(
      table.getByRole("columnheader", { name: "Late" }),
    ).toBeVisible();
    await expect(
      table.getByRole("columnheader", { name: "Unscheduled" }),
    ).toBeVisible();
    await expect(table.getByText("At risk")).toHaveCount(0);
  }
  await expect(
    steps.locator("tbody tr").first().locator("td").nth(2),
  ).toHaveText("3");
  await expect(
    steps.locator("tbody tr").nth(1).locator("td").nth(3),
  ).toHaveText("1");
  await expect(strategies.getByText("Selected")).toHaveCount(1);
  await btn("Orders").click();
  await page.getByLabel("Search orders").fill("4113");
  await btn("#4113").click();
  await expect(page.getByText(/Estimated delivery/)).toBeVisible();
  await btn("Close").click();
  await page.getByLabel("Search orders").fill("");
  await page
    .getByLabel("Filter orders")
    .selectOption({ label: "Late or unscheduled" });
  await expect(page.locator("tbody tr")).toHaveCount(0);
});
test("preview, discard, apply, reload and reset", async ({ page }) => {
  const btn = (name: string) => page.getByRole("button", { name, exact: true });
  await page.goto("/");
  await btn("Simulate").click();
  await btn("Run simulation").click();
  await expect(page.getByText(/2 newly late/)).toBeVisible();
  await page.screenshot({ path: "test-results/scenario.png", fullPage: true });
  await btn("Discard").click();
  await btn("Machine outage").click();
  await btn("Run simulation").click();
  await expect(page.getByText(/1 newly late/)).toBeVisible();
  await btn("Discard").click();
  await btn("Overtime").click();
  await btn("Run simulation").click();
  await btn("Apply plan").click();
  await expect(page.getByText("90.9%")).toBeVisible();
  await page.getByLabel("Planning week").selectOption("2026-11-09");
  await expect(page.getByText("100%")).toBeVisible();
  await page.getByLabel("Planning week").selectOption("2027-01-11");
  await expect(page.getByText("90.9%")).toBeVisible();
  await page.reload();
  await expect(page.getByText("0h 0m")).toBeVisible();
  await btn("Reset plan").click();
  await expect(page.getByText("100%")).toBeVisible();
});
test("phone layout", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByText("100%")).toBeVisible();
  await page.screenshot({ path: "test-results/phone.png" });
  for (const name of ["Overview", "Schedule", "Orders", "Scenarios"]) {
    await page.getByRole("button", { name, exact: true }).click();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(390);
  }
});
test("accepted expedite updates all views and preserves original commitment", async ({
  page,
}) => {
  const btn = (name: string) => page.getByRole("button", { name, exact: true });
  await page.goto("/");
  await btn("Simulate").click();
  await btn("Run simulation").click();
  await expect(
    page.getByText("Newly late · #4116 Harrowgate Air"),
  ).toBeVisible();
  await btn("Apply plan").click();
  await expect(
    page.getByText("Halvard · Confirm Tuesday delivery"),
  ).toBeVisible();
  await btn("Orders").click();
  await btn("#4110").click();
  await expect(page.getByText(/Original deadline Thu, Jan 14/)).toBeVisible();
  await expect(page.getByText(/Due Tue, Jan 12/)).toBeVisible();
  await btn("Close").click();
  await page
    .getByLabel("Filter orders")
    .selectOption({ label: "Late or unscheduled" });
  await expect(page.locator("tbody tr")).toHaveCount(2);
  await btn("Schedule").click();
  await expect(page.getByText("Selected")).toBeVisible();
  await btn("Reset plan").click();
  await expect(page.getByText("100%")).toBeVisible();
});

test("replay six weeks and inspect each scheduling step", async ({ page }) => {
  page.on("pageerror", (e) => {
    throw e;
  });
  await page.goto("/");
  const week = page.getByLabel("Planning week");
  await expect(week).toHaveValue("2027-01-11");
  for (const date of ["11-09", "11-16", "11-23", "11-30", "12-07", "12-14"]) {
    await week.selectOption("2026-" + date);
    await expect(
      page.locator(".steps button[aria-pressed=true]"),
    ).toContainText("Batch splitting");
    await expect(page.locator(".job.prep").first()).toBeVisible();
    await expect(page.getByText("New scenario")).toHaveCount(0);
    if (date === "11-30")
      await expect(page.getByText("Tue 1", { exact: true })).toBeVisible();
  }
  await expect(page.getByText("19 of 20 orders · Target 95%")).toBeVisible();
  await week.selectOption("2026-11-09");
  await page.screenshot({ path: "test-results/replay.png", fullPage: true });
  for (const [step, count] of [
    ["First pass", 16],
    ["Whole orders", 21],
    ["Batch splitting", 22],
  ] as const) {
    await page.getByRole("button", { name: new RegExp(step) }).click();
    await expect(
      page.getByText(count + " of 22 orders · Target 95%"),
    ).toBeVisible();
  }
  await page.locator(".job.prep").first().click();
  await expect(page.getByText("Production journey")).toBeVisible();
  await expect(page.getByText("Simulate deadline change")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await week.selectOption("2027-01-11");
  await expect(page.getByText("New scenario")).toBeVisible();
});

test("midweek interruption, discard, approval, reload and independent replay", async ({
  page,
}) => {
  page.on("pageerror", (e) => {
    throw e;
  });
  await page.goto("/");
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await click("Start simulation");
  await click("Wed 10 AM");
  await expect(page.locator(".job.running").first()).toBeVisible();
  await click("Report disruption");
  await expect(
    page.getByText(/#4137 · Lot 1 · coat in progress/),
  ).toBeVisible();
  await page.getByLabel("Batch recovery").selectOption("hold");
  await click("Simulate impact");
  await expect(
    page.getByText(/Awaiting a recovery decision/).first(),
  ).toBeVisible();
  await click("Discard changes");
  await expect(page.getByLabel("Plan history")).toHaveValue("1");
  await click("Report disruption");
  await page.getByLabel("Batch recovery").selectOption("repeat");
  await click("Simulate impact");
  await expect(page.locator(".changes")).toBeVisible();
  await page.screenshot({ path: "test-results/midweek.png", fullPage: true });
  await click("Apply revised plan");
  await expect(page.getByLabel("Plan history")).toHaveValue("2");
  await click("Schedule");
  await expect(
    page
      .getByRole("table", { name: "Replanning comparison" })
      .locator("tbody tr"),
  ).toHaveCount(3);
  await page.reload();
  await expect(page.getByLabel("Plan history")).toHaveValue("2");
  await expect(page.locator(".job.interrupted").first()).toBeVisible();
  await page.getByLabel("Plan history").selectOption("1");
  await expect(page.getByText("Return to latest plan")).toBeVisible();
  await click("Return to latest plan");
  await expect(page.getByLabel("Plan history")).toHaveValue("2");
  await page.getByLabel("Planning week").selectOption("2026-11-09");
  await click("Start simulation");
  await click("Schedule");
  await expect(
    page
      .getByRole("table", { name: "Optimization improvements" })
      .locator("tbody tr"),
  ).toHaveCount(3);
  await expect(
    page.getByRole("table", { name: "Strategy comparison" }),
  ).toHaveCount(0);
  await click("Overview");
  await click("Wed 10 AM");
  await page.setViewportSize({ width: 390, height: 844 });
  await click("Report disruption");
  await page.getByLabel("Event type").selectOption("staff");
  await page.getByLabel("Maximum simultaneous coating lines").fill("3");
  await click("Simulate impact");
  await click("Apply revised plan");
  await expect(page.getByLabel("Plan history")).toHaveValue("2");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.getByLabel("Planning week").selectOption("2027-01-11");
  await expect(page.locator(".job.interrupted").first()).toBeVisible();
  await click("Exit simulation");
  await expect(page.getByText("100%")).toBeVisible();
});
