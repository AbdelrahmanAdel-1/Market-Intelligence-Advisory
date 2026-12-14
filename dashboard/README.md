# Market Intelligence & Advisory

A B2B research web app, built as a graduation project co-supervised by **Finaira**, that answers one question:

> **Can Arabic financial-news sentiment improve EGX stock selection and outperform the EGX30?**

The app compares two learning-to-rank models on the same stocks and the same dates. One sees **price features only** (Quant-only); the other also sees **news features** (Quant+NLP). The only difference is the news, so any gap between them is what news added. Every claim comes with a 95% confidence interval, and "news does not help" is shown as a legitimate answer.

- Full system description: [`docs/Market_Intelligence_Advisory_End_to_End_Overview.md`](docs/Market_Intelligence_Advisory_End_to_End_Overview.md)
- Design spec (layouts, components, tokens, charts): [`docs/design-spec.md`](docs/design-spec.md)
- Build log and decisions: [`docs/progress.md`](docs/progress.md)

---

## Contents

1. [Read this first: real vs illustrative](#1-read-this-first-real-vs-illustrative)
2. [Run it](#2-run-it)
3. [A 10-minute walkthrough for the meeting](#3-a-10-minute-walkthrough-for-the-meeting)
4. [How to read any page](#4-how-to-read-any-page)
5. [Page guide, section by section](#5-page-guide-section-by-section)
6. [Architecture](#6-architecture)
7. [Connecting the real backend (FastAPI)](#7-connecting-the-real-backend-fastapi)
8. [Data preparation](#8-data-preparation)
9. [Quality: accessibility, responsiveness, errors, performance](#9-quality-accessibility-responsiveness-errors-performance)
10. [Known limitations](#10-known-limitations)
11. [Project structure](#11-project-structure)

---

## 1. Read this first: real vs illustrative

The data layer is built, but the NLP models and the backtest have not been run yet. So the app mixes **real data** with **illustrative data** from a seeded, deterministic generator that runs over the real tickers. Every panel says which it is.

| Real (from the news corpus) | Illustrative (generator, until the pipeline runs) |
|---|---|
| 17,926 unique Arabic articles: titles, short excerpts, sources, dates, links | Prices and the EGX30 index level |
| The EGX session each article first affects (Cairo time, 14:30 cutoff) | Laya sentiment, Qwen events, guardrail routes (PASS / REVIEW / REJECT) |
| Company tags and their match levels (104 companies) | Features, rankings, backtests, confidence intervals |
| Monthly news coverage per company and source | NLP quality metrics |
| Index-review snapshot tags from Al Mal | Sectors and most of the EGX100/EGX30 membership |
| The preprocessing report (duplicates, flags, rules) | |

**One exception is real:** the **Ranking results** page (`/ranking-results`) shows the actual walk-forward evaluation of Model A (quant only, 15 PoC companies), loaded into PostgreSQL and served by the results API. It never uses the generator; if the API isn't running, the page says so. See [§7](#7-connecting-the-real-backend-fastapi).

**What this means in the meeting:** the numbers on Model comparison (for example "+8.5 pp, 95% CI −5.4 to +18.3") **are not research results**. They show how the real results will be presented once the backtest runs. Each such panel carries the tag *Illustrative — pending backtest*.

Three other rules hold everywhere:
- **No news is not neutral.** Missing news shows as "—" or a hatched cell, never as 0 or "Neutral".
- **Only PASS records feed features.** REVIEW and REJECT records are shown but excluded.
- **No look-ahead.** Every page reads the as-of date in the top bar and only uses data known by then.

---

## 2. Run it

Requirements: Node 20+ (tested on 24), Python 3.11+ (only for data preparation).

### First-time setup (teammates)

The news data is **not in the repository**: its bulk-reuse rights aren't confirmed. Each teammate gets the raw file privately and generates the processed data locally:

1. Clone the repo and run `npm install`.
2. Get `EGX_News_100MB_Sample.json` from the team (shared privately, never through git).
3. Put it at **`data/raw/EGX_News_100MB_Sample.json`** (create the `data/raw/` folder if it doesn't exist).
4. Run **`npm run prepare-data`**. It writes everything under `data/processed/`.
5. Run `npm run dev` and open http://localhost:3000.

Until step 4 has run, the app has no data to read and pages fail to load. Both `data/raw/` and `data/processed/` are git-ignored, so don't force-add them.

```bash
npm install
npm run prepare-data      # needs data/raw/EGX_News_100MB_Sample.json (not in git)
npm run build
npx next start -p 3100    # http://localhost:3100
```

For development, use `npm run dev` (port 3000).

| Script | What it does |
|---|---|
| `npm run prepare-data` | Reads the raw news file once and writes `data/processed/` (see §8) |
| `npm run dev` / `npm run build` / `npm start` | Next.js dev server, production build, production server |
| `npm run typecheck` / `npm run lint` | TypeScript (strict) and ESLint |
| `npm run smoke` | Runs the whole data layer in about 0.6 s and prints key numbers |
| `npm run audit` | Against a running server: page overflow, console errors and axe-core WCAG 2.2 AA checks on every route (§9) |
| `node scripts/screenshot.mjs /route name --full` | Screenshots at 1280px and 820px, dark and light (`OUT=<dir>`) |

All of `data/processed/` is git-ignored. `articles-index.json` and the `articles/` shards contain article titles and excerpts, and the rest is derived from the same file. Regenerate it with `prepare-data`.

**Sign-in** is a demo. Any email and password work, and pages don't require it, so you can open any link directly.

---

## 3. A 10-minute walkthrough for the meeting

| # | Page | Show | Say |
|---|---|---|---|
| 1 | **Methodology** | The architecture diagram, then the 8 rules | "Prices and news are prepared separately and meet at one key only: company × trading session. Each rule protects the comparison from one specific failure." |
| 2 | **Data & universe** | Coverage heatmap, then the de-duplication steps | "This is the real corpus: 19,859 raw records became 17,926 unique articles. Blank cells mean no news, which we never treat as neutral." |
| 3 | **News** | Filter by a company (COMI), open a source link | "Each article is mapped to the session it can first affect. We show titles and excerpts only; reuse rights aren't confirmed." |
| 4 | **NLP quality** | Summary chips, gauges, guardrail bars | "Before any signal is used, the NLP layer has to pass conditions fixed in advance. Only PASS records reach the model." |
| 5 | **Model comparison** ★ | Verdict sentence and its CI bar, then the metrics table | "The verdict is one sentence and one interval. Here it crosses zero, so this run would *not* prove news helps, and the page says so." |
| 6 | **Explainability** ★ | Price vs news share, then a stock's waterfall | "We can show how much of the model is news, and why one stock ranks where it does, down to the articles behind it." |
| 7 | **Rankings → Company** | Top-20 cut-off; click a mover; Watch button | "The whole EGX100 as of that date, with and without news. A company page shows price, news, sentiment and rank history together." |
| 8 | **Top bar** | Change the as-of date to 2023 | "Every page follows this date, so you can stand in June 2023 and see only what was known then." |

Two good live moments:
- Change **As of** in the top bar and show that charts stop at that date.
- On Model comparison, click a bar in **Effect per rebalance** to load that month's rank movers.

---

## 4. How to read any page

**Top bar (shared by every page)**
- **As of**: a rebalance date (the first EGX session of each month, Aug 2021 – Jul 2024). Every page uses only data up to this date. The fold label shows which test fold it belongs to.
- **Context** (or inline on wide screens): **Period** (fold 1–4, all test, training), **Model** (LambdaMART or ListNet) and **K** (portfolio size 10/20/30). All four live in the URL, so a link reproduces the exact view.
- **Workspace switcher** (demo organisations): changes watchlists and alerts only.
- **Search (Ctrl K / ⌘K)**: jump to any company (ticker, English or Arabic name) or page; type a ticker to add it to a watchlist.
- Theme toggle (dark default), and the account menu with sign out.

**The colour language**
- **Indigo = news.** Quant+NLP, news features, article markers.
- **Amber = price.** Quant-only, price features.
- **Grey dashed = market.** The EGX30 benchmark.
- **Teal ↔ coral = sentiment** (chosen over red/green so it stays readable with colour blindness).
- Green/red appear only with a + / − sign and an arrow, never as colour alone.

**Tags on panels**
- *Real data*: from the corpus.
- *Illustrative*: from the generator; hover for details.
- *Real news, illustrative signals*: a mix, for example real article titles with generated sentiment.

**Other conventions**
- Every chart has a **Chart / Table** toggle. The table holds every value, for screen readers and for exact numbers.
- Numbers use a real minus sign (−), "pp" for differences between strategies and 95% confidence intervals wherever there is uncertainty.

---

## 5. Page guide, section by section

### Overview (`/`)
*The market pulse at the as-of date.*

| Section | What it shows | How to read it | Data |
|---|---|---|---|
| KPI row | **Quant+NLP portfolio** return vs the EGX30, **News edge** (annualised, with a mini CI bar), **PASS rate**, **Articles this period** (vs the prior period) | Each tile has a sparkline or mini chart. "News edge" is the headline difference between the two models so far | KPIs illustrative; article count **real** |
| Equity curves | Cumulative return of Quant+NLP, Quant-only and the EGX30 up to the as-of date | Nothing after the as-of date is drawn | Illustrative |
| Latest high-impact signals | The strongest PASS sentiment in the last 20 sessions: ticker, event, direction and the Arabic headline | Headlines link to the company; direction always has ▲/▼ | Real titles, illustrative scores |
| Sentiment by sector | Sectors × last 26 weeks, teal (positive) ↔ coral (negative) | **Hatched cells = no PASS news**, not neutral | Illustrative values, real counts |

### Model comparison ★ (`/model-comparison`)
*Does adding news change results on unseen periods, and by how much?* This is the core page.

| Section | What it shows | How to read it |
|---|---|---|
| **Verdict** | One sentence: "Across N unseen rebalances, adding news changed annualised return by X pp (95% CI a to b)", a CI bar with a zero line, and the effect on Sharpe, Rank IC and NDCG@30 | If the bar crosses zero, the copy says the evidence does **not** show that news adds value. A "no" is a valid research result |
| Selectors | Evaluation period (folds 1–4, all test, training), portfolio size (top 10/20/30), ranking model | Both models always see the same universe and dates |
| Cumulative return | Three lines with shaded walk-forward fold bands and an as-of rule; end labels show final values | Indigo above amber means news helped over that span |
| Drawdown | Fall from each strategy's running peak, on the same x-axis | Shows risk, not just return |
| Effect per rebalance | One bar per test rebalance: Quant+NLP minus Quant-only, plus the win rate ("news helped in 13 of 24") | **Click a bar** to load that month's rank movers |
| Metrics | Table of EGX30 / Quant-only / Quant+NLP and the **news effect** row with 95% CIs (bold when the CI excludes zero) | Rank IC and NDCG measure ranking quality; turnover shows trading cost pressure |
| Rank movers | The stocks whose rank changed most when news was added, with average/trend/shock news features and the top driver article | Expand a row for up to 3 PASS articles; links go to the company page and its explanation |

CIs come from a paired block bootstrap over rebalances. All values are illustrative.

### Explainability ★ (`/explainability`)
*Which features drive the ranking, how much of that is news, and why a stock is ranked #N.*

| Section | What it shows | How to read it |
|---|---|---|
| Model / measure | LambdaMART or ListNet; **SHAP** (contribution to each score) or **Gain** (share of tree splits) | SHAP is the default and the one to discuss |
| Global importance | Features sorted by importance, grouped into Price (amber) and News (indigo) | News features: `sent_avg_20s`, `sent_trend`, `sent_shock`, `news_count_20s`, event counts |
| Price vs news share | A 100% bar per period: how much of the model's importance is price vs news | The simplest answer to "how much is news?" |
| Importance over time | Small multiples: the top 8 features at each rebalance on one shared scale, training shaded | Shows whether news importance is stable or episodic |
| Ablation | Remove one feature group, re-run, and see the change in the metric, with CI whiskers | **Below zero = worse without it, so the group helps.** A filled dot means the CI excludes zero |
| Why is X ranked #N? | A SHAP waterfall from base score through each feature to the final score; pick any ticker. It lists the PASS articles it is "based on" | Stocks with no PASS news show "no news (not neutral)", and those features add nothing |

### Rankings (`/rankings`)
*The full point-in-time universe at one rebalance.*
- A header with the rebalance, its fold and the member count, for example "95 EGX100 members at 1 Jul 2024".
- **Top 10/20/30** buttons; a 3px indigo rule and a "Portfolio cut-off (K = 20)" row mark the portfolio.
- Grid columns:
  - rank (with news), ticker (EGX30 chip), company (English and Arabic), sector
  - score and rank without and with news, **Δ score / Δ rank**
  - PASS news in the last 20 sessions, sentiment average ("—" when there is none)
  - portfolio membership
- Search (English, Arabic, sector), a column picker, a rebalance picker, and **Export CSV** with a provenance header row. The header and first columns stay fixed while you scroll.

### Ranking results (`/ranking-results`): real data
*How well Model A ranked the 15 PoC companies on each walk-forward evaluation date.*
- **Results by round:** NDCG@3 (primary), NDCG@5, NDCG@10, IC, RankIC and its IR, the top-3 minus bottom-3 spread (risk-adjusted and plain return) and the share of days it was positive. The development table ends with the mean row exactly as the report wrote it.
- **By day:** NDCG@3 and the spread for the chosen round. Click a day, or use the table view, to open its ranked list.
- **Ranked list:** all 15 companies in score order with the actual grade and realized returns. Those columns are known only after the exit date. Tied scores are marked (tied ×N); a tie that crosses the top/bottom-3 line is noted in the spread chart's tooltip and footnote.
- The final lockbox (R5–R6) appears as its own tab only when the API is started with `EGX_API_INCLUDE_LOCKBOX=1`, which needs the project owner's approval. It is never averaged with development.

### Companies (`/companies`) and company detail (`/companies/COMI`)
**List:**
- All 104 companies the news covers, sorted by coverage.
- Columns: articles (real), last article, current rank and Δ, sentiment average.

**Detail**, for one company at the as-of date:

| Section | What it shows | Data |
|---|---|---|
| Header | Ticker, English and Arabic names, sector, EGX100 status, **Watch** button (add to a watchlist), "Why #N?" link to Explainability | Mixed |
| Price and news | Daily close with **news markers** on the session each article affects; the strip below counts articles per session | Illustrative price, **real** markers |
| Snapshot | Rank now and its change, PASS news count, sentiment average/trend/shock, monthly coverage | Mixed |
| Sentiment dynamics | 20-session average, trend vs the prior 40, and shock bars | **Gaps are real gaps** (no PASS news) |
| Rank history | Rank at each rebalance, inverted (1 at the top), with the top-K band | Gaps mean not a member then |
| Event timeline | Events from PASS articles by type; ▲ positive, ▼ negative, ◆ mixed; the tail shows the expected horizon | Illustrative |
| Articles | Newest first: date, session, source, Arabic title (link), match level, route chip, sentiment | **Real** titles/dates/links, illustrative route and score |

An unknown ticker shows a "No company with that ticker" page.

### News (`/news`)
*The real Arabic feed.*
- **Filters**, stored in the URL so a filtered view can be shared:
  - search titles (normalises alef/ya/ta-marbuta and diacritics)
  - company, source, tagged/untagged, date range
  - sentiment and event (PASS only), route
- **Feed rows:**
  - Arabic title (right to left), a two-line excerpt, source, published time (Cairo) and **the session it affects**
  - company chips with per-company sentiment (`COMI ▲ +0.42`, or `COMI —` when the record is not PASS), a route chip, and an "Open source" link
- The server filters and returns 50 per page; the browser never receives the full index.
- Untagged articles (most of Amwal Al Ghad) say "No company tag".

### NLP quality (`/nlp-quality`)
*Can the sentiment and event outputs be trusted?* Each metric is shown against a pass condition fixed in advance.

| Section | What it shows | How to read it |
|---|---|---|
| Summary | "n of 6 pass conditions are met", with a chip per condition | **Meets** = whole CI on the right side; **Borderline** = CI straddles the threshold; **Below** = whole CI on the wrong side |
| Sentiment (Laya) and evidence | Gauge rows: macro-F1, κ vs annotator κ, severe-flip rate (≤ 3%), verbatim evidence (≥ 98%) | The dashed marker is the pass condition; the tinted side passes |
| Event extraction (Qwen) | Per field (event, scope, direction, horizon, evidence): score with CI vs human parity | |
| Calibration | Reliability diagram before/after calibration; ECE (≤ 0.10) and Brier | Closer to the diagonal is better |
| Risk–coverage and τ | Drag the τ slider (or click the chart) to trade coverage for precision | This is the **G6 confidence gate alone**; the full PASS route adds the other 7 gates, which is why its precision gauge is higher |
| Guardrails G1–G8 | Pass rate per gate (schema, target, evidence, model conflict, financial logic, confidence, timing, duplicates); the weakest is highlighted | A record is PASS only if it clears all 8 |
| Routes | PASS / REVIEW / REJECT overall and per month | REVIEW and REJECT never feed features |

### Data & universe (`/data-universe`)
*What the research stands on.*

| Section | What it shows | Data |
|---|---|---|
| News corpus | 17,926 unique articles (from 19,859 raw), 3,136 linked to 104 companies, 14,790 unlinked (market/macro news) | **Real** |
| Security master | 155 securities, 128,097 daily price rows, 1,289 EGX30 index days, as stated by the data layer (its exports aren't in this repo yet) | Stated figures |
| Index membership by review | EGX30 and EGX100 per semi-annual review: members, ▲ joined / ▼ left, how many are in the real snapshot; the review in effect on the as-of date is highlighted | Mixed |
| Members per security | A ticker × review grid (changes only, or all 104). Darker = EGX30, lighter = EGX100 only, **dot = in the real Al Mal snapshot** | Mixed |
| Articles per month | Unique articles by source (Al Mal, Amwal Al Ghad) | **Real** |
| News coverage by company | Companies × 36 months heatmap, **blank = no articles**; toggle all links / Al Mal tags / alias-derived; top 25 or all | **Real** |
| From raw records to unique articles | Each de-duplication step: −2 no date, −1,877 Al Mal re-scrapes merged, −54 duplicate bodies | **Real** |
| How articles are linked to companies | Link counts by match level, each marked Verified / Review / Unverified | **Real** |
| Al Mal extraction flags | Body status (over 4,214 raw records) and quality flags (over 2,334 unique articles) | **Real** |
| Rules applied | Session mapping, alias stoplist (Arabic), reuse rights, report date | **Real** |

Months and reviews after the as-of date are **greyed, not hidden**, because this is an audit page.

### Methodology (`/methodology`)
*How the system works.*
- **System architecture:** an SVG diagram. Price stream (amber) and news stream (indigo) meet only at the company × session key. Dashed = designed, not yet run. REVIEW/REJECT never feed features.
- **Three questions, measured separately:** correctness (NLP quality), coverage (Data & universe), usefulness (Model comparison), each linked.
- **The rules we build by:** the 8 numbered rules, each with "Protects against …" (survivorship bias, wrong-company joins, look-ahead, mixed news, sentiment-only blind spots, borrowed US settings, self-grading, fake data).
- **Following one article through the system:** an invented Al-Ofoq article, in Arabic and English, through 8 stages, from ingest to backtest.
- **What counts as an answer:** both outcomes, and what is handed over at the end.
- **Key choices:** Laya, Qwen3-8B, the LLM jury plus a 500-pair gold sample, learning-to-rank, and the two benchmarks, each with why.

### Workspace: Watchlists, Alerts, Settings, Sign-in
- **Watchlists** (`/watchlists`):
  - Named lists per workspace (demo lists included).
  - Rows show the price trend (60 sessions), rank of N, change since the previous rebalance, PASS news since then and the last article session (real).
  - Add companies with *Add company*, the **Watch** button on a company page, or Ctrl K.
- **Alerts** (`/alerts`):
  - Rules for *rank moves ≥ N*, *sentiment shock below −X* and *new PASS article*, over all EGX100 members or one watchlist.
  - In-app/email checkboxes and a pause switch.
  - Each rule previews **which companies it would have caught** at the as-of rebalance (illustrative).
- **Settings** (`/settings`): profile (demo), theme (dark, light, system), workspace, **which data source is active** (mock or FastAPI), keyboard shortcuts, clear local data.
- **Sign-in** (`/sign-in`): a demo sign-in that sets a session cookie. "Continue with SSO" signs in a demo user; sign out is in the account menu.

Watchlists and alert rules are stored **in this browser only** (localStorage), per workspace, and the pages say so. Alerts are not evaluated on live data and email is not connected.

---

## 6. Architecture

```
data/raw/ (never in git) ──prepare_data.py──▶ data/processed/  (real news, coverage, report)
                                                    │
                     lib/data/adapters/mock  ◀──────┘   + seeded generator (lib/data/adapters/mock/*)
                     lib/data/adapters/http  ──▶ FastAPI /v1/... (future)
                                │  both implement DataSource, responses validated by Zod
                                ▼
                          lib/data/index.ts   (the only module pages import; "use cache")
                                ▼
            Server components (pages) ──small serialisable props──▶ client charts / tables
```

- **Next.js 16 App Router** (Cache Components and Partial Prerendering), TypeScript strict, Tailwind v4, shadcn/ui (Radix).
- **Charts:** Recharts (analytics) and lightweight-charts (price). **Grids:** TanStack Table v9. **Schemas:** Zod. **Icons:** lucide.
- **Every response is an envelope** `{ data, provenance: real | illustrative | mixed }`, so the tags in the UI come from the data, not from page code.
- **The generator is pure and seeded:** the same seed, ticker and date always give the same numbers. It contains a simulated market, a linear ranking model with exact SHAP, the backtest with paired block-bootstrap CIs, ablation, and the NLP-quality metrics.
- **Server components by default.** `"use client"` is only used for charts, tables and controls. The full article index never reaches the browser.

---

## 7. Connecting the real backend (FastAPI)

Set two environment variables and restart:

```bash
DATA_SOURCE=http API_BASE_URL=http://localhost:8000 npm run build && npx next start -p 3100
```

The HTTP adapter (`lib/data/adapters/http.ts`) calls these endpoints and validates every response against the same Zod schemas in `lib/data/schemas.ts`:

```
GET /v1/meta                       GET /v1/overview?asOf&model&k
GET /v1/articles?q&source&...      GET /v1/rankings?asOf&model&k
GET /v1/articles/{id}              GET /v1/backtests?period&model&k
GET /v1/companies                  GET /v1/rank-movers?asOf&model&k&limit
GET /v1/companies/{ticker}         GET /v1/explainability?model&measure
GET /v1/companies/{ticker}/timeseries   GET /v1/explainability/{ticker}?asOf&model
GET /v1/watch-summaries?asOf&model GET /v1/nlp/quality
GET /v1/universe                   GET /v1/coverage
GET /v1/data-quality
```

When an endpoint returns real results, it should send `provenance.kind: "real"`. The *Illustrative* tags then disappear on their own. If the API is down, pages show a "This view couldn't load its data" panel with **Try again**, and the rest of the app keeps working.

### Ranking results: already served

The results API in this repository (`src/egx_mi/api/`) already serves the walk-forward ranking results, and `/ranking-results` always reads them from it, even with `DATA_SOURCE=mock`. From the repository root:

```bash
python -m egx_mi.models.ranking_report development        # writes data/processed/ranking/ranking_evaluation/development
python -m egx_mi.evaluation.load_ranking_results data/processed/ranking/ranking_evaluation/development
pip install -e ".[api]"
uvicorn --factory egx_mi.api.main:create_app --port 8000
```

```
GET /v1/ranking-results                                         stages, rounds, the stored mean row
GET /v1/ranking-results/{stage}/rounds/{round}                  round summary, daily metrics, dates
GET /v1/ranking-results/{stage}/rounds/{round}/ranked-lists/{date}   the 15 ranked companies
```

Check a running API against the dashboard's schemas with `API_BASE_URL=http://localhost:8000 npm run smoke:results`. The lockbox stage stays hidden unless it was loaded with `--allow-lockbox` **and** the API runs with `EGX_API_INCLUDE_LOCKBOX=1`; both need the project owner's approval.

---

## 8. Data preparation

`scripts/prepare_data.py` (`npm run prepare-data`) streams the raw JSON once:

1. Normalises the two source schemas:
   - **Amwal Al Ghad**: naive-UTC timestamps, no company tags.
   - **Al Mal**: ISO timestamps with offset, company associations with match levels.
2. Drops 2 records with no date (HTTP 400 pages).
3. Merges 1,877 Al Mal re-scrapes of the same URL, taking the **union** of their tickers.
4. Removes 54 exact duplicate bodies (SHA-256). The result is **17,926 unique articles**.
5. Converts times with `Africa/Cairo` (Egypt observed daylight saving in 2023–24) and maps each article to the **first EGX session it can affect**. Sessions run Sun–Thu; after 14:30 or on Fri/Sat, the article goes to the next session.
6. Tags Amwal articles with an alias dictionary built from Al Mal's real queries (809 links, shown as *unverified*), with a stoplist of ambiguous names.

It writes `articles-index.json` (< 5 MB), monthly `articles/YYYY-MM.json` shards (excerpts and URLs, read on demand on the server), `companies.json`, `coverage-monthly.json`, `index-reviews.json` and `prep-report.json`.

---

## 9. Quality: accessibility, responsiveness, errors, performance

Phase 4 results, measured on the production build:

- **Accessibility:** `npm run audit` runs **axe-core (WCAG 2.0/2.1/2.2 A and AA)** on all 14 routes at 390px, 820px and 1280px, in dark and light. **All checks pass.** To get there:
  - Small text meets ≥ 4.5:1 contrast. The light-mode `--pos`, `--warn` and `--subtle` and the dark `--subtle` are slightly darker or lighter than the original hex values. Primary buttons rest on the brand's own `#4652E0`.
  - Accessible names include the visible text.
  - Horizontally scrolling regions are keyboard-focusable and named.
  - There's a "Skip to content" link, every chart has a table twin, and Arabic text carries `dir="rtl" lang="ar"`.
  - Colour is never the only cue.
- **Responsive:** no horizontal page scroll on any route at 390, 820 or 1280px. Wide tables and charts scroll inside their own panel.
- **States:**
  - Loading: skeleton panels while data streams in.
  - Empty states: no results, empty watchlist, no PASS news.
  - Errors: a route error boundary that keeps the shell usable, an app-wide 404, an unknown-ticker page and a root `global-error`.
- **Performance** (local production server, first load):
  - LCP is 100–300 ms on most pages and about 660 ms on company detail.
  - Compressed JavaScript runs from ~225 KB (sign-in) to ~455 KB (company detail, which carries both chart libraries).
  - Data is fetched and cached on the server (`"use cache"`, hours). Pages send only trimmed series (closes up to the as-of date, 50 articles per page).

---

## 10. Known limitations

- **Prices, NLP outputs, features, rankings and backtests are illustrative** until the data-layer exports and the model pipeline are connected. Sectors and most index membership are illustrative too.
- **No EGX holiday calendar:** sessions skip Fri/Sat only.
- **Amwal Al Ghad has no source tags.** Its company links come from an alias dictionary and are labelled unverified.
- **Sign-in is a demo.** Pages aren't gated, and watchlists and alerts live in the browser only.
- **Unknown tickers return HTTP 200** with the not-found panel, because the page streams before the ticker is resolved (a side effect of Partial Prerendering).
- **Company detail is the heaviest page** (~150 KB compressed HTML). Next embeds both the prerendered and the resumed payload; the app itself sends each series once.

---

## 11. Project structure

```
app/
  (app)/                 every page inside the shell (sidebar, top bar, footer)
    page.tsx             Overview
    model-comparison/  explainability/  rankings/  companies/[ticker]/  news/
    nlp-quality/  data-universe/  methodology/  watchlists/  alerts/  settings/
    error.tsx            route error boundary
  sign-in/               demo sign-in (server actions in actions.ts)
  not-found.tsx  global-error.tsx  globals.css (tokens, light + dark)
components/
  shell/                 sidebar, top bar menus, command palette, footer, context controls
  data/                  Panel, PageHeader, ProvenanceTag, Delta, RouteChip, states
  charts/                ChartPanel (chart/table toggle), legends, series roles
  overview/ model-comparison/ explainability/ rankings/ company/ news/ nlp/
  data-universe/ methodology/ workspace/   page-specific pieces
  ui/                    shadcn/ui primitives
lib/
  data/                  schemas.ts (Zod), source.ts (interface), index.ts (cached API),
                         adapters/mock (corpus + generator), adapters/http (FastAPI)
  format.ts              numbers, dates, signs, "—" for missing
  context.ts             as-of / model / K / period from the URL
  local-store.ts         per-browser watchlists and alerts
scripts/
  prepare_data.py        raw news → data/processed
  smoke-data.ts          data-layer smoke test
  audit.mjs              overflow + console + axe audit
  screenshot.mjs         screenshots for review
docs/                    overview, design spec, progress log
```

---

*Built by the NexaForge team. Co-supervised by Finaira.*
