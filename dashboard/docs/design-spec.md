# Design spec — Market Intelligence & Advisory

Status: **draft for approval** (Phase 1). Nothing is built until this is signed off.
Skills used: `frontend-design` (visual direction, layouts), `dataviz` (chart forms, palette validation — every categorical/diverging palette below was run through its validator in light and dark).

---

## 0. Design direction

**Subject.** A research terminal for buy-side and sell-side desks covering the Egyptian Exchange. Its main job is to answer one question honestly: *does Arabic news improve stock selection beyond prices?* The audience is quant/research analysts, PMs and a graduation jury. They read numbers closely and distrust anything that looks too clean.

**The one bold idea: color encodes provenance of signal.** Across the whole app:
- **Indigo/violet = news.** Quant+NLP series, news features, article markers and sentiment-driven rank moves all use the brand indigo.
- **Amber = price.** Quant-only series and price features.
- **Neutral grey, dashed = market.** EGX30 benchmark.

After one page, the viewer reads every chart in the same way: *indigo is what news added*. This is what makes the app recognisably about this research question, not a generic dashboard. Everything else stays quiet: no gradient washes, and no decoration on cards.

**Second signature: the verdict.** The Model Comparison page opens with a sentence and an interval, not a KPI grid: *"Across 24 unseen rebalances, adding news changed annualised return by +2.1 pp (95% CI −0.4 to +4.6)."* It sits next to a single horizontal CI bar crossing a zero line. The research question gets a visible answer, and "no" is a legitimate state (the CI crosses zero, and the copy says so plainly).

**Brand glow** (`#B07CFF → #5E6BFF`, blurred 120px, ~18% opacity) is used in exactly three places: behind the verdict hero, behind the sign-in card, and behind empty-state illustrations.

**Avoided on purpose** (generic tells): all-caps tracked eyebrows, monospace data labels, `→` on links, identical rounded cards with the same shadow everywhere, single-word accent colors in headings, and `A · B · C` meta strings. Hierarchy comes from type weight and size, surface steps and spacing instead.

### Review of the plan against the brief (what I changed)
- *First instinct:* a KPI row of four big-number cards at the top of every page. *Revised:* only Overview gets a KPI row. Model Comparison gets the verdict sentence and CI, because a KPI grid would hide the "with confidence intervals" requirement that is the heart of the defense.
- *First instinct:* red/green diverging scale for sentiment heat. *Revised:* the validator failed red↔green for deuteranopia (ΔE 4.7 light / 3.4 dark). Sentiment heat uses **teal ↔ coral** (passes, ΔE 12.0 / 12.7). Brand green/red stay for signed deltas, and always come with a +/− sign and an arrow icon.
- *First instinct:* EGX30 as a third categorical hue. *Revised:* the benchmark is a reference, not a competitor. It is a neutral dashed line, which also leaves the categorical palette at 2 hues that pass every check by a wide margin.

---

## 1. Information architecture

### Proposed structure (improvements over the brief)
1. **Grouped navigation**, so the sidebar tells the story of the research:
   - **Research:** Overview, Model comparison ★, Explainability ★, Rankings
   - **Signals:** News, Companies (list → detail)
   - **Trust:** NLP quality, Data & universe, Methodology
   - Workspace (bottom): Watchlists, Alerts, Settings
2. **A global point-in-time context bar.** A persistent "As of" rebalance selector and an evaluation-period selector live in the top bar and are stored in the URL (`?asof=2023-06-04&period=test`). Every page reads the same context, so a jury member can freeze a date and walk through pages without look-ahead. Charts draw a vertical "as of" rule, and data after that date is greyed or hidden.
3. **A Companies list page** (`/companies`) as the entry point to company detail. It is sortable by coverage, rank delta and sentiment, and it is the natural target of global search.
4. **Provenance tags on every panel**, not just one badge per screen. Mixed pages (Company, News) contain real articles next to illustrative sentiment, so the tag belongs to the panel. The page header also carries the badge when any panel on the page is illustrative.
5. **Command palette (Ctrl/⌘K):** jump to a company by ticker, Arabic or English name, or to a page.

