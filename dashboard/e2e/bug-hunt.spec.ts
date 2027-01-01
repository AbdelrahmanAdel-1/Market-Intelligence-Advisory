/** Regression tests for the bugs found in the Part 6 bug hunt (docs/bug-hunt.md). */
import { expect, test, type Page } from "@playwright/test";
import { open, watchErrors } from "./helpers";

const BASE = process.env.BASE_URL ?? "http://localhost:3100";
const arabic = (page: Page) => page.context().addCookies([{ name: "locale", value: "ar", url: BASE }]);

test("B2: an impossible date in the news filters is ignored, not an error page", async ({ page }) => {
  for (const q of ["from=2022-13-01", "from=2022-02-30", "to=2022-04-31"]) {
    await open(page, `/news?${q}`);
    await expect(page.getByText(/Something went wrong|did not load/i)).toHaveCount(0);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  }
});

test("B8: an impossible ranking date never prints 'undefined'", async ({ page }) => {
  for (const path of ["/risk-ranking?date=2022-13-45", "/explainability?date=2022-02-30&from=2022-13-01", "/companies/COMI?date=2022-00-10"]) {
    await open(page, path);
    await expect(page.locator("main")).not.toContainText("undefined");
    await expect(page.locator("main")).not.toContainText("NaN");
  }
});

