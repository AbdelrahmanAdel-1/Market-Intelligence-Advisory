import { expect, test, type Page } from "@playwright/test";
import { open } from "./helpers";

/**
 * Plain language (docs/glossary.md): the technical names of the AI tools and research methods appear only inside
 * collapsed "Technical details" sections ([data-technical]) and on the Data page. Everywhere else a page says
 * "news tone", "news events", "AI", "quality checks" instead.
 */
const TERMS = /\b(Laya|JAIS|LLM)\b/;

const PAGES = [
  "/",
  "/risk-ranking",
  "/risk-ranking/heatmap",
  "/model-comparison",
  "/explainability",
  "/news-analysis",
  "/news-analysis?view=events",
  "/news-analysis/market",
  "/news-analysis/value",
  "/news-analysis/ABUK",
  "/news",
  "/nlp-quality",
  "/companies",
  "/companies/ABUK",
  "/companies/compare?companies=ABUK,COMI",
  "/watchlists",
  "/alerts",
  "/settings",
];

/** Visible text outside technical sections, one entry per text node that names a technical term. */
async function offenders(page: Page) {
  return page.evaluate((source) => {
    const re = new RegExp(source);
    const found: string[] = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      if (n.nodeType === Node.ELEMENT_NODE) {
        const el = n as Element;
        // aria-label, title and alt text reach screen readers and tooltips, so they follow the same rule.
        for (const attr of ["aria-label", "title", "alt", "placeholder"]) {
          const v = el.getAttribute(attr);
          if (v && re.test(v) && !el.closest("[data-technical]")) found.push(`${attr}: ${v}`);
        }
        continue;
      }
      const text = n.textContent ?? "";
      if (!re.test(text)) continue;
      const parent = n.parentElement;
      if (!parent || parent.closest("[data-technical], script, style, noscript, template")) continue;
      if (!parent.checkVisibility({ contentVisibilityAuto: true })) continue;
      found.push(text.trim().slice(0, 160));
    }
    return found;
  }, TERMS.source);
}

for (const path of PAGES) {
  test(`plain language on ${path}`, async ({ page }) => {
    for (const model of ["a", "c", "d"]) {
      const sep = path.includes("?") ? "&" : "?";
      await open(page, `${path}${sep}model=${model}&date=2022-05-26`);
      expect(await offenders(page), `technical names on ${path} (model ${model})`).toEqual([]);
    }
  });
}

test("the Data page may name the tools", async ({ page }) => {
  await open(page, "/data-universe");
  await expect(page.locator("main")).toBeVisible();
});