### Routes
```
/sign-in                         mock auth
/                                Overview (market pulse)
/model-comparison                ★ core
/explainability                  ★ core   (?ticker= opens the waterfall)
/rankings                        (?asof=)
/companies                       list
/companies/[ticker]              detail
/news                            real feed (?q=&source=&company=&from=&to=&route=…)
/nlp-quality
/data-universe
/methodology
/watchlists   /alerts   /settings
```

### Rebalance and evaluation calendar (illustrative generator)
- News spans Aug 2021 – Jul 2024 (real). Rebalances are monthly, on the **first EGX session of each month** (36 dates).
- Walk-forward split: the first 12 rebalances are **training**, then **24 out-of-sample test rebalances** in 4 folds of 6. "Unseen periods" always means test folds. The split is drawn as a band on every time chart.
- Index reviews are semi-annual (Feb/Aug) and match the real `snapshot_label` values in the Al Mal data (Pre_Feb_2022 … Post_Feb_2024). Universe membership changes only at review dates.

---

## 2. App shell

```
┌──────────────┬──────────────────────────────────────────────────────────────────────┐
│ ◧ MIA mark   │ [Org ▾ Acme Capital]  [⌘K Search companies, pages…]   As of [Jun 2023 ▾] │
│              │                                        Period [Test ▾]  ◐  (AA ▾)        │
│ Research     ├──────────────────────────────────────────────────────────────────────┤
│  Overview    │  Page title                                   [Illustrative — pending   │
│  Model comp ★│  One-line plain description                    backtest]  [Export ▾]   │
│  Explain.  ★ │ ─────────────────────────────────────────────────────────────────────  │
│  Rankings    │                                                                        │
│ Signals      │                        page content (12-col grid, 24px gutter)          │
│  News        │                                                                        │
│  Companies   │                                                                        │
│ Trust        │                                                                        │
│  NLP quality │                                                                        │
│  Data & univ.│                                                                        │
│  Methodology │ ─────────────────────────────────────────────────────────────────────  │
│ ─────────    │  © 2026 Market Intelligence & Advisory    Methodology  Data notes      │
│ Watchlists   │                                       Co-supervised by [finaira logo]  │
│ Alerts       │                                                                        │
│ « collapse   │                                                                        │
└──────────────┴──────────────────────────────────────────────────────────────────────┘
```
- Sidebar is 232px and collapses to a 64px icon rail (remembered per viewer). Below 1024px it becomes an off-canvas drawer.
- Top bar is 52px and sticky. "As of" stays inline from 768px; period, model and K are inline from 1440px and otherwise fold into a single "Context" popover (as of joins them below 768px).
- Footer is a slim 48px row. The sponsor logo sits **only** here: `<picture>` switches `finaira-logo-white.png` (dark) / `finaira-logo.png` (light) with the theme, 18px tall, `opacity: .7`, with alt text "Finaira".
- Page header: title (24/32, weight 600), a one-sentence description in muted text, and provenance plus actions right-aligned.

### Wordmark and icon
- **Icon:** three ascending horizontal bars (a ranked list). The top bar is shifted right by one step and filled indigo→violet. It reads as "the ranking, nudged by news". It is a 24px grid SVG that works at 16px and has a mono version for the collapsed rail.
- **Wordmark:** "Market Intelligence" in DM Sans 600, with "& Advisory" in DM Sans 400 muted on the same baseline. The short form is the "MIA" monogram, used only in the collapsed rail.

---

## 3. Pages (wireframes)

Provenance legend used below: **[R]** real data, **[I]** illustrative (badge shown).

