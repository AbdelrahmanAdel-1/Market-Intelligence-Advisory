import { expect, request as pwRequest, test } from "@playwright/test";

/**
 * Dalil in the real interface. Suggestions and buttons send structured actions, so these tests spend no
 * Gemini requests; outages are simulated by intercepting the dashboard's own /api/dalil route.
 */
const PAGE = "/risk-ranking?model=analysis&date=2022-05-26";

test.describe("Dalil", () => {
  test("opens from the launcher, answers a suggestion with evidence, and closes with Esc", async ({ page }) => {
    await page.goto(PAGE);
    const launcher = page.getByRole("button", { name: "Open Dalil" });
    await expect(launcher).toBeVisible();
    await launcher.click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await expect(panel).toBeVisible();
    await expect(launcher).toBeHidden();
    await expect(panel).toContainText("Every answer comes with its evidence.");
    await expect(panel).toContainText("كل إجابة ومعها دليلها.");
    await expect(panel).toContainText("Questions are processed by Google Gemini");

    await panel.getByRole("button", { name: "Which companies are expected to move most?" }).click();
    const answer = panel.locator("article").first();
    await expect(answer).toContainText("Model C (Price + news analysis) top 5 for expected volatility on 26 May 2022");
    await expect(answer).toContainText("What I understood:");
    await expect(answer).toContainText("Historical study, Aug 2021 to Jul 2022.");
    await expect(answer).toContainText("Model C is early research.");
    const evidence = answer.getByRole("link", { name: "Risk ranking" });
    await expect(evidence).toHaveAttribute("href", "/risk-ranking?model=analysis&date=2022-05-26");

    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    await expect(launcher).toBeFocused();
  });

  test("follow-up buttons and Arabic answers", async ({ page }) => {
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await panel.getByRole("button", { name: "Which companies are expected to move most?" }).click();
    await panel.locator("article").first().getByRole("button", { name: /^Why is .* first\?$/ }).click();
    const why = panel.locator("article").nth(1);
    await expect(why).toContainText("This explains why the model gave this rank, not why the real stock moved.");
    await expect(why.getByRole("link", { name: "Explainability: why here" })).toHaveAttribute("href", /\/explainability\?model=analysis&date=2022-05-26&company=[A-Z]+#why/);

    await panel.getByRole("button", { name: "Clear the conversation" }).click();
    await panel.locator('button[lang="ar"]').first().click();
    const ar = panel.locator('article[dir="rtl"][lang="ar"]').first();
    await expect(ar).toContainText("التذبذب المتوقع");
    await expect(ar).toContainText("دراسة تاريخية");
  });

  test("an unavailable date is offered as buttons, never switched silently", async ({ page }) => {
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await page.selectOption("#dalil-model", "sentiment");
    await page.fill("#dalil-date", "2022-07-31");
    await panel.getByRole("button", { name: "Which companies are expected to move most?" }).click();
    const ask = panel.locator("article").first();
    await expect(ask).toContainText("Model B (Price + sentiment) has no ranking for 31 Jul 2022. Nearest prediction days:");
    await ask.getByRole("button", { name: "22 Jun 2022" }).click();
    await expect(panel.locator("article").nth(1)).toContainText("on 22 Jun 2022");
  });

  test("an outage shows the fixed message, keeps the question and offers Retry; the page keeps working", async ({ page }) => {
    await page.route("**/api/dalil", (route) =>
      route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ answer: { status: "unavailable", language: "en", intent: "none", text: "Dalil is unavailable right now. The rest of the dashboard still works.", understood: [], points: [], table: null, stories: [], notes: [], sources: [], buttons: [], mascot: "error" }, query: null }) }),
    );
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await panel.getByLabel("Ask Dalil about the data in this app").fill("top 3 on this day");
    await page.keyboard.press("Enter");
    await expect(panel.locator("article").first()).toContainText("Dalil is unavailable right now. The rest of the dashboard still works.");
    await expect(panel.getByLabel("Ask Dalil about the data in this app")).toHaveValue("top 3 on this day");
    await expect(panel.getByRole("button", { name: "Retry" })).toBeVisible();
    await page.getByRole("button", { name: "Close Dalil" }).click();
    await expect(page.locator("#risk-day")).toBeVisible();
  });

  test("Shift+Enter adds a line instead of sending", async ({ page }) => {
    let sent = 0;
    await page.route("**/api/dalil", (route) => {
      sent++;
      return route.abort();
    });
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const box = page.getByLabel("Ask Dalil about the data in this app");
    await box.fill("first line");
    await box.press("Shift+Enter");
    await box.pressSequentially("second");
    await expect(box).toHaveValue("first line\nsecond");
    expect(sent).toBe(0);
  });

  test("hidden during the guided demo", async ({ page }) => {
    await page.goto("/risk-ranking?tour=1&date=2022-05-26");
    await expect(page.getByRole("heading", { name: "The volatility ranking" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Open Dalil" })).toHaveCount(0);
  });

  test("the assistant cannot be called without a session or without the server secret", async ({ baseURL }) => {
    const anon = await pwRequest.newContext({ baseURL, storageState: { cookies: [], origins: [] } });
    const r = await anon.post("/api/dalil", { data: { action: { intent: "capabilities", language: "en" } } });
    expect(r.status()).toBe(401);
    const api = await pwRequest.newContext({ baseURL: process.env.API_BASE_URL ?? "http://localhost:8000" });
    const direct = await api.post("/v1/assistant/ask", { data: { user: "e2e_user_000", action: { intent: "capabilities", language: "en" } } });
    expect(direct.status()).toBe(401);
    await anon.dispose();
    await api.dispose();
  });
});
