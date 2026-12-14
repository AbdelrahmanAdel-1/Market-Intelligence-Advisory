// Usage: node scripts/audit.mjs [--sizes=phone,1280] [--themes=dark,light] [--routes=/,/news] [--verbose]
// Phase-4 audit against a running server (BASE, default http://localhost:3100):
// horizontal overflow, console errors and axe-core WCAG 2.2 A/AA violations per route.
import { createRequire } from "node:module";
const require = createRequire(process.cwd() + "/package.json");
const { chromium } = require("@playwright/test");
const axePath = require.resolve("axe-core/axe.min.js");

const arg = (name, fallback) => process.argv.find((a) => a.startsWith(`--${name}=`))?.split("=")[1]?.split(",") ?? fallback;
const verbose = process.argv.includes("--verbose");
const base = process.env.BASE ?? "http://localhost:3100";
const ROUTES = arg("routes", [
  "/",
  "/model-comparison",
  "/explainability",
  "/rankings",
  "/ranking-results",
  "/companies",
  "/companies/COMI",
  "/news",
  "/nlp-quality",
  "/data-universe",
  "/methodology",
  "/watchlists",
  "/alerts",
  "/settings",
  "/sign-in",
]);
const SIZES = { phone: { width: 390, height: 844 }, tablet: { width: 820, height: 1180 }, 1280: { width: 1280, height: 860 } };
const sizes = arg("sizes", ["phone", "1280"]);
const themes = arg("themes", ["dark", "light"]);

const browser = await chromium.launch();
let problems = 0;
for (const size of sizes) {
  for (const theme of themes) {
    const ctx = await browser.newContext({ viewport: SIZES[size], colorScheme: theme });
    await ctx.addInitScript((t) => localStorage.setItem("theme", t), theme);
    for (const route of ROUTES) {
      const page = await ctx.newPage();
      const errors = [];
      page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
      page.on("pageerror", (e) => errors.push(String(e)));
      await page.goto(base + route, { waitUntil: "networkidle" });
      await page.waitForTimeout(500);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      await page.addScriptTag({ path: axePath });
      const violations = await page.evaluate(async () => {
        const r = await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } });
        return r.violations.map((v) => ({ id: v.id, impact: v.impact, n: v.nodes.length, targets: v.nodes.slice(0, 3).map((n) => n.target.join(" ")), summary: v.nodes[0]?.failureSummary?.split("\n")[1]?.trim() }));
      });
      const bad = overflow > 0 || errors.length > 0 || violations.length > 0;
      if (bad) problems++;
      console.log(
        `${bad ? "✗" : "✓"} ${size}-${theme} ${route}  overflow ${overflow}  errors ${errors.length}  axe ${violations.map((v) => `${v.id}(${v.n})`).join(", ") || "0"}`,
      );
      if (verbose && bad) {
        errors.forEach((e) => console.log("    error:", e.slice(0, 200)));
        violations.forEach((v) => console.log(`    ${v.id} [${v.impact}] ${v.targets.join(" | ")}  ${v.summary ?? ""}`));
      }
      await page.close();
    }
    await ctx.close();
  }
}
await browser.close();
console.log(problems ? `\n${problems} page checks need attention.` : "\nAll page checks passed.");