### 3.1 Model comparison ★ (built first)
Its job is to show, on the same unseen periods, whether Quant+NLP beats Quant-only, and by how much, with uncertainty.
```
Header: Model comparison   "Same universe, same rebalance dates; the only difference is the news features."  [I]
┌───────────────── Verdict (glow) ───────────────────────────┬── Selector ──────────────┐
│ "Across 24 unseen rebalances, adding news changed           │ Period: [Fold 1][2][3][4]│
│  annualised return by +2.1 pp (95% CI −0.4 to +4.6)."       │         [All test] [Train]│
│  ──────────────[====●=====]──────── CI bar, zero rule       │ Top-K: [10][20][30]      │
│  Sharpe +0.18 (CI…)   Rank IC +0.021 (CI…)   NDCG@30 +0.03  │ Model: LambdaMART|ListNet │
└─────────────────────────────────────────────────────────────┴──────────────────────────┘
┌──────────── Cumulative return (8 cols) ────────────┬──── Metrics table (4 cols) ──────┐
│ lines: EGX30 (grey dashed), Quant-only (amber),    │          EGX30  Quant  Q+NLP  Δ   │
│ Quant+NLP (indigo); fold bands shaded;             │ Ann. ret  …      …      …    +…  │
│ crosshair tooltip with all 3 + Δ                   │ Sharpe    …      …      …    +…  │
├──────────── Drawdown (8 cols, linked x) ───────────┤ Max DD    …      …      …    …   │
│ area below zero, same three series                 │ Rank IC   n/a    …      …    +…  │
└────────────────────────────────────────────────────┤ NDCG@30   n/a    …      …    +…  │
┌──────── Per-rebalance excess: Q+NLP − Quant ───────┤ Turnover  —      …      …    …   │
│ diverging bars per rebalance, + above / − below,   │ News contribution row: Δ with    │
│ ▲/▼ icons in tooltip; win rate "14 of 24 (58%)"    │ 95% CI, bold; bootstrap note     │
│ click a bar → sets the rebalance for movers table  └──────────────────────────────────┘
└─────────────────────────────────────────────────────────────────────────────────────┘
┌──────── Rank movers at 2023-06-04 (full width, TanStack) ───────────────────────────────┐
│ Ticker  Company  Rank quant  Rank +news  Δ rank (▲12)  News features (avg/trend/shock)  │
│ Top driver article (Arabic title, RTL, source, session) ▸ expand: up to 3 PASS articles │
└────────────────────────────────────────────────────────────────────────────────────────┘
```
- The CIs come from a block bootstrap over rebalances (generator-produced; the method note says so).
- The Δ column always uses a sign and an icon: `▲ +2.1 pp` / `▼ −0.8 pp`.
- Rank movers link to Company detail and to the Explainability waterfall for that stock and date.
- Movers' driver articles are **real** article titles from that company's news before the rebalance date (point-in-time). Their sentiment is [I].

### 3.2 Explainability ★
Its job is to show which features drive the ranking, how much of that is news, and why a given stock is #N.
```
Header + [I]          Model [LambdaMART ▾]  Measure [SHAP | Gain]   As of (global)
┌──── Global importance (6) ─────────────┬──── Price vs News share (6) ───────────────┐
│ horizontal bars, sorted, grouped by     │ 100% stacked bar per fold: price (amber)  │
│ Price / News subheads, bar color =      │ vs news (indigo), labelled %              │
│ group; value labels on top 5            │                                           │
├──── Importance over time (12) ──────────┴───────────────────────────────────────────┤
│ small multiples: one sparkline-sized line per top-8 feature, shared x (rebalances), │
│ shared y; train/test band                                                           │
├──── Ablation (6) ───────────────────────┬──── Why is ORWE ranked #7? (6) ────────────┤
│ dot-and-interval chart: Δ NDCG@30 and   │ SHAP waterfall: base score → feature       │
│ Δ Sharpe when dropping each group       │ contributions (indigo news / amber price)  │
│ (all news, sentiment only, events only, │ → final score; [Ticker picker]             │
│ momentum, volatility, liquidity); CI    │ "Based on 4 PASS articles": linked list    │
│ whiskers, zero rule                     │ (real titles, RTL), REVIEW/REJECT counted  │
│                                         │ but shown as excluded                      │
└─────────────────────────────────────────┴────────────────────────────────────────────┘
```
- Feature set (illustrative): price features are `mom_1m`, `mom_3m`, `mom_12_1`, `vol_20d`, `beta_60d`, `turnover_20d`, `size_log`, `value_pb`, `reversal_5d`. News features are `sent_avg_20s`, `sent_trend`, `sent_shock`, `news_count_20s`, `event_earnings`, `event_financing`, `event_transaction`, `event_regulatory`.
- A stock with no PASS news shows news features as "—" in the waterfall. Those rows get the label "no news (not neutral)" and add nothing to the bar.

