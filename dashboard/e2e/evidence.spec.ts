import { expect, test, type Page } from "@playwright/test";

/**
 * Evidence links in Dalil's answers: Dalil makes room (side panel on wide screens, tucked away behind a "Back to
 * conversation" bar on phones and tablets), the page opens with the same model, date and company, scrolls to the
 * exact evidence and highlights it; Back restores Dalil as it was. Suggestions are structured actions (no Gemini).
 */
const START = "/?model=analysis&date=2022-05-26";
const RANKING = "Which companies are expected to move most?";

async function openDalil(page: Page) {
  await page.getByRole("button", { name: "Open Dalil" }).first().click();
  return page.getByRole("dialog", { name: /Dalil/ });
}

async function askRanking(page: Page) {
  const panel = await openDalil(page);
  await panel.getByRole("button", { name: RANKING }).click();
  const answer = panel.locator("article").first();
  await expect(answer.getByRole("link", { name: "Open in Rankings" })).toBeVisible();
  return { panel, answer };
}

test.describe("evidence links, wide screen", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("from full screen: shrinks to the side panel, opens the evidence highlighted and focused; Back restores full screen", async ({ page }) => {
    await page.goto(START);
    const { panel, answer } = await askRanking(page);
    await panel.getByRole("button", { name: "Full screen" }).click();
    await expect(panel).toHaveAttribute("data-size", "full");
    const scrolled = await panel.locator("[data-dalil-log]").evaluate((el) => el.scrollTop).catch(() => 0);

    await answer.getByRole("link", { name: "Open in Rankings" }).click();
    await expect(page).toHaveURL(/\/risk-ranking\?model=analysis&date=2022-05-26#risk-day$/);
    await expect(panel).toBeVisible();
    await expect(panel).toHaveAttribute("data-size", "side");
    const target = page.locator("#risk-day");
    await expect(target).toHaveAttribute("data-evidence-highlight", "");
    await expect(target).toBeFocused();
    await expect(target).not.toHaveAttribute("data-evidence-highlight", "", { timeout: 4000 });
    await expect(panel.getByRole("button", { name: "Back to full screen" })).toBeVisible();

    await page.goBack();
    await expect(page).toHaveURL(START);
    await expect(panel).toHaveAttribute("data-size", "full");
    await expect(panel.locator("article").first()).toContainText("top 5 for expected volatility");
    const after = await panel.locator("[data-dalil-log]").evaluate((el) => el.scrollTop).catch(() => 0);
    expect(Math.abs(after - scrolled)).toBeLessThan(40);

    // Forward goes to the evidence again; Dalil stays as it is.
    await page.goForward();
    await expect(page).toHaveURL(/#risk-day$/);
    await expect(panel).toBeVisible();
  });

  test("from the side panel: the panel stays open beside the page", async ({ page }) => {
    await page.goto(START);
    const { panel, answer } = await askRanking(page);
    await expect(panel).toHaveAttribute("data-size", "side");
    await answer.getByRole("link", { name: "Open in Rankings" }).click();
    await expect(page).toHaveURL(/\/risk-ranking/);
    await expect(panel).toHaveAttribute("data-size", "side");
    await expect(page.locator("#risk-day")).toHaveAttribute("data-evidence-highlight", "");
  });

  test("a company's evidence highlights its own row, never another", async ({ page }) => {
    await page.goto(START);
    const panel = await openDalil(page);
    await panel.getByRole("textbox").fill("what is COMI's rank for model C on 26 May 2022?");
    await panel.getByRole("textbox").press("Enter");
    const link = panel.locator("article").last().getByRole("link", { name: "Open in Rankings" });
    await expect(link).toHaveAttribute("href", /company=COMI#risk-day$/);
    await link.click();
    const row = page.locator('tr[data-evidence-row="COMI"]');
    await expect(row).toHaveAttribute("data-evidence-highlight", "");
    await expect(page.locator("tr[data-evidence-highlight]")).toHaveCount(1);
    await expect(row).toBeInViewport();
  });

  test("why here opens Explainability at the why section with the same model, date and company", async ({ page }) => {
    await page.goto(START);
    const { panel } = await askRanking(page);
    await panel.getByRole("list", { name: "Related questions" }).getByRole("button", { name: /^Why is .* first\?/ }).click();
    const why = panel.locator("article").last();
    const link = why.getByRole("link", { name: "Open why here in Explainability" });
    await expect(link).toHaveAttribute("href", /model=analysis&date=2022-05-26&company=[A-Z]+#why$/);
    await link.click();
    await expect(page).toHaveURL(/\/explainability\?model=analysis&date=2022-05-26&company=[A-Z]+#why$/);
    await expect(page.locator("#why")).toHaveAttribute("data-evidence-highlight", "");
  });

  test("Ctrl-click opens the evidence in a new tab and leaves Dalil as it is", async ({ page, context }) => {
    await page.goto(START);
    const { panel, answer } = await askRanking(page);
    const [tab] = await Promise.all([
      context.waitForEvent("page"),
      answer.getByRole("link", { name: "Open in Rankings" }).click({ modifiers: [process.platform === "darwin" ? "Meta" : "Control"] }),
    ]);
    await tab.waitForLoadState();
    expect(tab.url()).toContain("/risk-ranking?model=analysis&date=2022-05-26");
    await expect(page).toHaveURL(START);
    await expect(panel).toBeVisible();
    await tab.close();
  });

  test("a slow page shows progress and ignores repeated clicks", async ({ page }) => {
    await page.goto(START);
    const { panel, answer } = await askRanking(page);
    await page.route("**/risk-ranking**", async (route) => {
      await new Promise((r) => setTimeout(r, 1500));
      await route.continue();
    });
    const link = answer.getByRole("link", { name: "Open in Rankings" });
    await link.click();
    await expect(link).toHaveAttribute("aria-busy", "true");
    await expect(panel.getByRole("status").filter({ hasText: "Opening the page" })).toBeVisible();
    await link.click();
    await link.click();
    await expect(page).toHaveURL(/#risk-day$/, { timeout: 15000 });
    await expect(page.locator("#risk-day")).toHaveAttribute("data-evidence-highlight", "");
    await expect(link).not.toHaveAttribute("aria-busy", "true");
  });

  test("evidence that is not on the page is reported and nothing is highlighted", async ({ page }) => {
    await page.goto(START);
    const panel = await openDalil(page);
    const answer = {
      status: "answer", language: "en", intent: "compare_models", text: "A test answer.", understood: [], points: [], table: null,
      stories: [], notes: [], sources: [{ label: "Open in Model comparison", href: "/model-comparison#not-a-section" }], buttons: [], mascot: "idle",
    };
    await page.route("**/api/dalil", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ answer, query: null }) }));
    await panel.getByRole("textbox").fill("compare the models");
    await panel.getByRole("textbox").press("Enter");
    await panel.getByRole("link", { name: "Open in Model comparison" }).click();
    await expect(page).toHaveURL(/\/model-comparison/);
    await expect(panel.getByRole("status").filter({ hasText: "not shown here" })).toBeVisible({ timeout: 10000 });
    await expect(page.locator("[data-evidence-highlight]")).toHaveCount(0);
  });

  test("a refresh on the evidence page loads it normally", async ({ page }) => {
    await page.goto(START);
    const { answer } = await askRanking(page);
    await answer.getByRole("link", { name: "Open in Rankings" }).click();
    await expect(page).toHaveURL(/#risk-day$/);
    await page.reload();
    await expect(page.locator("#risk-day")).toBeVisible();
    await expect(page.getByRole("button", { name: "Open Dalil" }).first()).toBeVisible();
  });
});

test.describe("evidence links, phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("Dalil slides away, the page shows in full, the bar brings the conversation back with the typed text", async ({ page }) => {
    await page.goto(START);
    const { panel, answer } = await askRanking(page);
    await panel.getByRole("textbox").fill("draft question");
    await answer.getByRole("link", { name: "Open in Rankings" }).click();
    await expect(page).toHaveURL(/\/risk-ranking/);
    // includeHidden: the minimized panel is hidden, and a plain role locator skips hidden elements (a race when the app is fast).
    await expect(page.getByRole("dialog", { name: /Dalil/, includeHidden: true })).toHaveAttribute("data-minimized", "true");
    await expect(panel).toBeHidden();
    const bar = page.getByRole("button", { name: "Back to conversation" });
    await expect(bar).toBeVisible();
    await expect(page.locator("#risk-day")).toHaveAttribute("data-evidence-highlight", "");
    // The bar is small: it covers at most the bottom strip of the screen.
    const box = await page.locator("[data-dalil-back] > div").boundingBox();
    expect(box!.height).toBeLessThan(64);

    await bar.click();
    await expect(panel).toBeVisible();
    await expect(panel.getByRole("textbox")).toHaveValue("draft question");
    await expect(panel.locator("article").first()).toContainText("top 5 for expected volatility");
    await expect(panel.getByRole("textbox")).toBeFocused();
  });

  test("the phone's Back restores the conversation", async ({ page }) => {
    await page.goto(START);
    const { panel, answer } = await askRanking(page);
    await answer.getByRole("link", { name: "Open in Rankings" }).click();
    await expect(panel).toBeHidden();
    await page.goBack();
    await expect(page).toHaveURL(START);
    await expect(panel).toBeVisible();
    await expect(page.getByRole("button", { name: "Back to conversation" })).toHaveCount(0);
  });

  test("Arabic app: the bar reads العودة إلى المحادثة", async ({ page, context }) => {
    // Dalil's interface follows the app language, so the bar is Arabic when the app is.
    await context.addCookies([{ name: "locale", value: "ar", url: process.env.BASE_URL ?? "http://localhost:3100" }]);
    await page.goto(START);
    await page.getByRole("button", { name: "افتح دليل" }).first().click();
    const panel = page.getByRole("dialog").first();
    await panel.getByRole("textbox").fill("ما أعلى 3 شركات في التذبذب المتوقع؟");
    await panel.getByRole("textbox").press("Enter");
    const ar = panel.locator('article[lang="ar"]').first();
    await ar.getByRole("link").first().click();
    await expect(page.getByRole("button", { name: "العودة إلى المحادثة" })).toBeVisible();
  });
});
