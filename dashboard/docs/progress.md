# Progress — Market Intelligence & Advisory

_Last updated: 29 Nov 2026. All phases (0–4) are complete and committed; the working tree is clean. **No server is running.**_

## 🔎 Status (read first when resuming)
- **The user has reviewed every page** (3.1–3.10) and requested no changes to them. They are preparing a meeting to present the app, using `README.md` (§3 walkthrough, §5 page guide).
- Post-review changes the user asked for: Phase 4, the README, a **sticky footer** (always visible at the bottom of the viewport; `components/shell/footer.tsx`, commit `78ff054`), the footer label changed from "Sponsored by" to "Co-supervised by" Finaira (`a58702f`), and NexaForge team credits (`6311593`): the footer project line ("a graduation project by the NexaForge team", shortened on phones), an "About this project" panel at the end of Methodology, `authors`/`creator` metadata, and the README closing line. README and CLAUDE.md now say "co-supervised by Finaira" too.
- Sign-in is a demo: any well-formed email and any non-empty password work (for example `analyst@demo.example` / `demo`), and "Continue with SSO" signs in with one click. Pages are not gated.
- To resume: `npm run build && npx next start -p 3100`, then http://localhost:3100. Run `npm run audit` against the running server after UI changes (expects all checks to pass).
- Likely next work: connecting the real data-layer exports (security master, prices, membership) or the FastAPI backend (`DATA_SOURCE=http`, README §7). Ask the user before starting.

## ⏸ Where I stopped (resume here)
- ✅ Phase 2 is verified. ✅ 3.1 Model comparison, 3.2 Explainability, 3.3 Overview, 3.4 Rankings, 3.5 Companies, 3.6 News.
- ✅ **3.8 Data & universe** (`components/data-universe/*`), checked at 1280px and 820px, dark and light: no console errors or overflow, lint/typecheck/build pass, toggles tested.
  - News corpus stats [R] and security-master stated figures (source cited in a footnote, no provenance tag).
  - Membership: index × review swimlane (members, ▲ joined / ▼ left, count in the real snapshot) + a security × review matrix (Changes only 57 / All 104). A dot marks real Al Mal snapshot membership; the rest is generated.
  - Articles per month by source [R] (Al Mal `--seq-5`, Amwal `--seq-3`).
  - Coverage heatmap [R]: 5 sequential bins (1, 2–3, 4–6, 7–11, 12+), zero = blank; All links / Al Mal tags / Alias-derived; top 25 or all.
  - Dedup funnel, match-level bars with Verified/Review/Unverified chips, Al Mal body status (base: 4,214 raw records) and quality flags (base: 2,334 unique articles), rules applied.
  - Point-in-time: reviews starting after the as-of date and months on/after the as-of month (the as-of month is partial) are greyed, not hidden — this is an audit page.
  - Gotcha: constants shared between server and client components must live in a non-`"use client"` module (`model.ts`), or the server gets a client reference instead of the value.
- ✅ **3.7 NLP quality** is built and checked at 1280px and 820px, dark and light: no console errors or overflow, and lint, typecheck and build pass. The τ slider (keyboard), chart click and reset are tested.
  - **Summary sentence:** "n of 6 pass conditions are met", with a status chip per condition.
  - **Gauge rows** (Laya F1, κ, severe flips, evidence; ECE; PASS precision): value, CI whisker, the dashed pass-condition marker with its label above, the pass side of the track tinted, and a status chip.
  - **Deviation from the spec:** a third status, **Borderline**, for when the 95% CI straddles the threshold. Meets and Below need the whole CI on one side.
  - **Qwen per-field table:** score with CI against human parity.
  - **Reliability diagram:** before and after calibration against the diagonal; empty bins are not plotted.
  - **Risk–coverage:** a τ range slider (the keyboard path for "draggable τ") plus click-to-select, with a live readout. It is labelled as the **G6 confidence gate only**, so its precision (0.787 at τ 0.6) doesn't look like it contradicts the full-PASS-route gauge (0.874).
  - **G1–G8 gate bars:** zero baseline, weakest gate in the warn colour.
  - **Routes:** a segmented 100% bar plus monthly stacked columns, with route icons in the legend.
