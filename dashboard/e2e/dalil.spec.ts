import { expect, request as pwRequest, test, type Page } from "@playwright/test";

/**
 * Dalil in the real interface. Suggestions and buttons send structured actions, so these tests spend no
 * Gemini requests; outages are simulated by intercepting the dashboard's own /api/dalil route.
 */
const PAGE = "/risk-ranking?model=analysis&date=2022-05-26";

const PAGES = ["/", "/risk-ranking", "/risk-ranking/heatmap", "/model-comparison", "/explainability", "/news-analysis", "/news",
  "/nlp-quality", "/companies", "/companies/ABUK", "/companies/compare", "/watchlists", "/alerts", "/data-universe", "/settings"];

/** Visible page elements (data, controls, text) that Dalil's launcher or first-visit bubble overlaps. */
async function overlaps(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const visible = (el: Element): DOMRect | null => {
      let r = el.getBoundingClientRect();
      if (r.width <= 2 || r.height <= 2) return null;
      for (let a = el.parentElement; a; a = a.parentElement) {   // clipped by a scroll container: only the visible part
        const st = getComputedStyle(a);
        if (st.overflowX !== "visible" || st.overflowY !== "visible") {
          const c = a.getBoundingClientRect();
          const left = Math.max(r.left, c.left), right = Math.min(r.right, c.right), top = Math.max(r.top, c.top), bottom = Math.min(r.bottom, c.bottom);
          if (right <= left || bottom <= top) return null;
          r = new DOMRect(left, top, right - left, bottom - top);
        }
      }
      return r;
    };
    // A launcher in the sticky header is compared with the header's own controls only: page content scrolling
    // under the header is covered by the header itself, not by Dalil.
    const mine = [...document.querySelectorAll("[data-dalil-launcher], [data-dalil-bubble]")]
      .map((el) => ({ r: visible(el), inHeader: !!el.closest("[data-app-header]") }))
      .filter((m): m is { r: DOMRect; inHeader: boolean } => !!m.r);
    const sel = "main a, main button, main input, main select, main textarea, main th, main td, main [role=tab], main svg, main canvas, main img, main p, main h1, main h2, main h3, main li, main label, footer a, footer p, footer img, footer button, [data-app-header] a, [data-app-header] button, [data-app-header] input";
    const hits: string[] = [];
    for (const el of document.querySelectorAll(sel)) {
      if (el.closest("[data-dalil-launcher], [data-dalil-bubble], #dalil-slot, #dalil-note")) continue;
      const st = getComputedStyle(el);
      if (st.visibility === "hidden" || st.opacity === "0") continue;
      const r = visible(el);
      if (!r) continue;
      for (const { r: b, inHeader } of mine) {
        if (inHeader && !el.closest("[data-app-header]")) continue;
        if (r.left < b.right && b.left < r.right && r.top < b.bottom && b.top < r.bottom) hits.push(`${el.tagName} "${(el.textContent ?? "").trim().slice(0, 30)}" at ${[r.left, r.top, r.right, r.bottom].map(Math.round)} under ${[b.left, b.top, b.right, b.bottom].map(Math.round)}`);
      }
    }
    return hits;
  });
}

