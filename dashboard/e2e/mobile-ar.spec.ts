/**
 * An iPhone-size screen in Arabic (Playwright's WebKit with the iPhone 13 profile; playwright.cross.config.ts).
 * WebKit here is the engine Safari uses, not a real iPhone: touch hardware, the Safari toolbar, iOS fonts and
 * memory limits are not tested.
 */
import { expect, test, type Page } from "@playwright/test";

const BASE = process.env.BASE_URL ?? "http://localhost:3100";
const PAGES = ["/", "/risk-ranking", "/model-comparison", "/explainability", "/news-analysis", "/news", "/nlp-quality",
  "/companies", "/companies/ABUK", "/companies/compare", "/watchlists", "/alerts", "/data-universe", "/settings"];

test.beforeEach(async ({ page }) => {
  await page.context().addCookies([{ name: "locale", value: "ar", url: BASE }]);
});

const errors = (page: Page) => {
  const seen: string[] = [];
  page.on("pageerror", (e) => seen.push(e.message));
  return () => expect(seen, "uncaught page errors").toEqual([]);
};

test("every main page opens in Arabic, right to left, without sideways scrolling", async ({ page }) => {
  const done = errors(page);
  for (const path of PAGES) {
    const res = await page.goto(path, { waitUntil: "networkidle" });
    expect(res?.status(), path).toBeLessThan(400);
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await expect(page.getByRole("heading", { level: 1 }), path).toBeVisible();
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(wide, `${path} scrolls sideways by ${wide}px`).toBeLessThanOrEqual(1);
  }
  done();
});

test("the menu opens and moves between pages", async ({ page }) => {
  await page.goto("/", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "افتح القائمة" }).click();
  await page.getByRole("link", { name: "الترتيب", exact: true }).first().click();
  await page.waitForURL(/\/risk-ranking/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});

test("the guided demo runs through all six steps in Arabic", async ({ page }) => {
  const done = errors(page);
  await page.goto("/", { waitUntil: "networkidle" });
  await page.locator("[data-start-demo]").click();
  const card = page.locator("[data-tour-card]");
  for (let n = 1; n <= 6; n++) {
    await page.waitForURL((u) => u.searchParams.get("tour") === String(n));
    await expect(card).toBeVisible();
    await expect(card).toContainText(`الخطوة ${n} من 6`);
    await expect(card).not.toContainText("لم يُحمَّل");
    const box = await card.boundingBox();
    expect(box && box.x >= 0 && box.x + box.width <= 390 + 1, `step ${n} card fits the screen`).toBe(true);
    if (n < 6) await card.getByRole("button", { name: /^التالي/ }).click();
  }
  await card.getByRole("button", { name: "إنهاء" }).click();
  await expect(card).toHaveCount(0);
  done();
});

test("Dalil opens from the header, answers a suggestion and a typed Arabic question, and closes", async ({ page }) => {
  const done = errors(page);
  await page.goto("/risk-ranking?model=analysis&date=2022-05-26", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "افتح دليل" }).first().click();
  const panel = page.getByRole("dialog", { name: /دليل/ });
  await expect(panel).toBeVisible();
  const box = await panel.boundingBox();
  expect(box && box.width <= 390 + 1).toBe(true);
  await panel.getByRole("list", { name: "أسئلة مقترحة" }).getByRole("button").first().click();
  const first = panel.locator('article[dir="rtl"][lang="ar"]').first();
  await expect(first).toBeVisible();
  await expect(first).toContainText("دراسة تاريخية");
  await panel.getByRole("textbox").fill("ما أعلى 3 شركات في التذبذب المتوقع؟");
  await panel.getByRole("button", { name: "أرسل" }).click();
  await expect(panel.locator('article[dir="rtl"][lang="ar"]').nth(1)).toContainText("التذبذب المتوقع");
  await panel.getByRole("button", { name: "أغلق دليل" }).click();
  await expect(panel).toBeHidden();
  done();
});
