import { expect, test, type Page } from "@playwright/test";
import { open, watchErrors } from "./helpers";

const card = (page: Page) => page.locator("[data-tour-card]");

async function atStep(page: Page, n: number, path: RegExp) {
  await page.waitForURL((u) => u.searchParams.get("tour") === String(n));
  await expect(page).toHaveURL(path);
  await expect(card(page)).toBeVisible();
  await expect(card(page)).toContainText(`${n} of 6`);
  await expect(card(page)).not.toContainText("did not load");
}

test("the guided demo runs through all six steps", async ({ page }) => {
  const done = watchErrors(page);
  await open(page, "/");
  await page.locator("[data-start-demo]").click();
  await atStep(page, 1, /\/risk-ranking/);
  await card(page).getByRole("button", { name: /Next/ }).click();
  await atStep(page, 2, /\/risk-ranking/);
  await page.keyboard.press("ArrowRight");
  await atStep(page, 3, /\/explainability.*company=ABUK/);
  await page.reload({ waitUntil: "networkidle" });
  await atStep(page, 3, /\/explainability/);
  await card(page).getByRole("button", { name: /Back/ }).click();
  await atStep(page, 2, /\/risk-ranking/);
  await page.keyboard.press("ArrowRight");
  await atStep(page, 3, /\/explainability/);
  await page.keyboard.press("ArrowRight");
  await atStep(page, 4, /localhost:\d+\/\?/);
  await page.keyboard.press("ArrowRight");
  await atStep(page, 5, /localhost:\d+\/\?/);
  await page.keyboard.press("ArrowRight");
  await atStep(page, 6, /\/model-comparison/);
  await card(page).getByRole("button", { name: "Finish" }).click();
  await expect(card(page)).toHaveCount(0);
  await expect(page).not.toHaveURL(/tour=/);
  done();
});

test("Esc leaves the demo", async ({ page }) => {
  await open(page, "/risk-ranking?date=2022-05-26&tour=2");
  await expect(card(page)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(card(page)).toHaveCount(0);
  await expect(page).not.toHaveURL(/tour=/);
});