### 3.3 Overview / Market pulse
```
Header [I on KPIs]
┌ Portfolio vs EGX30 ┬ News-model edge ┬ PASS rate ┬ Articles this period [R] ┐  KPI row
│ +18.4% vs +9.1%    │ +2.1 pp (CI)    │ 71%       │ 512  (▲ 8% vs prior)     │  each with
│ sparkline          │ mini CI bar     │ mini bar  │ sparkline 12 m           │  a sparkline
└────────────────────┴─────────────────┴───────────┴──────────────────────────┘
┌── Equity curves (8): EGX30 / Quant / Q+NLP ─────────┬── Latest high-impact signals (4)┐
│                                                     │ list: ticker, event, direction ▲│
│                                                     │ Arabic headline RTL, session    │
└─────────────────────────────────────────────────────┴─────────────────────────────────┘
┌── Sentiment heat strip by sector (12) ────────────────────────────────────────────────┐
│ rows = sectors, cols = last 26 weeks; teal↔coral diverging; empty cells = hatched "—"  │
└───────────────────────────────────────────────────────────────────────────────────────┘
```
- "Articles this period" and the heat strip's *article counts* are [R]. The sentiment values are [I].
- Sectors are assigned per ticker in the generator config and labelled illustrative until the security master is wired.

### 3.4 Rankings
- Toolbar: rebalance date picker (only valid rebalance dates), Top-K, search, columns, **Export CSV**. The CSV includes a provenance header row.
- TanStack grid, all members of the EGX100 as of that date (the count shown, e.g. "98 members"). Columns: Rank (+news), Ticker, Company, Sector, Score without news, Score with news, Δ score, Rank without news, Δ rank, News count (PASS, 20 sessions), Sentiment avg ("—" if none), In portfolio.
- Top-K rows get a 3px indigo left rule and a "Portfolio" chip. A divider row reads "Portfolio cut-off (K = 20)".
- Sticky header and first two columns, plus a virtualised body.

### 3.5 Companies list and Company detail
List: ticker, names (EN and AR), sector, articles (real, all time), last article date, current rank and Δ, sentiment avg. Default sort is coverage.

Detail:
```
Header: ORWE  Oriental Weavers Carpet  النساجون الشرقيون   [Watch ☆]  [In EGX100 since Feb 2022]
┌── Price + news markers (8) lightweight-charts [I price] ──┬── Snapshot (4) ───────────┐
│ candles/line; markers on the session each article affects │ Rank now/Δ, news count,   │
│ (indigo dot; size = articles that session); hover → title │ sentiment avg/trend/shock │
├── Sentiment dynamics (8) [I] ──────────────────────────────┤ coverage by month [R]     │
│ avg (line), trend (line), shock (bars); gaps = no news     │ sparkline                 │
├── Event timeline (8) [I] ──────────────────────────────────┼── Rank history (4) [I] ──┤
│ lanes by event type; glyph ▲/▼ direction; length=horizon   │ step line, inverted y    │
└────────────────────────────────────────────────────────────┴──────────────────────────┘
┌── Articles (12) [R titles/dates/links] [I route + sentiment] ─────────────────────────┐
│ date, session, source, Arabic title (RTL), match level, route chip PASS/REVIEW/REJECT │
└───────────────────────────────────────────────────────────────────────────────────────┘
```
- Gaps in sentiment lines are real gaps (`connectNulls=false`). The tooltip says "No PASS news this session".

