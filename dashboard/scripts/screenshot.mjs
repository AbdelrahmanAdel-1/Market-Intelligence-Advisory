// Usage: node shot.mjs <path> <outPrefix> [--full] [--palette]
// Captures 1280 + 820 (tablet), dark + light. Reports console errors.
import { createRequire } from "node:module";
const require = createRequire(process.cwd() + "/package.json");
const { chromium } = require("@playwright/test");

const [, , path = "/", prefix = "shot", ...flags] = process.argv;
const full = flags.includes("--full");
const palette = flags.includes("--palette");
const only = flags.find((f) => f.startsWith("--only="))?.slice(7);
const base = process.env.BASE ?? "http://localhost:3100";
const outDir = process.env.OUT;

const browser = await chromium.launch();
// Default sizes, or SIZES=1440x900,768x1024,390x844 for others.
const sizes = process.env.SIZES
  ? process.env.SIZES.split(",").map((s) => { const [width, height] = s.split("x").map(Number); return { name: String(width), width, height }; })
  : [
      { name: "1280", width: 1280, height: 860 },
      { name: "tablet", width: 820, height: 1180 },
    ];
for (const size of sizes) {
  for (const theme of ["dark", "light"]) {
    const tag = `${size.name}-${theme}`;
    if (only && !tag.includes(only)) continue;
    const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, colorScheme: theme, deviceScaleFactor: 1 });
    await ctx.addInitScript((t) => localStorage.setItem("theme", t), theme);
    // Dashboard pages need a real session: sign in (or create, the first time) a local screenshot account.
    if (!/^\/sign-(in|up)/.test(path)) {
      const account = { email: "screenshots@local.test", password: "screenshots-local-only", name: "Demo analyst" };
      const res = await ctx.request.post(`${base}/api/auth/sign-in/email`, { data: account, headers: { origin: base } });
      if (!res.ok()) await ctx.request.post(`${base}/api/auth/sign-up/email`, { data: account, headers: { origin: base } });
    }
    const page = await ctx.newPage();
    const errors = [];
    page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
    page.on("pageerror", (e) => errors.push(String(e)));
    await page.goto(base + path, { waitUntil: "networkidle" });
    await page.waitForTimeout(900);
    const file = `${outDir}/${prefix}-${tag}.png`;
    await page.screenshot({ path: file, fullPage: full });
    if (palette) {
      await page.keyboard.press("Control+k");
      await page.waitForTimeout(400);
      await page.keyboard.type("COMI");
      await page.waitForTimeout(300);
      await page.screenshot({ path: `${outDir}/${prefix}-${tag}-palette.png` });
    }
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    console.log(tag, file, "hOverflow:", overflow, errors.length ? "ERRORS: " + errors.join(" | ") : "");
    await ctx.close();
  }
}
await browser.close();