test("B9: a damaged saved watchlist or alert falls back instead of breaking the page", async ({ page }) => {
  const done = watchErrors(page);
  await open(page, "/watchlists");
  for (const bad of ['{"a":1}', '[{"id":1}]', '"text"', "[null]"]) {
    await page.evaluate((v) => {
      localStorage.setItem("mia.watchlists.v2", v);
      localStorage.setItem("mia.alerts.v2", v);
      localStorage.setItem("mia.watchlists.selected", "{}");
    }, bad);
    for (const path of ["/watchlists", "/alerts"]) {
      await open(page, path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expect(page.getByText(/Something went wrong/i)).toHaveCount(0);
    }
  }
  await page.evaluate(() => localStorage.clear());
  done();
});

test("B7: Arabic pages show Arabic industry names and chart captions", async ({ page }) => {
  await arabic(page);
  await open(page, "/companies");
  await expect(page.locator("main")).not.toContainText(/Banks|Real Estate|Basic Resources|Industrial Goods/);
  await open(page, "/news-analysis/market");
  await expect(page.locator("main")).not.toContainText("Articles per week, all 15 companies");
  await expect(page.locator("main")).not.toContainText("Typical daily price move that week");
});

test("B5: the news coverage tile keeps the study year and the ranked days apart", async ({ page }) => {
  await open(page, "/news-analysis/SUGR");
  await expect(page.locator("main")).toContainText(/articles\s*in the study year\. News on \d+ of the \d+ ranked days \(from /);
});

test("Arabic Data page: swimlane column headers take at most two lines and keep the full name in a tooltip", async ({ page }) => {
  await arabic(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/data-universe");
  const heads = page.locator("thead th > span[title]:has(> span[aria-hidden])");
  const n = await heads.count();
  expect(n).toBeGreaterThan(0);
  for (let i = 0; i < n; i++) {
    const { lines, title } = await heads.nth(i).evaluate((el) => {
      const line = el.querySelector("span[aria-hidden]") as HTMLElement;
      const lh = line.getBoundingClientRect().height;
      const visible = [...el.children].filter((c) => !c.classList.contains("sr-only")) as HTMLElement[];
      const h = visible.reduce((sum, c) => sum + c.getBoundingClientRect().height, 0);
      return { lines: Math.round(h / lh), title: el.getAttribute("title") ?? "" };
    });
    expect(lines, `header ${i}`).toBeLessThanOrEqual(2);
    expect(title.length, `tooltip ${i}`).toBeGreaterThan(10);
  }
});

test("B7: the company not-found page follows the Arabic language", async ({ page }) => {
  await arabic(page);
  await page.goto("/companies/ZZZZ", { waitUntil: "networkidle" });
  await expect(page.getByText("لا شركة بهذا الرمز")).toBeVisible();
  await expect(page.getByText("No company with that ticker")).toHaveCount(0);
});

test("B7: in Arabic, chart axis numbers stay beside the plot, not over the bars", async ({ page }) => {
  await arabic(page);
  await open(page, "/news-analysis/market");
  const charts = page.locator(".recharts-wrapper:has(.recharts-cartesian-grid)");
  const n = await charts.count();
  expect(n).toBeGreaterThan(0);
  for (let i = 0; i < n; i++) {
    const overlap = await charts.nth(i).evaluate((el) => {
      const grid = el.querySelector(".recharts-cartesian-grid")?.getBoundingClientRect();
      if (!grid) return 0;
      // Value-axis labels are the numeric ones (the time axis shows month names).
      const ticks = [...el.querySelectorAll(".recharts-cartesian-axis-tick-value")]
        .filter((t) => /^[\d.,%\u2212+-]+$/.test((t.textContent ?? "").trim()))
        .map((t) => t.getBoundingClientRect());
      if (!ticks.length) return -1;
      return Math.max(0, ...ticks.map((t) => Math.min(t.right, grid.right) - Math.max(t.left, grid.left)));
    });
    expect(overlap, `chart ${i}: no value-axis numbers found`).toBeGreaterThanOrEqual(0);
    expect(overlap, `chart ${i}: axis numbers overlap the plot by ${overlap}px`).toBeLessThanOrEqual(2);
  }
});

// ── round 2 (docs/bug-hunt.md) ────────────────────────────────────────────────────────────────────────────────
test("R2-1: a very long word in Dalil wraps instead of scrolling the chat sideways", async ({ page }) => {
  await page.route("**/api/dalil", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ answer: { status: "refused", language: "en", intent: "unsupported", text: "I can only answer questions about the stocks in this app.", understood: [], points: [], table: null, stories: [], notes: [], sources: [], mascot: "idle", buttons: [] }, query: null }) }));
  await open(page, "/risk-ranking");
  await page.getByRole("button", { name: "Open Dalil" }).click();
  const panel = page.getByRole("dialog", { name: /Dalil/ });
  await panel.getByRole("textbox").fill("x".repeat(250));
  await panel.getByRole("textbox").press("Enter");
  await expect(panel.locator("article").first()).toBeVisible();
  const log = panel.getByRole("log");
  const over = await log.evaluate((el) => el.scrollWidth - el.clientWidth);
  expect(over).toBeLessThanOrEqual(1);
});

test("R2-2: closing the search palette with Esc gives focus back", async ({ page }) => {
  await open(page, "/");
  const trigger = page.getByRole("button", { name: /Search/ }).first();
  await trigger.click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
});

test("R2-3: the compare page names companies it leaves out", async ({ page }) => {
  await open(page, "/companies/compare?companies=ABUK,COMI,SUGR,ETEL,ZZZZ");
  const note = page.locator("[data-compare-dropped]");
  await expect(note).toContainText("ETEL left out: up to 3 companies");
  await expect(note).toContainText("ZZZZ is not among the 15 companies");
});

test("R2-4: a news page past the end opens the last page", async ({ page }) => {
  await open(page, "/news?page=9999");
  await expect(page).toHaveURL(/page=\d{1,3}(&|$)/);
  await expect(page.getByText("No more results")).toHaveCount(0);
});

test("R2-5: an alert threshold that is not a whole number gets our message, in Arabic too", async ({ page }) => {
  await arabic(page);
  await open(page, "/alerts");
  await page.locator("#rule-kind").selectOption("rank-move");
  await page.locator("#rule-threshold").fill("2.5");
  await expect(page.locator("form").getByRole("alert")).toContainText("أدخل عددًا صحيحًا من 1 إلى 14.");
});