### 3.6 News intelligence [R feed, I NLP chips]
- Left filter rail (or a top filter row below 1280px): search (Arabic and English, normalises alef/ya/ta-marbuta and diacritics), source, date range, company (combobox), sentiment, event, route. Filters are stored in the URL.
- Feed rows: Arabic title (RTL, IBM Plex Sans Arabic 16/28), 2-line excerpt, source and published time (Cairo), the **session it affects**, company chips (ticker plus a per-company sentiment chip such as `COMI ▲ +0.42`, or `COMI —` when the record is not PASS), route chip, and an "Open source" external link.
- Untagged articles (most of Amwal Al Ghad, see open question Q2) show "No company tag", never an empty chip.
- The server filters and paginates (50 per page). The client never receives the full index.

### 3.7 NLP quality and certification [I, against pass conditions]
Each metric is a "gauge row": value, CI whisker, a **pass-condition marker** taken from the overview (κ ≥ inter-annotator κ, flips ≤ 3%, evidence ≥ 98% verbatim, ECE ≤ 0.10, PASS precision ≥ 0.90), and a status chip (Meets / Below, with icon).
- Laya macro-F1 and κ with severe-flip rate; Qwen per-field F1/κ table (event, scope, direction, horizon, evidence grounding).
- Reliability diagram (calibration curve) with ECE and Brier, before and after calibration.
- Risk–coverage curve with a draggable τ marker: shows coverage and precision at τ.
- G1–G8 pass rates as a horizontal bar per gate, with the gate name in plain words (G1 Schema, G2 Target, G3 Evidence, G4 Model conflict, G5 Financial logic, G6 Confidence, G7 Timing, G8 Duplicates).
- PASS/REVIEW/REJECT distribution: one 100% bar overall plus a monthly stacked bar.

### 3.8 Data & universe
- **Membership timeline [I until security master]:** a swimlane per index (EGX30, EGX100), columns per review, entries and exits drawn as ▲/▼ glyphs.
- **Security master stats** (from the overview: 155 securities, 128,097 price rows, 1,289 EGX30 days), shown as stated figures with the source cited.
- **News coverage heatmap [R]:** companies × 36 months, sequential single-hue indigo, zero months are **blank**, not the lightest color. Sort by total coverage; hover shows the count.
- **Data-quality flags [R]:** the actual prep report: duplicates removed, empty bodies, missing dates, Al Mal body_status and extraction flags, association match-level mix.

### 3.9 Methodology
A visual version of the architecture (an SVG diagram: data layer and NLP layer meeting at the company × session key → features → LTR → backtest). Next to it, the 8 build rules as a 2×4 grid. These **are** numbered, because the source numbers them, and each card has "Protects against …". A worked example follows the invented Al-Ofoq article through the stages as a vertical stepper, also numbered because it is a sequence. Finally there is a "What counts as an answer" panel covering both outcomes.

### 3.10 Product shell (lightweight)
- **Sign-in:** a centred card on the glow, with email and password plus "Continue with SSO". It is a mock, accepts anything, and sets a cookie.
- **Workspace switcher:** 2–3 demo orgs ("Nile Asset Management", "Delta Brokerage Research"). Switching changes the watchlists only.
- **Watchlists:** named lists of tickers with sparkline, rank Δ and last article. Add or remove through the command palette.
- **Alerts:** rules such as "rank moves ≥ N", "negative shock below X" and "new PASS article", with channel toggles (in-app/email). They are stored per viewer in localStorage and say so.
- **User menu:** profile, theme, keyboard shortcuts, sign out.