test.describe("Dalil never covers the page", () => {
  for (const width of [1440, 390]) {
    test(`launcher and first-visit bubble at ${width} px, every page, top, middle and bottom`, async ({ browser }) => {
      test.setTimeout(240_000);
      const context = await browser.newContext({ storageState: "e2e/.auth/user.json", viewport: { width, height: width > 600 ? 900 : 844 } });
      await context.addInitScript(() => localStorage.removeItem("dalil:bubble-dismissed"));
      const page = await context.newPage();
      const problems: string[] = [];
      for (const path of PAGES) {
        await page.goto(path);
        await expect(page.locator("[data-dalil-bubble]:visible")).toHaveCount(1);
        await expect(page.getByRole("button", { name: "Open Dalil" })).toBeVisible();
        await page.waitForTimeout(400);
        for (const at of ["top", "middle", "bottom"] as const) {
          await page.evaluate((where) => {
            const max = document.documentElement.scrollHeight - innerHeight;
            scrollTo(0, where === "top" ? 0 : where === "middle" ? max / 2 : max);
          }, at);
          await page.waitForTimeout(150);
          for (const h of await overlaps(page)) problems.push(`${path} (${at}): ${h}`);
        }
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        if (overflow > 1) problems.push(`${path}: page wider than the screen by ${overflow}px`);
      }
      expect(problems).toEqual([]);
      await context.close();
    });
  }
});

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
    // The welcome follows the app language: the Arabic line is checked in Arabic mode (i18n.spec.ts).
    await expect(panel).not.toContainText("كل إجابة ومعها دليلها.");
    await expect(panel).toContainText("Answers come only from this app's data");
    await expect(panel).not.toContainText("personal information");   // the full notice is behind the info button
    await panel.getByRole("button", { name: "About Dalil's answers" }).click();
    await expect(panel).toContainText("Dalil answers only from this app's data, with our own fixed sentences.");
    await expect(panel).toContainText("Some questions are processed by Google Gemini to understand them. Do not enter personal information.");
    await expect(panel).toContainText("تُعالَج بعض الأسئلة عبر Google Gemini لفهمها. لا تُدخل معلومات شخصية.");
    await panel.getByRole("button", { name: "About Dalil's answers" }).click();

    await panel.getByRole("button", { name: "Which companies are expected to move most?" }).click();
    const answer = panel.locator("article").first();
    await expect(answer).toContainText("Model C (Price + news events) top 5 for expected volatility on 26 May 2022");
    await expect(answer.getByRole("list", { name: "What I understood" })).toBeVisible();
    await expect(answer).toContainText("Historical study, Aug 2021 to Jul 2022.");
    await expect(answer).toContainText("Model C is early research.");
    const evidence = answer.getByRole("link", { name: "Open in Rankings" });
    await expect(evidence).toHaveAttribute("href", "/risk-ranking?model=analysis&date=2022-05-26#risk-day");

    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    await expect(launcher).toBeFocused();
  });

  test("follow-up buttons and Arabic answers", async ({ page }) => {
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await panel.getByRole("button", { name: "Which companies are expected to move most?" }).click();
    const first = panel.locator("article").first();
    const related = first.getByRole("list", { name: "Related questions" });
    await expect(related.getByRole("button")).toHaveCount(4);
    await expect(related).toContainText("Compare the models");
    await related.getByRole("button", { name: /^Why is .* first\?$/ }).click();
    const why = panel.locator("article").nth(1);
    // The earlier answer keeps the question that was picked, inactive and marked; its other suggestions are inactive too.
    const earlier = first.getByRole("list", { name: "Related questions" });
    await expect(earlier.getByRole("button", { pressed: true })).toHaveText(/^Why is .* first\?/);
    for (const b of await earlier.getByRole("button").all()) await expect(b).toBeDisabled();
    await expect(why.getByRole("list", { name: "Related questions" }).getByRole("button").first()).toBeVisible();
    await expect(why).toContainText("This explains why the model gave this rank, not why the real stock moved.");
    await expect(why.getByRole("link", { name: "Open why here in Explainability" })).toHaveAttribute("href", /\/explainability\?model=analysis&date=2022-05-26&company=[A-Z]+#why/);

    await panel.getByRole("button", { name: "New chat" }).click();
    await panel.getByRole("textbox").fill("ما أعلى 3 شركات في التذبذب المتوقع؟");
    await panel.getByRole("textbox").press("Enter");
    const ar = panel.locator('article[dir="rtl"][lang="ar"]').first();
    await expect(ar).toContainText("التذبذب المتوقع");
    await expect(ar).toContainText("دراسة تاريخية");
  });

  test("small talk: a fitted bubble, the first name once, no sources, at most 3 suggestions", async ({ page }) => {
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await panel.getByRole("button", { name: "Full screen" }).click();
    const box = panel.getByRole("textbox");
    const started = Date.now();
    await box.fill("hiiii 👋");
    await box.press("Enter");
    const hi = panel.locator("article").filter({ has: page.locator("[data-talk]") }).first();
    await expect(hi.locator("[data-talk]")).toContainText("E2E");
    expect(Date.now() - started).toBeGreaterThanOrEqual(400);
    await expect(hi.getByRole("link")).toHaveCount(0);
    await expect(hi.getByRole("list", { name: "What I understood" })).toHaveCount(0);
    expect(await hi.getByRole("button").count()).toBeLessThanOrEqual(3);
    // The bubble fits its text: narrower than the message column.
    const bubble = await hi.locator("[data-talk]").boundingBox();
    const column = await hi.locator("[data-talk]").locator("..").boundingBox();
    expect(bubble!.width).toBeLessThan(column!.width);

    // The name is used at most once per conversation, and the same reply never comes twice in a row.
    await box.fill("hello");
    await box.press("Enter");
    const again = panel.locator("[data-talk]").nth(1);
    await expect(again).toBeVisible();
    await expect(again).not.toContainText("E2E");
    expect(await again.textContent()).not.toBe(await panel.locator("[data-talk]").first().textContent());

    await box.fill("السلام عليكم");
    await box.press("Enter");
    await expect(panel.locator("[data-talk]").nth(2)).toContainText("وعليكم السلام");
    await box.fill("shokran");
    await box.press("Enter");
    await expect(panel.locator('article[lang="ar"] [data-talk]').last()).toBeVisible();
  });

  test("a greeting in front of a question gets the greeting and the real answer", async ({ page }) => {
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await panel.getByRole("textbox").fill("hi, compare the models");
    await panel.getByRole("textbox").press("Enter");
    const a = panel.locator("article").last();
    await expect(a).toContainText(/^.*Hi E2E! On the unseen test days/);
    await expect(a.getByRole("link", { name: "Open in Model comparison" })).toBeVisible();
  });

  test("follow-ups use the last answer: and model B? / why?", async ({ page }) => {
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    const box = panel.getByRole("textbox");
    await box.fill("what is COMI's rank for model A on 26 May 2022?");
    await box.press("Enter");
    await expect(panel.locator("article").last()).toContainText("COMI");
    await box.fill("and model B?");
    await box.press("Enter");
    await expect(panel.locator("article").last()).toContainText("Model B");
    await box.fill("why?");
    await box.press("Enter");
    await expect(panel.locator("article").last()).toContainText("not why the real stock moved");
  });

  test("an unavailable date is offered as buttons, never switched silently", async ({ page }) => {
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    // The date chip only offers real prediction days, so the unavailable day is typed.
    await panel.getByRole("textbox").fill("Top 5 most volatile companies for model B on 31 Jul 2022");
    await panel.getByRole("textbox").press("Enter");
    const ask = panel.locator("article").first();
    await expect(ask).toContainText("Model B (Price + news tone) has no ranking for 31 Jul 2022. Nearest prediction days:");
    await ask.getByRole("button", { name: "22 Jun 2022" }).click();
    await expect(panel.locator("article").nth(1)).toContainText("on 22 Jun 2022");
  });

  test("an outage shows the fixed message, clears the box and offers Retry; the page keeps working", async ({ page }) => {
    await page.route("**/api/dalil", (route) =>
      route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ answer: { status: "unavailable", language: "en", intent: "none", text: "Dalil is unavailable right now. The rest of the dashboard still works.", understood: [], points: [], table: null, stories: [], notes: [], sources: [], buttons: [], mascot: "error" }, query: null }) }),
    );
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await panel.getByLabel("Ask Dalil about the data in this app").fill("top 3 on this day");
    await page.keyboard.press("Enter");
    await expect(panel.locator("article").first()).toContainText("Dalil is unavailable right now. The rest of the dashboard still works.");
    await expect(panel.getByLabel("Ask Dalil about the data in this app")).toHaveValue("");
    await expect(panel.getByRole("button", { name: "Retry" })).toBeVisible();
    await page.getByRole("button", { name: "Close Dalil" }).click();
    await expect(page.locator("#risk-day")).toBeVisible();
  });

  test("asked for the best company, Dalil never chooses and offers volatility options", async ({ page }) => {
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await panel.getByRole("textbox").fill("What is the best company?");
    await panel.getByRole("textbox").press("Enter");
    const ask = panel.locator("article").first();
    await expect(ask).toContainText("Dalil ranks companies by expected volatility");
    const options = ask.getByRole("list", { name: "Pick one" });
    await expect(options.getByRole("button")).toHaveText(["Most volatile", "Least volatile", "Compare models"]);
    await options.getByRole("button", { name: "Least volatile" }).click();
    const least = panel.locator("article").nth(1);
    await expect(least.locator("figure")).toContainText("Least volatile first");
  });

  test("a refusal never repeats the previous message's buttons", async ({ page }) => {
    const refused = { status: "refused", language: "en", intent: "unsupported", text: "I can only answer questions about the stocks in this app: their volatility rankings, news and model results.", understood: [], points: [], table: null, stories: [], notes: [], sources: [], mascot: "idle",
      buttons: [{ label: "What can Dalil do?", action: { intent: "capabilities", language: "en" } }, { label: "Does news help?", action: { intent: "news_help", language: "en" } }] };
    await page.route("**/api/dalil", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ answer: refused, query: null }) }));
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    for (const q of ["Who won the last World Cup?", "What is the weather tomorrow?"]) {
      await panel.getByRole("textbox").fill(q);
      await panel.getByRole("textbox").press("Enter");
      await expect(panel.getByRole("textbox")).toHaveValue("");
    }
    const second = panel.locator("article").nth(1);
    await expect(second).toContainText("I can only answer questions about the stocks in this app");
    const labels = await second.getByRole("list", { name: "Try one of these" }).getByRole("button").allTextContents();
    expect(labels.length).toBeGreaterThan(0);
    expect(labels).not.toContain("What can Dalil do?");
    expect(labels).not.toContain("Does news help?");
  });

  test("full screen keeps the conversation; Esc leaves full screen first, then closes", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await panel.getByRole("button", { name: "Which companies are expected to move most?" }).click();
    await expect(panel.locator("article").first()).toContainText("top 5");
    await panel.getByRole("textbox").fill("draft");
    await panel.getByRole("button", { name: "Full screen" }).click();
    await expect(panel.getByRole("button", { name: "Exit full screen" })).toBeVisible();
    // The width animates for 300 ms (so evidence links can shrink it smoothly); wait for it to settle.
    await expect.poll(async () => (await panel.boundingBox())!.width).toBeGreaterThan(1400);
    await expect(panel.locator("article")).toHaveCount(1);
    await expect(panel.getByRole("textbox")).toHaveValue("draft");
    await page.keyboard.press("Escape");
    await expect(panel.getByRole("button", { name: "Full screen" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
  });

  test("old options stay visible, inactive, with the chosen one marked", async ({ page }) => {
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await panel.getByRole("textbox").fill("What is the best company?");
    await panel.getByRole("textbox").press("Enter");
    const ask = panel.locator("article").first();
    await ask.getByRole("list", { name: "Pick one" }).getByRole("button", { name: "Least volatile" }).click();
    await expect(panel.locator("article").nth(1).locator("figure")).toContainText("Least volatile first");
    const options = ask.getByRole("list", { name: "Pick one" }).getByRole("button");
    await expect(options).toHaveCount(3);
    for (const b of await options.all()) await expect(b).toBeDisabled();
    await expect(ask.getByRole("button", { pressed: true })).toHaveText(/Least volatile/);
  });

  test("signed bars: negative on the left and positive on the right, in Arabic too", async ({ page }) => {
    const why = { status: "answer", language: "ar", intent: "why_rank", text: "سبب الترتيب.", understood: [], points: [], table: null, stories: [], notes: [], sources: [], buttons: [], mascot: "happy",
      visual: { kind: "why", ticker: "ABUK", name: null, rank: "8", total: "15", light: "yellow", group: "متوسط", from_average: "+1.0",
        bars: [{ label: "يرفع", display: "+2.0", value: 2 }, { label: "يخفض", display: "−1.0", value: -1 }] } };
    await page.route("**/api/dalil", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ answer: why, query: null }) }));
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await panel.getByRole("textbox").fill("ليه أبو قير في الترتيب ده؟");
    await panel.getByRole("textbox").press("Enter");
    const bars = panel.locator("figure .dalil-bar-grow");
    await expect(bars).toHaveCount(2);
    await page.waitForTimeout(800);   // bars finish growing
    const [up, down] = [await bars.nth(0).boundingBox(), await bars.nth(1).boundingBox()];
    expect(up!.x).toBeGreaterThan(down!.x + down!.width - 1);   // positive right of the zero line, negative left of it
  });

  test("at 1280 px the sidebar collapses first; a wide panel covers the page instead of squeezing it", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.goto(PAGE);
    const sidebar = page.locator("aside").filter({ has: page.getByRole("navigation") }).first();
    await expect(sidebar).toHaveCSS("width", "232px");
    await page.getByRole("button", { name: "Open Dalil" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-dalil-push", "");
    await expect(sidebar).toHaveCSS("width", "64px");
    await page.getByRole("button", { name: "Close Dalil" }).click();
    await expect(sidebar).toHaveCSS("width", "232px");
    await page.evaluate(() => localStorage.setItem("dalil:width", "600"));
    await page.reload();
    await page.getByRole("button", { name: "Open Dalil" }).click();
    await expect(page.getByRole("dialog", { name: /Dalil/ })).toBeVisible();
    await expect(page.locator("html")).not.toHaveAttribute("data-dalil-push", "");
    await expect(sidebar).toHaveCSS("width", "232px");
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

  test("a clear typed question is read on our server and answered with evidence", async ({ page }) => {
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await panel.getByLabel("Ask Dalil about the data in this app").fill("Why is ABUK ranked here?");
    await page.keyboard.press("Enter");
    const answer = panel.locator("article").first();
    await expect(answer).toContainText("This explains why the model gave this rank, not why the real stock moved.");
    await expect(answer.getByRole("link", { name: "Open why here in Explainability" })).toHaveAttribute("href", /model=analysis&date=2022-05-26&company=ABUK/);
    await expect(panel.getByLabel("Ask Dalil about the data in this app")).toHaveValue("");   // the box is cleared once sent
    const related = answer.getByRole("list", { name: "Related questions" });
    await expect(related).toContainText("Why did its rank change?");
    await expect(related).toContainText("News for ABUK");
  });

  test("real steps are shown while a question is read, then the answer", async ({ page }) => {
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    // Not clear enough for the local reader, so it goes to the language model (the fake one in tests, which waits).
    await panel.getByLabel("Ask Dalil about the data in this app").fill(`what can you do, run ${Date.now()}`);
    await page.keyboard.press("Enter");
    const steps = panel.locator("[data-dalil-steps]");
    await expect(steps).toContainText("Sending your question");
    await expect(steps).toContainText("Thinking");
    await expect(steps).not.toContainText("Gemini");
    await expect(panel.locator("article").first()).toContainText("I answer only from this app's data and results");
    await expect(steps).toHaveCount(0);
  });

  test("when the language model is unavailable, the fixed message offers questions that still work", async ({ page }) => {
    let first = true;
    await page.route("**/api/dalil", async (route) => {
      if (!first) return route.continue();
      first = false;
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ answer: { status: "unavailable", language: "en", intent: "none", text: "Dalil is unavailable right now. The rest of the dashboard still works.", understood: [], points: [], table: null, stories: [], notes: [], sources: [], buttons: [{ label: "Compare the models", action: { intent: "compare_models", language: "en" } }], mascot: "error" }, query: null }) });
    });
    await page.goto(PAGE);
    await page.getByRole("button", { name: "Open Dalil" }).click();
    const panel = page.getByRole("dialog", { name: /Dalil/ });
    await panel.getByLabel("Ask Dalil about the data in this app").fill("something unclear");
    await page.keyboard.press("Enter");
    await panel.locator("article").first().getByRole("button", { name: "Compare the models" }).click();
    await expect(panel.locator("article").nth(1)).toContainText("Top-3 score");
  });

  test("phones: the launcher is a compact button in the header and the first-visit note is in the page", async ({ browser }) => {
    const context = await browser.newContext({ storageState: "e2e/.auth/user.json", viewport: { width: 390, height: 844 } });
    await context.addInitScript(() => localStorage.removeItem("dalil:bubble-dismissed"));
    const page = await context.newPage();
    await page.goto(PAGE);
    const launcher = page.getByRole("button", { name: "Open Dalil" });
    await expect(launcher).toBeVisible();
    expect(await launcher.evaluate((el) => !!el.closest("[data-app-header]"))).toBe(true);
    const box = await launcher.boundingBox();
    expect(box && box.width >= 44 && box.height >= 44).toBe(true);
    const note = page.getByRole("note");
    await expect(note).toContainText("Hi, I’m Dalil. Ask me about the rankings.");
    expect(await note.evaluate((el) => !!el.closest("main"))).toBe(true);
    await note.getByRole("button", { name: "Ask Dalil" }).click();
    await expect(page.getByRole("dialog", { name: /Dalil/ })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(launcher).toBeFocused();
    await context.close();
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
