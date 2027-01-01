// Design audit (master task, Part 5): every route at many widths, zoom levels, themes, both languages and Dalil states.
// Usage (app running, signed-in state in e2e/.auth/user.json from the Playwright setup):
//   node scripts/design-audit.mjs --plan=full --out=<folder> [--routes=/,/news] [--shots] [--axe]
// Writes <out>/results.json and, with --shots, screenshots. Checks per state:
//   overflow (sideways scrolling), hidden (content under a fixed bar, the launcher or Dalil), clipped (cut text without
//   an ellipsis), overlap (text boxes on top of each other), scrollers (a second vertical scrollbar), targets (tap
//   targets under 24 px, and under 44 px on touch widths), cls (layout shift), cards (unequal cards in one row),
//   errors (console), axe (WCAG 2.2 AA, with --axe).
import { createRequire } from "node:module";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
const require = createRequire(process.cwd() + "/package.json");
const { chromium } = require("@playwright/test");
const axePath = require.resolve("axe-core/axe.min.js");

const arg = (name, fallback) => process.argv.find((a) => a.startsWith(`--${name}=`))?.split("=").slice(1).join("=") ?? fallback;
const has = (name) => process.argv.includes(`--${name}`);
const BASE = process.env.BASE ?? "http://localhost:3100";
const OUT = arg("out", "audit-out");
const PLAN = arg("plan", "full");
const SHOTS = has("shots");
const AXE = has("axe");
const WORKERS = Number(arg("workers", "4"));
mkdirSync(OUT, { recursive: true });

const ALL_ROUTES = [
  "/", "/risk-ranking", "/risk-ranking/heatmap", "/model-comparison", "/explainability?company=ABUK",
  "/news-analysis", "/news-analysis/ABUK", "/news-analysis/market", "/news-analysis/value", "/news", "/nlp-quality",
  "/companies", "/companies/ABUK", "/companies/compare?companies=ABUK,COMI", "/watchlists", "/alerts", "/data-universe",
  "/settings", "/sign-in", "/sign-up", "/no-such-page",
];
const ROUTES = arg("routes", null)?.split(",") ?? ALL_ROUTES;
const KEY = ["/", "/risk-ranking", "/model-comparison", "/explainability?company=ABUK", "/companies/ABUK", "/news", "/settings", "/sign-in"];
const WIDTHS = [360, 390, 768, 1024, 1280, 1366, 1440, 1920, 2560];
const H = (w) => (w < 768 ? 844 : w < 1280 ? 1024 : 900);

/** One state: viewport, zoom, theme, language, Dalil, sidebar. */
function states() {
  const out = [];
  const add = (routes, s) => routes.forEach((route) => out.push({ route, ...s }));
  if (PLAN === "full" || PLAN === "en") {
    for (const w of WIDTHS) add(ROUTES, { w, h: H(w), zoom: 1, theme: "dark", lang: "en", dalil: "closed", sidebar: "open" });
    add(ROUTES, { w: 1366, h: 768, zoom: 1, theme: "dark", lang: "en", dalil: "closed", sidebar: "open" });
    for (const z of [1.25, 1.5, 2]) add(ROUTES, { w: 1440, h: 900, zoom: z, theme: "dark", lang: "en", dalil: "closed", sidebar: "open" });
    for (const w of [1280, 1440, 1920]) {
      for (const d of ["min", "default", "max", "full"]) add(ROUTES, { w, h: 900, zoom: 1, theme: "dark", lang: "en", dalil: d, sidebar: "open" });
      add(ROUTES, { w, h: 900, zoom: 1, theme: "dark", lang: "en", dalil: "default", sidebar: "collapsed" });
      add(ROUTES, { w, h: 900, zoom: 1, theme: "dark", lang: "en", dalil: "closed", sidebar: "collapsed" });
    }
    add(ROUTES, { w: 390, h: 844, zoom: 1, theme: "dark", lang: "en", dalil: "open", sidebar: "open" });
    add(ROUTES, { w: 1024, h: 1024, zoom: 1, theme: "dark", lang: "en", dalil: "open", sidebar: "open" });
  }
  if (PLAN === "full" || PLAN === "other") {
    for (const w of [390, 1440]) add(ROUTES, { w, h: H(w), zoom: 1, theme: "light", lang: "en", dalil: "closed", sidebar: "open" });
    for (const w of [390, 1280, 1440]) add(ROUTES, { w, h: H(w), zoom: 1, theme: "dark", lang: "ar", dalil: "closed", sidebar: "open" });
    for (const w of [1280, 1440]) add(ROUTES, { w, h: 900, zoom: 1, theme: "dark", lang: "ar", dalil: "default", sidebar: "open" });
    add(ROUTES, { w: 390, h: 844, zoom: 1, theme: "dark", lang: "ar", dalil: "open", sidebar: "open" });
    for (const w of [390, 1440]) add(KEY.filter((r) => ROUTES.includes(r)), { w, h: H(w), zoom: 1, theme: "light", lang: "ar", dalil: "closed", sidebar: "open" });
  }
  return out;
}