---

## 4. Component inventory

**Shell:** `AppSidebar`, `TopBar`, `WorkspaceSwitcher`, `ContextBar` (AsOf, Period), `CommandPalette`, `ThemeToggle`, `UserMenu`, `Footer` (`SponsorLogo`), `PageHeader`.
**Provenance:** `IllustrativeBadge`, `RealDataTag` (source + count), `ProvenanceNote` (panel footnote).
**Data display:** `Panel` (title, description, actions, provenance; two densities), `KpiTile` (value, delta, sparkline), `Delta` (sign + arrow + color, in pp/%/bps), `Num` (tabular formatting), `NoNews` ("—" with tooltip "No PASS news in window"), `RouteChip` (PASS/REVIEW/REJECT, each with an icon), `SentimentChip`, `TickerChip`, `ArabicText` (`dir="rtl" lang="ar"`, font swap), `CIBar`, `GaugeRow`, `EmptyState` (glow), `ErrorState`, `Skeleton` variants per chart type.
**Tables:** `DataGrid` (TanStack: sorting, column visibility, sticky columns, virtualisation, CSV export), `MetricsTable`.
**Charts** (all client, sharing `ChartFrame` for title, legend, table-view toggle and tooltip styling): `EquityCurveChart`, `DrawdownChart`, `ExcessBarChart`, `ImportanceBarChart`, `ShareStackChart`, `ImportanceSmallMultiples`, `AblationDotChart`, `ShapWaterfall`, `HeatStrip`, `CoverageHeatmap`, `ReliabilityChart`, `RiskCoverageChart`, `GatePassChart`, `RouteDistributionChart`, `RankHistoryChart`, `EventTimeline`, `SentimentDynamicsChart`, `PriceNewsChart` (lightweight-charts), `MembershipTimeline`, `ArchitectureDiagram` (SVG).
**Controls:** `RebalancePicker`, `PeriodTabs`, `SegmentedControl`, `FilterRail`, `CompanyCombobox`, `DateRangePicker`, `SearchInput`.

---

## 5. Design tokens

### Color (CSS variables: light values on `:root`, dark on `.dark` — next-themes class strategy; dark is the default theme)
| Token | Dark (default) | Light |
|---|---|---|
| `--bg` app | `#0E0E14` | `#F7F7FB` |
| `--surface-1` panel | `#141414` | `#FFFFFF` |
| `--surface-2` raised / hover | `#1B1B24` | `#F4F5FF` |
| `--surface-3` selected | `#22223A` | `#ECEEFF` |
| `--border` | `#26263A` | `#E6E6EE` |
| `--text` | `#FFFFFF` | `#2A2A35` |
| `--text-2` | `#E6E6EE` | `#3F3F4D` |
| `--muted` | `#9A9AB0` | `#6A6A7A` |
| `--subtle` | `#6E6E84` | `#8A8AA0` |
| `--primary` | `#5E6BFF` | `#5E6BFF` |
| `--primary-hover` / `--primary-pressed` | `#4652E0` / `#3F4BD8` | same |
| `--accent-light` | `#8E97FF` | `#8E97FF` |
| `--violet` | `#7A3FE0` | `#7A3FE0` |
| `--tint-violet` | `#231A3A` | `#F1E9FF` |
| `--pos` / `--pos-bg` | `#3DBE8B` / `#11291F` | `#1A8F62` / `#E3F6EE` |
| `--neg` / `--neg-bg` | `#F0627A` / `#2E1218` | `#C92B44` / `#FFE8EC` |
| `--warn` / `--warn-bg` (REVIEW) | `#E0A040` / `#2C2110` | `#A86A12` / `#FFF2DC` |
| `--focus` ring | `#8E97FF` | `#5E6BFF` |

Dark semantic steps are lightened variants of the brand hex values, so text keeps ≥ 4.5:1 on `#141414`. Light mode uses the brand values exactly.

