import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

/**
 * English / العربية. The files must match key for key and variable for variable; the translated surfaces must show
 * no unexpected English in Arabic mode; numbers must be the same in both languages; switching keeps the page.
 */
const BASE = process.env.BASE_URL ?? "http://localhost:3100";
const root = path.join(__dirname, "..");
const read = (f: string) => readFileSync(path.join(root, f), "utf8");
const en = JSON.parse(read("messages/en.json"));
const ar = JSON.parse(read("messages/ar.json"));

function flat(o: Record<string, unknown>, prefix = ""): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(o)) {
    const key = prefix ? `${prefix}.${k}` : k;
    if (v && typeof v === "object") Object.assign(out, flat(v as Record<string, unknown>, key));
    else out[key] = String(v);
  }
  return out;
}
/** Top-level ICU arguments: {name}, {count, plural, …}, and rich-text tags <b>…</b>. */
function args(s: string): string[] {
  const names = new Set<string>();
  let depth = 0;
  for (let i = 0; i < s.length; i++) {
    if (s[i] === "{") {
      if (depth === 0) names.add(s.slice(i + 1).match(/^\s*(\w+)/)?.[1] ?? "?");
      depth++;
    } else if (s[i] === "}") depth--;
  }
  for (const m of s.matchAll(/<(\w+)>/g)) names.add(`<${m[1]}>`);
  return [...names].sort();
}

const EN = flat(en);
const AR = flat(ar);

test.describe("translation files", () => {
  test("every key exists in both languages, none empty", () => {
    expect(Object.keys(AR).sort()).toEqual(Object.keys(EN).sort());
    for (const [k, v] of Object.entries(AR)) expect(v.trim(), k).not.toBe("");
  });

  test("same variables in both languages", () => {
    for (const k of Object.keys(EN)) expect(args(AR[k] ?? ""), k).toEqual(args(EN[k]));
  });

  test("same numbers in both languages", () => {
    const nums = (s: string) => (s.replace(/\{[^{}]*\}/g, "").match(/\d+(?:\.\d+)?/g) ?? []).sort();
    for (const k of Object.keys(EN)) expect(nums(AR[k]), k).toEqual(nums(EN[k]));
  });

  test("Arabic uses 0-9 digits, never Arabic-Indic ones", () => {
    for (const [k, v] of Object.entries(AR)) expect(v, k).not.toMatch(/[٠-٩۰-۹]/);
  });

  test("one Arabic name per idea (docs/glossary.md)", () => {
    // The message files and every Arabic string written in the code (bi(), tables in i18n/data-ar.ts).
    const code = ["app", "components", "lib", "i18n"].flatMap((d) =>
      (readdirSync(path.join(root, d), { recursive: true }) as string[]).filter((f) => /\.tsx?$/.test(f)).map((f) => read(path.join(d, f))),
    );
    const all = [...Object.values(AR), ...code].join("\n");
    // Each pair: the glossary term, and a variant that must not appear.
    for (const [bad, good] of [["فحوص الجودة", "فحوصات الجودة"], ["المشاعر", "نبرة الأخبار"], ["التقلب", "التذبذب"]]) {
      expect(all.includes(bad), `use «${good}», not «${bad}»`).toBe(false);
    }
  });

  test("fully translated files have no hardcoded visible English", () => {
    const files = [
      "components/shell/sidebar.tsx", "components/shell/footer.tsx", "components/shell/top-bar-menus.tsx", "components/shell/command-palette.tsx",
      "components/shell/locale-switch.tsx", "components/auth/forms.tsx", "components/auth/parts.tsx", "components/auth/google-button.tsx",
      "components/workspace/settings-parts.tsx", "app/(app)/settings/page.tsx", "app/(auth)/layout.tsx", "app/not-found.tsx",
      "components/tour/guided-tour.tsx", "components/context/context-bar.tsx", "components/context/date-picker.tsx", "components/context/model-switch.tsx",
    ];
    for (const f of files) {
      const src = read(f).replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
      const text = [...src.matchAll(/>\s*([A-Za-z][^<>{}]*[A-Za-z])\s*</g)].map((m) => m[1]).filter((t) => !/^(Ctrl|Esc|Tab|K|Ctrl K|Google)$/.test(t));
      const attrs = [...src.matchAll(/\b(?:aria-label|title|placeholder|alt|label|pendingText)="([^"]*[A-Za-z]{3,}[^"]*)"/g)].map((m) => m[1]);
      const brand = /^(Finaira|NexaForge|Market Intelligence & Advisory|Dalil|blur|\S+@\S+)$/;
      expect([...text, ...attrs].filter((t) => !brand.test(t)), f).toEqual([]);
    }
  });
});