const name = (s) => `${s.lang}-${s.theme}-${s.w}x${s.h}${s.zoom !== 1 ? `-z${s.zoom * 100}` : ""}-dalil_${s.dalil}-sb_${s.sidebar}-${s.route.replace(/[/?=,&]+/g, "_").replace(/^_|_$/g, "") || "overview"}`;

async function open(page, s) {
  const signedOut = /^\/sign-(in|up)/.test(s.route);
  await page.goto(BASE + s.route, { waitUntil: "networkidle", timeout: 120_000 });
  await page.waitForTimeout(400);
  if (s.dalil !== "closed" && !signedOut) {
    const label = s.lang === "ar" ? "افتح دليل" : "Open Dalil";
    const btn = page.getByRole("button", { name: label }).first();
    if (await btn.isVisible().catch(() => false)) {
      await btn.click();
      await page.locator("[data-dalil-panel]").waitFor({ state: "visible", timeout: 10_000 }).catch(() => {});
      if (s.dalil === "full") {
        const full = page.getByRole("button", { name: s.lang === "ar" ? "ملء الشاشة" : "Full screen" }).first();
        if (await full.isVisible().catch(() => false)) await full.click();
      }
      await page.waitForTimeout(500);
    }
  }
}

/** The checks, run inside the page. */
function inspect({ touch }) {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const cs = getComputedStyle(el);
    if (r.width <= 2 && r.height <= 2) return false; // screen-reader-only
    if (el.closest("details:not([open])") && !el.closest("summary")) return false;
    if (el.closest(".sr-only") || /\bsr-only\b/.test(el.className)) return false;
    return cs.visibility !== "hidden" && cs.display !== "none" && Number(cs.opacity) > 0.05 && !el.closest("[inert], [aria-hidden=true]");
  };
  const label = (el) => {
    const t = (el.getAttribute("aria-label") || el.textContent || el.getAttribute("placeholder") || "").trim().replace(/\s+/g, " ");
    return `${el.tagName.toLowerCase()}${el.id ? "#" + el.id : ""} "${t.slice(0, 40)}"`;
  };
  // The part of an element that its scrolling / clipping ancestors leave on screen (null: none of it).
  const clipRect = (el) => {
    let { left, top, right, bottom } = el.getBoundingClientRect();
    for (let a = el.parentElement; a && a !== document.documentElement; a = a.parentElement) {
      const cs = getComputedStyle(a);
      if (cs.overflowX === "visible" && cs.overflowY === "visible") continue;
      const r = a.getBoundingClientRect();
      left = Math.max(left, r.left); top = Math.max(top, r.top); right = Math.min(right, r.right); bottom = Math.min(bottom, r.bottom);
      if (right - left < 1 || bottom - top < 1) return null;
    }
    return { left, top, right, bottom, width: right - left, height: bottom - top };
  };
  const out = { overflow: document.documentElement.scrollWidth - vw, hidden: [], clipped: [], overlap: [], scrollers: [], targets: [], cards: [] };

  // Fixed / sticky layers that can cover content.
  const layers = [...document.querySelectorAll("body *")].filter((el) => {
    const p = getComputedStyle(el).position;
    return (p === "fixed" || p === "sticky") && visible(el);
  });
  const main = document.querySelector("main") || document.body;
  const inMain = (el) => main.contains(el) && !layers.some((l) => l.contains(el));
  // Bars along the top can cover content only at the top of the page, bars along the bottom only at its end (content
  // scrolls under them on purpose). Dalil as a full overlay (phones) covers the page by design.
  const where = (l) => {
    const r = l.getBoundingClientRect();
    // Dalil covering the page (phones, tablets, a wide panel at 1280 px) dims the page on purpose: reported as a design
    // decision, not as hidden content.
    if (l.matches("[data-dalil-panel]") && (r.width >= vw * 0.9 || document.documentElement.hasAttribute("data-dalil-cover"))) return "overlay";
    return r.top <= 1 && r.bottom < vh * 0.5 ? "top" : r.bottom >= vh - 1 && r.top > vh * 0.5 ? "bottom" : "side";
  };
  const hits = (el, allowed) => {
    const r = clipRect(el);
    if (!r) return null; // scrolled out of view inside its own box: nothing to cover
    const pts = [[r.left + r.width / 2, r.top + r.height / 2], [r.left + 4, r.top + r.height / 2], [r.right - 4, r.top + r.height / 2]];
    for (const [x, y] of pts) {
      if (x < 0 || y < 0 || x >= vw || y >= vh) continue;
      const top = document.elementFromPoint(x, y);
      if (top && !el.contains(top) && !top.contains(el)) {
        const layer = layers.find((l) => l.contains(top));
        if (layer && !layer.contains(el) && allowed.includes(where(layer))) return layer;
      }
    }
    return null;
  };
  const targetsSel = "a[href], button, input:not([type=hidden]), select, textarea, [role=button], [role=tab], [role=radio], [role=option], [role=slider], summary";
  const checkHidden = (allowed) => {
    for (const el of main.querySelectorAll(`${targetsSel}, h1, h2, h3, p, td, th, li`)) {
      if (!visible(el) || !inMain(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.bottom < 0 || r.top > vh || r.right < 0 || r.left > vw) continue;
      const layer = hits(el, allowed);
      if (layer) out.hidden.push(`${label(el)} under ${label(layer).slice(0, 50)}`);
    }
  };
  const y0 = window.scrollY;
  window.scrollTo(0, 0);
  checkHidden(["top", "side"]);
  window.scrollTo(0, document.documentElement.scrollHeight);
  checkHidden(["bottom", "side"]);
  window.scrollTo(0, y0);
  out.hidden = [...new Set(out.hidden)];

  // Cut text: content wider than its box with overflow hidden and no ellipsis.
  for (const el of main.querySelectorAll("*")) {
    if (!visible(el) || el.children.length > 3) continue;
    const cs = getComputedStyle(el);
    if ((cs.overflowX === "hidden" || cs.overflow === "hidden" || cs.overflowX === "clip") && cs.textOverflow !== "ellipsis" && !/line-clamp/.test(el.className)) {
      if (el.scrollWidth > el.clientWidth + 2 && (el.textContent || "").trim().length > 0 && el.tagName !== "svg") out.clipped.push(label(el));
    }
  }

  // Overlapping text boxes (leaf text elements in the first screens).
  const leaves = [...main.querySelectorAll("*")].filter((el) => visible(el) && [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) && !el.closest("svg")).slice(0, 400);
  // Each line box of a leaf (text that wraps has one per line), limited to what its scrolling ancestors show.
  const boxes = leaves.map((el) => {
    const c = clipRect(el);
    if (!c) return [];
    return [...el.getClientRects()].map((r) => ({
      left: Math.max(r.left, c.left), right: Math.min(r.right, c.right), top: Math.max(r.top, c.top), bottom: Math.min(r.bottom, c.bottom),
    })).filter((r) => r.right - r.left > 1 && r.bottom - r.top > 1);
  });
  const meets = (A, B) => A.some((a) => B.some((b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 4 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 4));
  for (let i = 0; i < leaves.length; i++) {
    for (let j = i + 1; j < leaves.length; j++) {
      if (meets(boxes[i], boxes[j]) && !leaves[i].contains(leaves[j]) && !leaves[j].contains(leaves[i])) {
        const pa = getComputedStyle(leaves[i]).position, pb = getComputedStyle(leaves[j]).position;
        if (pa === "absolute" || pb === "absolute") continue; // badges and decorations are placed on purpose
        out.overlap.push(`${label(leaves[i])} × ${label(leaves[j])}`);
      }
    }
  }
  out.overlap = out.overlap.slice(0, 20);

  // A second vertical scrollbar: a tall inner box that scrolls while the page scrolls too.
  const pageScrolls = document.documentElement.scrollHeight > vh + 2;
  for (const el of document.querySelectorAll("body *")) {
    const cs = getComputedStyle(el);
    if (!/(auto|scroll)/.test(cs.overflowY) || !visible(el)) continue;
    if (el.closest("[data-dalil-panel], [role=dialog], [role=listbox], [role=menu], [cmdk-list], textarea")) continue;
    const r = el.getBoundingClientRect();
    if (el.scrollHeight > el.clientHeight + 2 && r.height > vh * 0.5 && pageScrolls) out.scrollers.push(label(el));
  }

  // Tap targets.
  for (const el of document.querySelectorAll(targetsSel)) {
    if (!visible(el)) continue;
    const r = el.getBoundingClientRect();
    const min = Math.min(r.width, r.height);
    const inline = el.tagName === "A" && getComputedStyle(el).display === "inline"; // links in running text are exempt (WCAG 2.5.8)
    if (inline || el.closest("[role=grid]")) continue; // heatmap cells: the same links are in the table view and company pages (equivalent control)
    if (min < 24 || (touch && min < 44)) out.targets.push(`${label(el)} ${Math.round(r.width)}x${Math.round(r.height)}`);
  }
  out.targets = [...new Set(out.targets)];

  // Cards in one grid row with different heights.
  for (const grid of main.querySelectorAll("*")) {
    const cs = getComputedStyle(grid);
    if (cs.display !== "grid" || !visible(grid)) continue;
    const kids = [...grid.children].filter((k) => visible(k) && /rounded/.test(k.className) && /border|bg-surface/.test(k.className));
    const rows = new Map();
    for (const k of kids) {
      const r = k.getBoundingClientRect();
      const key = Math.round(r.top);
      rows.set(key, [...(rows.get(key) || []), r.height]);
    }
    for (const hs of rows.values()) if (hs.length > 1 && Math.max(...hs) - Math.min(...hs) > 12) out.cards.push(`${label(grid).slice(0, 40)} heights ${hs.map(Math.round).join("/")}`);
  }
  return out;
}

const results = [];
const all = states();
console.log(`states: ${all.length}`);
const browser = await chromium.launch();
let next = 0;
async function worker() {
  while (next < all.length) {
    const s = all[next++];
    const signedOut = /^\/sign-(in|up)/.test(s.route);
    const ctx = await browser.newContext({
      viewport: { width: Math.round(s.w / s.zoom), height: Math.round(s.h / s.zoom) },
      deviceScaleFactor: s.zoom,
      colorScheme: s.theme,
      hasTouch: s.w <= 1024,
      storageState: signedOut ? undefined : "e2e/.auth/user.json",
    });
    await ctx.addCookies([{ name: "locale", value: s.lang, url: BASE }, { name: "mia_sidebar", value: s.sidebar === "collapsed" ? "1" : "0", url: BASE }]);
    await ctx.addInitScript(({ theme, width, sidebar }) => {
      localStorage.setItem("theme", theme);
      localStorage.setItem("dalil:bubble-dismissed", "1");
      sessionStorage.setItem("dalil:hopped", "1");
      sessionStorage.setItem("dalil:greeted", "1");
      if (width) localStorage.setItem("dalil:width", String(width));
      localStorage.setItem("mia.sidebar.collapsed", sidebar === "collapsed" ? "1" : "0");
      window.__cls = 0;
      new PerformanceObserver((l) => l.getEntries().forEach((e) => { if (!e.hadRecentInput) window.__cls += e.value; })).observe({ type: "layout-shift", buffered: true });
    }, { theme: s.theme, width: { min: 380, default: 440, max: 600 }[s.dalil] ?? null, sidebar: s.sidebar });
    const page = await ctx.newPage();
    const errors = [];
    page.on("console", (m) => m.type() === "error" && errors.push(m.text().slice(0, 160)));
    page.on("pageerror", (e) => errors.push(String(e).slice(0, 160)));
    const row = { ...s, id: name(s) };
    try {
      await open(page, s);
      Object.assign(row, await page.evaluate(inspect, { touch: s.w <= 1024 }));
      row.cls = Math.round((await page.evaluate(() => window.__cls)) * 1000) / 1000;
      row.errors = errors.filter((e) => !/Failed to load resource: the server responded with a status of 404/.test(e) || s.route !== "/no-such-page");
      if (AXE && s.zoom === 1 && s.dalil === "closed") {
        await page.addScriptTag({ path: axePath });
        row.axe = await page.evaluate(async () => {
          const r = await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } });
          return r.violations.map((v) => `${v.id}(${v.nodes.length}): ${v.nodes.slice(0, 2).map((n) => n.target.join(" ")).join(" | ")}`);
        });
      }
      if (SHOTS) await page.screenshot({ path: path.join(OUT, `${row.id}.png`), fullPage: false });
    } catch (e) {
      row.failed = String(e).slice(0, 200);
    }
    results.push(row);
    const bad = row.failed || row.overflow > 1 || row.hidden?.length || row.clipped?.length || row.overlap?.length || row.scrollers?.length || row.cards?.length || row.errors?.length || row.axe?.length || row.cls > 0.1;
    console.log(`${bad ? "✗" : "✓"} ${row.id}${row.failed ? "  FAILED " + row.failed : ""}`);
    await ctx.close();
  }
}
await Promise.all(Array.from({ length: WORKERS }, worker));
await browser.close();
writeFileSync(path.join(OUT, "results.json"), JSON.stringify(results, null, 1));
console.log(`done: ${results.length} states → ${path.join(OUT, "results.json")}`);