### Chart roles (validated with the dataviz validator)
| Role | Dark | Light | Notes |
|---|---|---|---|
| `--series-news` (Quant+NLP, news features) | `#7C86FF` | `#4652E0` | indigo |
| `--series-price` (Quant-only, price features) | `#D9822B` | `#B86A1C` | amber |
| `--series-bench` (EGX30) | `#8A8AA0` dashed 4 3 | `#8A8AA0` dashed | neutral reference |
| Diverging sentiment − / 0 / + | `#E86A55` / `#383842` / `#2FA6A6` | `#D4553F` / `#EFEFF4` / `#00918A` | coral ↔ teal |
| Sequential (coverage) | indigo ramp, 5 steps, zero = blank | same hue, light→dark | |
| Grid / axis | `#22222E` / `#6E6E84` | `#EEEEF4` / `#8A8AA0` | recessive |

Validator results: news↔price light ΔE CVD 30.8 / normal 34.0 (all pass); dark 29.2 / 30.5 (all pass). Coral↔teal light CVD 12.0, dark 12.7 (pass). Red↔green was rejected (deutan ΔE 4.7 / 3.4).

### Typography
- UI: **DM Sans** (variable, 400/500/600/700, via `next/font`), with `font-feature-settings: "tnum" 1, "cv11" 1` on all numeric cells.
- Arabic: **IBM Plex Sans Arabic** 400/500/600, set 1px larger than surrounding Latin text with line-height 1.75 for comfortable reading.
- Scale (px, size/line-height): 12/16 caption · 13/20 table and dense body · 14/22 body · 16/24 lead · 20/28 panel-title-large · 24/32 page title · 32/40 verdict · 44/48 KPI hero (Overview only).
- Sentence case everywhere. Labels are muted 12/16 weight 500, not uppercase.

### Spacing, radius, elevation and motion
- 4px base: 4, 8, 12, 16, 24, 32, 48. Panel padding is 16 (dense) / 20 (default). Grid gutter is 24.
- Radius follows hierarchy: chips 6, controls 8, panels 12, modal 16. Bars use 4px rounded data-ends only.
- Elevation: panels are flat with a 1px border. Only popovers and modals cast a shadow (`0 12px 32px rgb(0 0 0 / .35)` dark).
- Motion: 150ms ease-out for state changes. One orchestrated reveal on Model Comparison, where the CI bar draws in. Everything respects `prefers-reduced-motion`.

### Formatting rules (`lib/format.ts`)
- Returns `+12.3%`; differences between strategies in **pp** (`+2.1 pp`); turnover and small spreads in **bps** (`+35 bps`); prices `EGP 12.45`; IC 3 decimals (`0.041`); scores 2 decimals; counts with thousands separators.
- The minus sign is a real `−` (U+2212). Positive values always show `+`.
- Dates: `4 Jun 2023`, sessions `Sun 4 Jun 2023`, times in Cairo with "Cairo" suffix on hover.
- Null → "—" with `aria-label="No data"` (or "No PASS news").

---

## 6. Chart catalog

Every chart has a tooltip/crosshair, a legend for 2+ series plus direct end labels for ≤ 4 lines, a "View as table" toggle, a provenance tag, a skeleton, an empty state and an error state. One y-axis only, never dual axes.