- ✅ **3.9 Methodology** (`components/methodology/*`, static, no data calls), checked at 1280px and 820px, dark and light, no console errors.
  - Inline SVG architecture (amber price stream, indigo news stream, grey combined; dashed = designed, not yet run; REVIEW/REJECT branch shown as never feeding features). `min-w-[700px]` inside a scroll wrapper.
  - Three levels (each links to its page), the 8 rules (numbered, "Protects against …"), the Al-Ofoq stepper (Arabic reconstructed from the PDF's reversed text; panel tagged Illustrative as an invented example), "What counts as an answer", Key choices table.
  - Copy lives in `components/methodology/content.ts`, taken from the overview doc.
  - Gotcha: SVG collapses leading spaces; indent continuation lines by x offset.
- ✅ **3.10 Product shell**, checked at 1280px and 820px, dark and light (no overflow, no console errors); every flow tested with Playwright.
  - New data function `getWatchSummaries(asOf, model)` (schema, interface, mock, http `/v1/watch-summaries`, cached index fn): per company 60 closes up to as-of, Quant+NLP rank now and at the previous rebalance, sentiment shock (null = no PASS news), PASS records since the previous rebalance, last article session ≤ as-of (real). Same "≤ rebalance session" convention as the snapshot.
  - `lib/local-store.ts`: per-workspace localStorage (`mia.watchlists.<ws>`, `mia.alerts.<ws>`) via useSyncExternalStore, guarded reads/writes with an in-memory fallback, seeded defaults per demo workspace, `clearLocalData()`.
  - `/sign-in` (outside the shell, card on the glow): mock auth server actions (`app/sign-in/actions.ts`), Zod-validated, sets an httpOnly `mia_session` cookie, `?next=` limited to same-site paths. SSO button signs in as a demo user. Sign out in the user menu is a server action. **Routes are not gated**, so reviewers can open any page directly.
  - Watchlists: list tabs, create/rename/delete, add-company combobox, rows with price sparkline (amber), rank of N, change since the previous rebalance, PASS news, last article. Also: Ctrl K → type a ticker → "Add/Remove X to/from <list>", and a Watch ☆ dropdown in the company detail header.
  - Alerts: rank move / negative shock / new PASS rules, scope all or a watchlist, in-app/email checkboxes, on/paused switch, and an illustrative "would have fired for N companies" preview at the as-of rebalance. Default thresholds are 30 places and −0.8, because generated ranks are volatile (|Δrank| median 11, p90 39; shock p10 ≈ −0.8).
  - Settings: profile (demo), theme (Dark/Light/System), workspace, active data adapter (from `DATA_SOURCE`/`API_BASE_URL`), shortcuts, clear local data.
- ✅ **Phase 4** (29 Nov 2026):
  - `scripts/audit.mjs` (`npm run audit`): per route, horizontal overflow, console errors and axe-core WCAG 2.2 A/AA. **All 84 checks pass** (14 routes × 390/820/1280 × dark/light).
  - Contrast: light `--pos` #167A53, `--warn` #975F10, `--subtle` #6A6A7B; dark `--subtle` #8B8B9D; a new `--accent-ink` token for accent-as-text (the trend line keeps `--accent-light`). Primary buttons rest on `--primary-hover` #4652E0, and labels inside amber/teal fills use dark ink. This deviates slightly from the brand hex values, for AA compliance.
  - Names include the visible text (workspace, account, search, Watch); scroll regions are focusable named regions; role="img" added where aria-label sat on a div; the heatmap is role="group" (it contains links); the News company combobox is labelled.
  - States: `app/(app)/error.tsx` (Next 16 API: `error: unknown`, `retry()`; tested against an unreachable FastAPI), `app/not-found.tsx`, `app/global-error.tsx`.
  - Fixes: Watchlists phone overflow (grid-cols-1); PageHeader wraps the badge below the title on phones; ThemeProvider `enableSystem` (the Settings "System" option didn't follow the OS before).
  - Performance measured: LCP 100–300 ms (company detail ~660 ms), JS 225–455 KB gz. Company detail HTML is ~150 KB gz because Next embeds both the PPR shell payload and the resumed payload; left as is.
- ✅ **README.md**: setup, real vs illustrative, a 10-minute meeting walkthrough, a section-by-section guide to every page, architecture, the FastAPI switch with endpoints, data prep, quality results and limitations.
- ✅ **Sticky footer** (user request after Phase 4): `sticky bottom-0 z-20` with a translucent background, so it stays in view while content scrolls behind it; the project line is hidden below `sm`. Verified at 390px and 1280px on long and short pages; the audit still passes.
- ⏭ **Next:** whatever the user asks after the meeting (for example connecting real data-layer exports, or the FastAPI backend).
- Recharts 3 gotcha: on a numeric-x LineChart, `onClick`'s `activeLabel` / `activeTooltipIndex` didn't map reliably. Compute the value from the click position over the plot area instead (see `RiskCoverage`).
- New shared pieces:
  - `components/data/route-chip.tsx`
  - `components/data/segmented-links.tsx` (URL-param segmented control)
  - the `--on-series` token (label ink inside series fills)
  - `components/charts/bands.ts` (fold bands)
  - `components/overview/kpi.tsx` (`KpiTile`, `Sparkline`, `SparkColumns`, `MiniCI`, `Meter`)
  - `heatColor()` in `components/overview/heat-strip.tsx` (reuse for company sentiment)
  - `Panel` titles keep a min width, so long provenance tags wrap below instead of squeezing the title
- Shared chart primitives to reuse: `components/charts/` (`ChartPanel` with its table toggle, `Legend`/`LineKey`, `TooltipCard`, `SERIES` roles, `niceTicks`).
- Gotcha: inside a horizontal scroll wrapper, make the wrapper `relative`. Otherwise `sr-only` (absolute) header text escapes the clip and causes page overflow.
- Screenshots: `npm run build && npx next start -p 3100`, then `MSYS_NO_PATHCONV=1 OUT=<dir> node scripts/screenshot.mjs /explainability ex --full` (`--only=1280-dark` for one variant).
- Lint gotcha: the React-compiler rule forbids mutating a local during render (for example, a running total inside `.map`). Compute it in a pure helper instead.

## Status at a glance

| Phase | Status |
|---|---|
| 0 · Inspect data, CLAUDE.md, git | ✅ Done |
| 1 · Design spec (`docs/design-spec.md`) | ✅ Done and approved |
| 2 · Scaffold: tokens, shell, data prep, data layer | ✅ Done and screenshot-verified |
| 3 · Pages | ✅ 3.1–3.10 done (awaiting the user's review) |
| 4 · Polish + README | ✅ Done |

Defaults used for the open questions in design-spec §8, since none were answered at approval:
1. Prices, the EGX30 index, membership and sectors are **illustrative** (no data-layer exports in the repo yet).
2. Amwal Al Ghad articles are tagged with an alias dictionary built from Al Mal's real association queries, stored as `match: "alias"` and shown as unverified.
3. Sessions skip Fri/Sat only (no EGX holiday calendar).
4. Monthly rebalances: 36 in total, the first 12 for training and 24 test rebalances in 4 folds; default K = 20.

## What exists

### Data preparation (REAL data) — `scripts/prepare_data.py` (`npm run prepare-data`)
- 19,859 raw records → **17,926 unique articles**:
  - 2 dropped (no date)
  - 1,877 Al Mal re-scrapes merged by URL, with their tickers unioned
  - 54 exact duplicates removed by body hash
- Session mapping goes through `Africa/Cairo` with daylight saving (Egypt observed DST in 2023–24), cutoff 14:30, Sun–Thu sessions. Spot-checked by hand.
- Company links:
  - 3,136 articles have at least one company link.
  - 802 Amwal articles received 809 alias-derived links. The stoplist drops "فوري" and "شركة مدينة".
  - 104 companies in total.
- Outputs in `data/processed/`:
  - `articles-index.json` (4.66 MB) and `articles/YYYY-MM.json` (excerpts and URLs). Both contain article text, so they are **git-ignored**; regenerate them from the raw file.
  - `companies.json`, `index-reviews.json` (6 real index-review snapshots), `coverage-monthly.json` and `prep-report.json`. These are committed.

### Typed data layer — `lib/data/`
- `schemas.ts`: Zod contract for every response. Every response is wrapped as `{ data, provenance: real | illustrative | mixed }`.
- `source.ts`: the `DataSource` interface.
- `index.ts`: the only module pages import. Each function uses `"use cache"` + `cacheLife("hours")`, and `DATA_SOURCE=mock|http` selects the adapter.
- `adapters/http.ts`: FastAPI adapter. It proposes `/v1/...` endpoints and validates every response with Zod.
- `adapters/mock/`: news store, NLP record generator, simulated market, linear model (exact SHAP), backtest with paired block-bootstrap CIs, explainability and ablation, NLP-quality metrics.
- Smoke test: `npm run smoke` runs the whole layer in about 0.6 s. Current illustrative results:
  - LambdaMART test period: news edge **+8.5 pp/yr, 95% CI −5.4 to +18.3** (the CI crosses zero). Rank IC goes from 0.032 to 0.053.
  - ListNet: +1.6 pp.
  - PASS rate: 59%.
  - Typically about 25 of ~95 universe members have PASS news in a 20-session window.

### UI scaffold
- Next.js 16.4.6 (App Router, Cache Components and Partial Prefetching on), Tailwind v4, shadcn/ui (Radix), lucide v1, next-themes (dark by default).
- `app/globals.css`: Finaira tokens, chart roles validated with the dataviz palette checker, type scale, `.num`, `.ar`, `.brand-glow`, `.hatch`.
- Shell (`app/(app)/layout.tsx`, `components/shell/*`):
  - Grouped sidebar that collapses, and a mobile drawer.
  - Workspace switcher, Ctrl/⌘K command palette (companies and pages).
  - URL context controls (as-of date, period, model, K).
  - Theme toggle and user menu.
  - Footer with the Finaira logo, which switches with the theme (the only place it appears).
- Primitives (`components/data/*`): `PageHeader`, `Panel`, `ProvenanceTag`, `Delta` (sign plus arrow), `EmptyState`, `ErrorState`, skeletons.
- `lib/format.ts` (%, pp, bps, EGP, real minus sign, "—" for null) and `lib/context.ts` (URL context).
- Every route has a placeholder page. `/` returned 200 on the dev server (port 3100).

## Open notes
- npm printed an "install-scripts" warning during install. Check `npm install-scripts ls` if any native dependency misbehaves.

## Next steps
1. ~~Finish Phase 2 verification.~~ Done 29 Nov 2026.
2. **Phase 3: build pages in order.** For each page: build, screenshot, review against the spec and web-design-guidelines, fix, commit.
   1. Model comparison: verdict sentence and CI bar, equity and drawdown charts, metrics table with the Δ row and CIs, per-rebalance excess bars, rank movers table.
   2. Explainability.
   3. Overview.
   4. Rankings (TanStack Table **v9**, whose API changed; check the docs before use) and CSV export.
   5. Company detail (lightweight-charts v5).
   6. News (server-side filters through the URL, RTL).
   7. NLP quality.
   8. Data & universe.
   9. Methodology.
   10. Product shell: sign-in, watchlists, alerts, settings.
3. **Phase 4:** loading, empty and error states; responsiveness; accessibility; a performance pass; README (setup, `prepare-data`, and how to plug in FastAPI through `DATA_SOURCE=http` + `API_BASE_URL`).

## How to run
```bash
npm install
npm run prepare-data      # needs data/raw/EGX_News_100MB_Sample.json
npm run dev               # http://localhost:3000
npm run smoke             # data-layer sanity check
npm run typecheck
```
