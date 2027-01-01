import { expect, test } from "@playwright/test";
import { open, watchErrors } from "./helpers";

test("navigation keeps the model and date across pages", async ({ page }) => {
  await open(page, "/?model=c&date=2022-05-26");
  await page.getByRole("link", { name: "Rankings" }).first().click();
  await expect(page).toHaveURL(/\/risk-ranking\?.*model=c/);
  await expect(page).toHaveURL(/date=2022-05-26/);
  await page.getByRole("link", { name: "Explainability" }).first().click();
  await expect(page).toHaveURL(/\/explainability\?.*model=c/);
});

test("old addresses still work", async ({ page }) => {
  for (const path of ["/?view=news", "/risk-ranking?view=sample", "/explainability?ticker=COMI"]) {
    const res = await page.goto(path, { waitUntil: "networkidle" });
    expect(res?.status(), path).toBeLessThan(400);
  }
});

test("a ranking row opens why the rank changed, and compare", async ({ page }) => {
  const done = watchErrors(page);
  await open(page, "/risk-ranking?model=b&date=2022-05-26");
  await page.getByRole("link", { name: /Why did the rank of ABUK change\?/ }).first().click();
  await page.waitForURL(/explainability.*company=ABUK/);
  await expect(page.locator("#change")).toBeVisible();

  await open(page, "/risk-ranking?model=b&date=2022-05-26");
  await page.getByRole("link", { name: "Compare ABUK with other companies" }).click();
  await page.waitForURL(/companies\/compare/);
  await expect(page.locator("#differences-title")).toBeVisible();
  done();
});

test("compare: add and remove companies, saved in the address", async ({ page }) => {
  await open(page, "/companies/compare?companies=ABUK,COMI");
  await page.getByLabel(/Add a company to compare/).selectOption("ISPH");
  await page.waitForURL((u) => (u.searchParams.get("companies") ?? "").split(",").length === 3);
  await page.getByRole("button", { name: "Remove ABUK from the comparison" }).click();
  await page.waitForURL((u) => !(u.searchParams.get("companies") ?? "").includes("ABUK"));
});

test("search opens a company and a page", async ({ page }) => {
  await open(page, "/");
  await page.keyboard.press("Control+k");
  await page.getByPlaceholder(/Ticker, English or Arabic/).fill("COMI");
  await page.keyboard.press("Enter");
  await page.waitForURL(/companies\/COMI/);
  await page.keyboard.press("Control+k");
  await page.getByPlaceholder(/Ticker, English or Arabic/).fill("Volatility heatmap");
  await page.keyboard.press("Enter");
  await page.waitForURL(/risk-ranking\/heatmap/);
});

test("articles: search, filters and clear", async ({ page }) => {
  await open(page, "/news");
  await page.fill("#f-q", "COMI");
  await page.press("#f-q", "Enter");
  await page.waitForURL(/q=COMI/);
  await page.locator("[aria-label='Filter news'] button[aria-pressed=false]", { hasText: "Negative" }).first().click();
  await page.waitForURL(/sentiment=/);
  await page.getByRole("button", { name: /Clear all/ }).click();
  await page.waitForURL((u) => !u.search.includes("q="));
});

test("settings: profile saves and theme switches", async ({ page }) => {
  await open(page, "/settings");
  const title = `Analyst ${Date.now() % 1000}`;
  await page.fill("#profile-jobTitle", title);
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Profile saved")).toBeVisible();
  await page.reload({ waitUntil: "networkidle" });
  await expect(page.locator("#profile-jobTitle")).toHaveValue(title);
  await page.locator("input[name=theme][value=light]").check({ force: true });
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await page.locator("input[name=theme][value=dark]").check({ force: true });
  await expect(page.locator("html")).toHaveClass(/dark/);
});

test("watchlists: create, add, rename, remove, delete", async ({ page }) => {
  page.on("dialog", (d) => d.accept());
  await open(page, "/watchlists");
  await page.getByRole("button", { name: "New list" }).first().click();
  await page.fill("#list-name", "E2E list");
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("heading", { name: "E2E list" })).toBeVisible();
  await page.getByRole("button", { name: "Add company" }).click();
  await page.getByPlaceholder("Ticker or name…").fill("ABUK");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Remove ABUK" })).toBeVisible();
  await page.reload({ waitUntil: "networkidle" });
  await expect(page.getByRole("heading", { name: "E2E list" })).toBeVisible();
  await page.getByRole("button", { name: "Rename E2E list" }).click();
  await page.fill("#list-name", "E2E renamed");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { name: "E2E renamed" })).toBeVisible();
  await page.getByRole("button", { name: "Remove ABUK" }).click();
  await expect(page.getByRole("button", { name: "Remove ABUK" })).toHaveCount(0);
  await page.getByRole("button", { name: "Delete E2E renamed" }).click();
  await expect(page.getByRole("heading", { name: "E2E renamed" })).toHaveCount(0);
});

test("alerts: add, pause and delete a rule", async ({ page }) => {
  page.on("dialog", (d) => d.accept());
  await open(page, "/alerts");
  const rules = page.locator("article");
  const before = await rules.count();
  await page.selectOption("#rule-kind", { index: 1 });
  await page.getByRole("button", { name: "Add rule" }).click();
  await expect(rules).toHaveCount(before + 1);
  const sw = rules.last().getByRole("switch");
  const was = await sw.getAttribute("aria-checked");
  await sw.click();
  await expect(sw).not.toHaveAttribute("aria-checked", was ?? "");
  await page.reload({ waitUntil: "networkidle" });
  await expect(rules).toHaveCount(before + 1);
  await rules.last().getByRole("button", { name: /Delete rule/ }).click();
  await expect(rules).toHaveCount(before);
});