| Chart | Form | Encoding | Interaction | Data |
|---|---|---|---|---|
| Cumulative return | multi-line | 3 lines, fold bands, as-of rule | crosshair, all values + Δ | I |
| Drawdown | area below 0 | same 3 series, shared x with above | synced crosshair | I |
| Per-rebalance excess | diverging bars | Q+NLP − Quant per date, + up / − down | hover, click → select date | I |
| CI bar (verdict) | interval on a number line | point + 95% CI, zero rule | tooltip with n, method | I |
| Metrics table | table | Δ column with sign/icon, CI text | sort none (fixed order) | I |
| Global importance | horizontal bars | sorted, color = group | hover value + rank | I |
| Price vs news share | 100% stacked bar per fold | amber/indigo, 2px gaps, labels | hover | I |
| Importance over time | small multiples (lines) | shared scales | synced crosshair | I |
| Ablation | dot + CI whisker | Δ metric per dropped group, zero rule | hover | I |
| SHAP waterfall | floating bars | base → contributions → score, group color | hover → feature, value, articles | I |
| Sentiment heat strip | heat grid | teal↔coral, hatched "—" for no news | cell hover | I values, R counts |
| Coverage heatmap | heat grid | indigo sequential, zero blank | cell hover | **R** |
| Price + news | lightweight-charts line/candles + markers | markers on affected session | hover article title | I price, **R** markers |
| Sentiment dynamics | line + bars | gaps preserved | crosshair | I |
| Event timeline | lane timeline | lane = event type, glyph = direction | hover | I |
| Rank history | step line, inverted y | top-K band shaded | crosshair | I |
| Reliability | line vs diagonal | before/after calibration | hover bin | I |
| Risk–coverage | line + τ marker | draggable τ | drag, readout | I |
| Gate pass rates | horizontal bars | 8 gates, threshold rule | hover | I |
| Route distribution | 100% bar + monthly stacked | PASS (teal-neutral) / REVIEW (warn) / REJECT (neg) + icons | hover | I |
| Membership timeline | swimlane | ▲ join ▼ exit | hover | I |
| KPI sparklines | sparkline | single series | none (tile only) | mixed |

Route colors are status colors and ship with icons (✓ PASS, ! REVIEW, ✕ REJECT).

---

## 7. Data layer and preprocessing (summary; built in Phase 2)
- `scripts/prepare_data.py` reads the raw JSON in one streaming pass. It normalises both schemas, unions Al Mal re-scrape duplicates by URL (taking the union of tickers and keeping the best match level per ticker) and then removes duplicates by body SHA-256. It converts times with `zoneinfo("Africa/Cairo")` (DST-aware: Egypt observed DST in 2023–2024) and maps each article to the next session (Sun–Thu, cutoff 14:30 Cairo).
- Measured sizes: index **without excerpts and with compact URLs ≈ 4.4 MB** (fits < 5 MB). Excerpts (240 chars) and full URLs go to `data/processed/articles/YYYY-MM.json` shards, read on demand on the server.
- `lib/data/` uses a `DataSource` interface (`getArticles(filter)`, `getCompany(ticker)`, `getRebalances()`, `getRankings(asof, model)`, `getBacktest(period, k)`, `getFeatureImportance(...)`, `getNlpQuality()`, …), Zod-validated. `adapters/mock.ts` today, `adapters/http.ts` later. The adapter is selected with `DATA_SOURCE=mock|http`.

---

## 8. Open questions (please answer with your approval)

1. **No price or security-master data is in the repo.** Only news is present. So prices, the EGX30 index, EGX100 membership and sectors must also be illustrative (badged) for now. Can you add the data-layer exports (security master, daily prices, EGX30 index, membership by review)? If so, they would become [R] and the backtest shapes would follow real prices.
2. **Amwal Al Ghad (15,645 articles) has no company tags.** Only 2,336 Al Mal articles link to companies (104 tickers). Options:
   (a) leave Amwal untagged, as market/macro news; or
   (b) *recommended:* tag Amwal titles and excerpts with an alias dictionary built from Al Mal's real `association_query` values. These would be stored as `match_level: "alias_derived_unverified"`, shown with a distinct chip, and kept separate in coverage stats.
3. **EGX trading holidays.** Without a holiday calendar, session mapping skips only Fri/Sat. Is that acceptable, or do you have the EGX holiday list?
4. **Rebalance cadence.** Monthly with 12 training + 24 test rebalances, as proposed above, or a different cadence or K default (I propose K = 20)?