async function arabic(page: Page) {
  await page.context().addCookies([{ name: "locale", value: "ar", url: BASE }]);
}

/** Visible text of an element, outside parts that are never translated (tickers, brand, company and news text). */
async function englishWords(page: Page, selector: string) {
  return page.locator(selector).first().evaluate((el) => {
    const clone = el.cloneNode(true) as HTMLElement;
    clone.querySelectorAll("[lang=en], [data-technical], .num, kbd, svg, .sr-only[lang=en]").forEach((n) => n.remove());
    const words = (clone.textContent ?? "").match(/[A-Za-z]{3,}/g) ?? [];
    // "Tester": the test account's own name (E2E Tester), which is user data.
    const ok = /^(Tester|EGX\d*|EGXCO\w*|ISIN|Ctrl|Esc|Tab|Google|Market|Intelligence|Advisory|Finaira|NexaForge|Dalil|[A-Z]{3,5})$/;
    return words.filter((w) => !ok.test(w));
  });
}

test.describe("English / العربية in the app", () => {
  test("first visit: an Arabic browser gets Arabic, right to left", async ({ browser }) => {
    const ctx = await browser.newContext({ locale: "ar-EG", storageState: { cookies: [], origins: [] } });
    const page = await ctx.newPage();
    await page.goto("/sign-in");
    await expect(page.locator("html")).toHaveAttribute("lang", "ar");
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("تسجيل الدخول");
    await ctx.close();
  });

  test("first visit: an English browser gets English", async ({ browser }) => {
    const ctx = await browser.newContext({ locale: "en-GB", storageState: { cookies: [], origins: [] } });
    const page = await ctx.newPage();
    await page.goto("/sign-in");
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
    await ctx.close();
  });

  test("the top-bar switch keeps the address, model, date and company, and is remembered", async ({ page }) => {
    const url = "/explainability?model=analysis&date=2022-05-26&company=ABUK";
    await page.goto(url);
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    await page.locator("[data-locale-switch]").click();
    await expect(page.locator("html")).toHaveAttribute("lang", "ar");
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    expect(page.url()).toBe(new URL(url, BASE).toString());
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("التفسير");
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("lang", "ar");
    await page.locator("[data-locale-switch]").click();
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
  });

  test("switching keeps Dalil's conversation", async ({ page }) => {
    await page.goto("/?model=analysis&date=2022-05-26");
    await page.getByRole("button", { name: "Open Dalil" }).first().click();
    const panel = page.getByRole("dialog").first();
    await panel.getByRole("button", { name: "Which companies are expected to move most?" }).click();
    await expect(panel.locator("article").first()).toBeVisible();
    const before = await panel.locator("article").count();
    await page.locator("[data-locale-switch]").click();
    await expect(page.locator("html")).toHaveAttribute("lang", "ar");
    await expect(panel.locator("article")).toHaveCount(before);
    // The interface follows the app language; the answer keeps the language it was asked in.
    await expect(page.getByRole("button", { name: "أغلق دليل" })).toBeVisible();
    await expect(panel.locator("article").first()).toHaveAttribute("lang", "en");
  });

  test("Arabic app: Dalil's welcome, chips and suggestions are Arabic; an Arabic card gets an Arabic answer", async ({ page }) => {
    await arabic(page);
    await page.goto("/?model=analysis&date=2022-05-26");
    await page.getByRole("button", { name: "افتح دليل" }).first().click();
    const panel = page.getByRole("dialog").first();
    await expect(panel).toContainText("كل إجابة ومعها دليلها.");
    await expect(panel).not.toContainText("Every answer comes with its evidence.");
    await expect(panel.getByRole("group", { name: "موضوع السؤال التالي" })).toContainText("النموذج C");
    await panel.getByRole("button", { name: "أيّ الشركات يُتوقع أن تتحرك أكثر؟" }).click();
    await expect(panel.locator('article[lang="ar"]').first()).toBeVisible();
  });

  test("Settings and sign-in offer both languages", async ({ page }) => {
    await page.goto("/settings");
    const group = page.getByRole("radiogroup", { name: "Language" });
    await group.getByRole("radio", { name: "العربية" }).click();
    await expect(page.locator("html")).toHaveAttribute("lang", "ar");
    await expect(page.getByRole("radiogroup", { name: "اللغة" }).getByRole("radio", { name: "العربية" })).toHaveAttribute("aria-checked", "true");
    await page.getByRole("radiogroup", { name: "اللغة" }).getByRole("radio", { name: "English" }).click();
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
  });

  for (const p of ["/", "/risk-ranking", "/model-comparison", "/explainability", "/news-analysis", "/news", "/nlp-quality", "/companies", "/companies/compare", "/watchlists", "/alerts", "/data-universe", "/settings"]) {
    test(`Arabic mode: no unexpected English in the sidebar, top bar and header of ${p}`, async ({ page }) => {
      // The server and the browser must draw the same Arabic page (a label read before the language is set would not).
      const errors: string[] = [];
      page.on("pageerror", (e) => errors.push(e.message));
      page.on("console", (m) => { if (m.type() === "error" && /hydrat|#418|#423|#425/i.test(m.text())) errors.push(m.text()); });
      await arabic(page);
      await page.goto(p);
      await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
      await expect(page.locator("main h1").first()).toBeVisible();
      expect(await englishWords(page, "aside")).toEqual([]);
      expect(await englishWords(page, "body > div header, header")).toEqual([]);
      expect(await englishWords(page, "main h1")).toEqual([]);
      expect(await englishWords(page, "main h1 + p, main header p")).toEqual([]);
      await page.waitForLoadState("networkidle");
      expect(errors.filter((e) => /hydrat|#418|#423|#425/i.test(e))).toEqual([]);
    });
  }

  test("visitors in both languages at the same time each get their own language", async ({ page }) => {
    // Under load, a language kept in one shared variable once gave an Arabic visitor an English label (Part 5).
    const cookies = (await page.context().cookies()).map((c) => `${c.name}=${c.value}`).join("; ");
    const load = async (lang: "en" | "ar") => {
      const raw = await (await page.request.get(`${BASE}/model-comparison`, { headers: { cookie: `${cookies}; locale=${lang}` } })).text();
      const html = raw.replace(/<script[\s\S]*?<\/script>/g, ""); // the drawn page, not the data for the browser
      // The score chart (a client component) names the measure in its description.
      return { lang, en: html.includes("days won on Top-3 ranking score:"), ar: html.includes("فاز بها كل نموذج في دقة ترتيب أول 3:") };
    };
    const res = await Promise.all(Array.from({ length: 16 }, (_, i) => load(i % 2 ? "ar" : "en")));
    expect(res.filter((r) => (r.lang === "ar" ? r.en || !r.ar : r.ar || !r.en))).toEqual([]);
  });

  test("Arabic mode: Settings has no unexpected English", async ({ page }) => {
    await arabic(page);
    await page.goto("/settings");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("الإعدادات");
    // The user's own name, email and organisation are data, not interface text.
    const words = await page.locator("main").evaluate((el) => {
      const clone = el.cloneNode(true) as HTMLElement;
      clone.querySelectorAll("section[aria-label] .truncate, input, kbd, [lang=en]").forEach((n) => n.remove());
      return (clone.textContent ?? "").match(/[A-Za-z]{3,}/g) ?? [];
    });
    expect(words.filter((w) => !/^(Ctrl|Esc|Tab)$/.test(w))).toEqual([]);
  });

  test("the same numbers in both languages (Rankings)", async ({ page }) => {
    const url = "/risk-ranking?model=analysis&date=2022-05-26";
    const numbers = async () =>
      page.locator("#risk-day table").first().evaluate((el) => ((el as HTMLElement).innerText.match(/[−+-]?\d+(?:[.,]\d+)?%?/g) ?? []).sort());
    await page.goto(url);
    const inEnglish = await numbers();
    await arabic(page);
    await page.goto(url);
    await expect(page.locator("html")).toHaveAttribute("lang", "ar");
    const inArabic = await numbers();
    expect(inEnglish.length).toBeGreaterThan(15);
    expect(inArabic).toEqual(inEnglish);
  });

  test("English mode: Arabic headlines say they are in Arabic", async ({ page }) => {
    await page.goto("/news");
    await expect(page.locator("[data-arabic-source]").first()).toBeVisible();
    await arabic(page);
    await page.goto("/news");
    await expect(page.locator("[data-arabic-source]")).toHaveCount(0);
  });
});
