import { expect, test } from "@playwright/test";
import { MODELS, SHARED_DATE, expectModel, expectNoOutage, open, watchErrors } from "./helpers";

/** Every model-based feature, once per model. The test names form the feature x model table. */
for (const m of MODELS) {
  test.describe(`model ${m.letter}`, () => {
    test(`overview / model ${m.letter}`, async ({ page }) => {
      const done = watchErrors(page);
      await open(page, `/?model=${m.param}&date=${SHARED_DATE}`);
      await expectModel(page, m.letter);
      await expectNoOutage(page);
      await expect(page.locator("[data-tour=compare]")).toBeVisible();
      await expect(page.locator("#does-news-help")).toContainText(/no evidence of improvement in this test period/i);
      done();
    });

    test(`ranking and replay / model ${m.letter}`, async ({ page }) => {
      const done = watchErrors(page);
      await open(page, `/risk-ranking?model=${m.param}&date=${SHARED_DATE}`);
      await expectModel(page, m.letter);
      await expectNoOutage(page);
      await expect(page.locator("#risk-day-title")).toContainText("26 May 2022");

      await page.getByRole("button", { name: "Play the replay" }).click();
      await page.waitForTimeout(1500);
      await page.getByRole("button", { name: "Pause the replay" }).click();
      await page.getByRole("button", { name: "Next prediction day", exact: true }).click();
      await expect(page).not.toHaveURL(new RegExp(`date=${SHARED_DATE}`));

      await open(page, `/risk-ranking?model=${m.param}&date=${SHARED_DATE}`);
      await page.getByRole("tab", { name: "What happened next" }).click();
      await expect(page.getByLabel(/^Predicted against actual rank/)).toBeVisible();
      await page.getByRole("tab", { name: "Side by side" }).click();
      await expect(page).toHaveURL(/vs=/);
      done();
    });

    for (const view of ["predicted", "error"] as const) {
      test(`heatmap ${view} view and cell link / model ${m.letter}`, async ({ page }) => {
        const done = watchErrors(page);
        await open(page, `/risk-ranking/heatmap?model=${m.param}&heat=${view}`);
        await expectNoOutage(page);
        const grid = page.getByRole("grid");
        await expect(grid).toBeVisible();
        const cell = grid.locator("a[href]").last();
        const href = await cell.getAttribute("href");
        expect(href).toMatch(/^\/(explainability|companies)/);
        if (href!.startsWith("/explainability") && m.param !== "a") expect(href).toContain("model=");
        await cell.click();
        await page.waitForURL((u) => u.pathname.startsWith("/explainability") || u.pathname.startsWith("/companies"));
        await expectNoOutage(page);
        done();
      });
    }

    test(`why did the rank change / model ${m.letter}`, async ({ page }) => {
      const done = watchErrors(page);
      await open(page, `/explainability?model=${m.param}&date=${SHARED_DATE}&company=ABUK#change`);
      await expectModel(page, m.letter);
      await expectNoOutage(page);
      const change = page.locator("#change");
      await expect(change).toContainText("not real-world causes");
      expect(await change.locator("ul[aria-label='Score change, part by part'] li").count()).toBeGreaterThan(1);
      done();
    });

    test(`company comparison / model ${m.letter}`, async ({ page }) => {
      const done = watchErrors(page);
      await open(page, `/companies/compare?companies=ABUK,COMI&model=${m.param}&date=${SHARED_DATE}`);
      await expectModel(page, m.letter);
      await expectNoOutage(page);
      await expect(page.locator("#differences-title")).toBeVisible();
      await expect(page.locator("#rank-history-title")).toBeVisible();
      done();
    });

    test(`company page volatility tab / model ${m.letter}`, async ({ page }) => {
      const done = watchErrors(page);
      await open(page, `/companies/ABUK?tab=risk&model=${m.param}&date=${SHARED_DATE}`);
      await expectModel(page, m.letter);
      await expectNoOutage(page);
      await expect(page.getByText(`Place in model ${m.letter}'s volatility ranking, day by day`)).toBeVisible();
      done();
    });

    test(`companies, watchlists and alerts / model ${m.letter}`, async ({ page }) => {
      const done = watchErrors(page);
      for (const path of ["/companies", "/watchlists", "/alerts"]) {
        await open(page, `${path}?model=${m.param}&date=${SHARED_DATE}`);
        await expectModel(page, m.letter);
        await expectNoOutage(page);
      }
      done();
    });
  });
}

test("models comparison shows all four models and the baseline", async ({ page }) => {
  const done = watchErrors(page);
  await open(page, "/model-comparison");
  await expectNoOutage(page);
  for (const m of MODELS) await expect(page.getByText(m.label, { exact: true }).first()).toBeVisible();
  await expect(page.locator("#limits")).toBeVisible();
  done();
});

test("an invalid date for model D moves to the nearest valid day and says so", async ({ page }) => {
  await open(page, "/risk-ranking?model=d&date=2022-07-31");
  await expect(page.getByText(/Model D has no prediction for 31 Jul 2022/)).toBeVisible();
});
