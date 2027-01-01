# Dashboard inventory: facts only

**Date:** 31 Dec 2026.
**Code inspected:** `main` at 1a63316, **plus uncommitted working-tree changes** (21 files: +485 / −270, and 3 new backend files). They are listed in §8.
**Method:**
- Read the code.
- Ran PostgreSQL 17 in Docker, the FastAPI server on :8000 and the Next.js dev server on :3100.
- Crawled every page while signed in, with Playwright.
- Read the API's OpenAPI list.
- Queried the database (read-only row counts).

No code was changed for this report.

---

## 1. Stack

| Layer | What is used |
|---|---|
| Framework | Next.js 16.4.6 (App Router, server components, `"use cache"`), React 19.3 |
| Language | TypeScript (strict) in the dashboard; Python 3.10 in the API and models |
| UI / styling | Tailwind CSS 4.3, shadcn/ui (on Radix), lucide-react icons, cmdk command palette, next-themes |
| Charts | Recharts 3 for analytics charts; some charts are hand-written SVG; lightweight-charts 5 is installed but not imported (see §8) |
| Tables | TanStack Table 9, with TanStack Virtual |
| Validation | Zod 4 schemas in `dashboard/lib/data/schemas.ts` |
| Auth | Better Auth 1.7 (email/password and Google). Users, accounts and sessions are stored in PostgreSQL through Flyway migrations. |
| Backend / API | FastAPI (`src/egx_mi/api`) using psycopg on read-only connections with a 10 s statement timeout |
| Database | PostgreSQL 17 in Docker (`egx-postgres`); schema managed by Flyway (`database/migrations`) |
| Data layer | Pages read only through `dashboard/lib/data/index.ts`. `DATA_SOURCE` = `mock` (default) or `http`. It is **not set** in `.env.local`, so the mock adapter is active. Risk, news, company and data-summary calls always go to the HTTP API. |

**How to run it:**
```
docker compose up -d db                                   # Docker Desktop must be running
PYTHONPATH=src .venv/Scripts/python -m uvicorn --factory egx_mi.api.risk_ranking:create_app --port 8000
cd dashboard && npm run dev                               # http://localhost:3100 (sign-in required)
```

**Other scripts:** `typecheck`, `lint`, `smoke`, `audit`, `prepare-data`, `build`.

---

## 2. Pages

Every route below returned HTTP 200 while signed in, with no console errors. An unknown route returns a custom 404 page.

| Route | Purpose | Sections (on-page headings) | Charts / tables | What the user can click or change |
|---|---|---|---|---|
| `/` (Risk view) | Home summary of the risk ranking | Riskiest company · Typical daily volatility · Large falls in the High risk group · Ranking score (NDCG@3) · Where the risk is · What changed in a week · Did the groups mean anything? · What drives the ranking | KPI tiles and SVG charts, no tables | Risk/News view switch, links to detail pages, search |
| `/?view=news` | Home summary of the news layer | In short · Articles read · Negative news · Best model so far · News-day risk hint · News tone, week by week · Latest headlines · The models | 1 Recharts chart | View switch, headline links, model links |
| `/risk-ranking` | The 15 companies ranked by predicted 20-session volatility on one day | Day header · ranked table · How reliable is it? | 2 tables | Model switch (4 models), metric select, date controls (prev/next/picker), company links, news cell; challenger models add a "compare with price model" block |
| `/model-comparison` | The four models side by side | The models (4 cards, best marked) · In short · All four models at a glance · Compare the price model with · Top-3 ranking score, day after day · Day by day: which model ranked better? · Head to head (Development / Unseen test) · Lighter versions we also tried | 2 charts, 2 tables | Challenger switch (`?vs=`), metric select |
| `/explainability` | Why a model ranks a company where it does | {Company} in business terms · How right was this ranking? · Why {company} ranks n of 15 (reasons in plain words) · How the risk score adds up · What drives the model overall · All companies on this day | 1 table and contribution bars | Model switch (4), metric select, date controls, company selector |
| `/news-analysis` | Step 1: what the news says | In short · Articles read · Negative · Positive · News tone, week by week · Negative share by company · Company profiles · Who gets covered, and when | 1 chart, 2 tables | Step tabs (1–3), company links |
| `/news-analysis/market` | Step 2: how the market reacts | The year at a glance · In short · How the market moves on news days · Was there news before the jumps? · Risk jumps and the headlines before them · Busier news weeks, more volatile weeks? | 2 charts, 4 tables | Step tabs, headline links |
| `/news-analysis/value` | Step 3: value beyond prices | In short · Does the news tell us what prices miss? · The same test with LLM events · Adding news to the ranker (M0 to M6) · Risk and opportunity screen | 7 tables | Step tabs |
| `/news-analysis/[ticker]` | News profile of one company | Latest risk rank · News coverage · Negative articles · Pending developments · Risk rank and news sentiment · When the model says calm but there is news · Event sentiment over time · Laya and the LLM on this company · Articles and what was extracted | 3 charts, 1 table | Article links (to the source), back links |
| `/news` | Searchable feed of POC articles (1,803) | Filters · article list | No charts or tables | Text search, company / decision / date selects, pagination, source links |
| `/companies` | Cards for the 15 POC companies | Company cards (name, sector, risk, news) | none | Card links |
| `/companies/[ticker]` | One company | Last close · Change over the year · Risk level · News · Why it ranks here · Price over the year · Latest news | 1 chart | Watch button, news links, explainability link |
| `/nlp-quality` | Guardrail results for the NLP layer | In short · Held for review (887) · The eight checks · How sure is Laya? · When Laya's methods disagree · By company | 4 tables | Group / decision filters, article links |
| `/data-universe` | Data layer and coverage | The data layer · The POC study · News sample prepared for this page · Index membership by review (swimlane and matrix) · Articles per month · News coverage by company · From raw records to unique articles · How articles are linked to companies · Al Mal extraction flags · Rules applied | 1 chart, 4 tables | Hover, links |
| `/watchlists` | The user's own company lists | List panel (e.g. "Core holdings") with price, risk and news per session | 1 table | Create, rename and delete lists; add and remove companies; date controls |
| `/alerts` | Rules for risk and news changes, with their firing history | Your rules · Alert history · New rule | none | Add, toggle and delete rules (select inputs) |
| `/settings` | Profile, theme, shortcuts, session | Profile details · Appearance · Keyboard shortcuts | 1 table | Edit name, role and organisation; Dark/Light/System; sign out |
| `/sign-in`, `/sign-up` | Authentication | Form, Google button | none | Email/password, Google |

**Global UI:**
- Collapsible sidebar (state kept in localStorage).
- Mobile menu (Sheet).
- Command palette (search companies and pages).
- Theme menu.
- Footer with the sponsor logo.

---

## 3. Data source per page

| Page | Status | Source |
|---|---|---|
| `/` risk view | REAL | `GET /v1/news-analysis/compare` (all 3 challengers), `/v1/news-analysis/value`, `/v1/risk-ranking/*` → tables `model_runs`, `predictions`, `poc_stock_prices_daily` |
| `/` news view | REAL | `GET /v1/news-analysis`, `/value`, `/compare` |
| `/risk-ranking` | REAL | `/v1/risk-ranking`, `/scorecard`, `/{date}`, `/v1/news-analysis/context/{date}`, `/compare`, `/compare/{date}` |
| `/model-comparison` | REAL | `/v1/news-analysis/compare?model=…` ×3, `/value`; ablation panel from `data/processed/ranking/*/summary.json` |
| `/explainability` | REAL | `/v1/risk-ranking/{date}/explanation?model=…` (exact Ridge contributions) |
| `/news-analysis` (+ market, value, ticker) | REAL | `/v1/news-analysis`, `/market`, `/value`, `/companies/{ticker}`. Uses Laya JSONL, JAIS JSONL (`data/interim/llm_events/jais_v1.jsonl`), the residual summaries and the DB. Badge: "Real data" (it would switch to "mixed" if the JAIS file were missing). |
| `/news` | REAL | `/v1/news-analysis/feed`, `/guardrails` |
| `/nlp-quality` | REAL | `/v1/news-analysis/guardrails` |
| `/companies`, `/companies/[ticker]` | REAL | `/v1/poc-companies`, `/{ticker}`. Sector names are **hardcoded** in `src/egx_mi/api/companies.py` (`PROFILE`); the DB `companies.sector` is NULL. |
| `/watchlists`, `/alerts` | REAL data, local storage | `/v1/poc-companies/daily`. The lists and rules live in browser `localStorage` (`dashboard/lib/local-store.ts`), not in the DB. |
| `/data-universe` | MIXED (badge "Real, partly illustrative") | REAL: `/v1/data/summary` (live DB counts; new and uncommitted). MOCK / prepared files: `getMeta`, `getUniverse`, `getCoverage` and `getDataQuality` from `dashboard/lib/data/adapters/mock/*` over `dashboard/data/processed/*.json` (the first news sample). The membership swimlane and matrix come from `index-reviews.json`; whether every review row is real is NOT VERIFIED. |
| `/settings` | REAL | Better Auth session and `user` table |

---

## 4. Models shown

All four models are Ridge rankers (alpha 10).
- **Target:** volatility over the next 20 sessions.
- **Validation:** purged expanding walk-forward, step 8.
- **Universe:** the 15 POC companies.
- **Development:** 27 Oct 2021 – 16 Mar 2022 (99 days).
- **Unseen test:** 17 Apr – 22 Jun 2022 (42 days).

Values are read from the DB (`model_runs` and `predictions`) through the API.

| Model (DB run) | Inputs | NDCG@3 dev | NDCG@3 unseen | vs price, unseen (95% CI) | Predictions |
|---|---|---|---|---|---|
| A Price (risk_ranker) | 11 price/volume features | 0.7191 | **0.7431** | — | 2,745 rows, 183 days (to 31 Jul 2022) |
| B Price + sentiment (run 27, news_analysis_layer) | A + 6 Laya tone features | 0.6997 | 0.7015 | NOT VERIFIED here (shown in the app) | 2,115 rows, 141 days |
| C Price + news analysis (run 24) | A + 4 JAIS event features | 0.7032 | 0.7115 | −0.032 [−0.055, −0.010] | 2,115 rows, 141 days |
| D News only (run 25) | Laya + JAIS features only | 0.5963 | 0.431 | −0.31 [−0.35, −0.27] | 2,115 rows, 141 days |
| Random baseline | — | 0.3467 | 0.3467 | — | — |

**Other metrics shown:**
- NDCG@5, @10 and @15, and Rank IC (metric select).
- Large-fall rate by risk group for model A, unseen: red 0.552, yellow 0.467, green 0.095.
- Daily hit charts and head-to-head win counts.

**Explainability page, for every model:**
- Business view.
- "How right was this ranking?"
- Plain-language reasons per top input group.
- An exact additive breakdown (intercept + feature × coefficient).
- Global drivers.
- All-companies table.

For B, C and D the footnote changes to name the news inputs.

**Experiments shown as tables, not models:**
- M0–M6 ablation and the "lighter versions" panel.
- Residual tests: v2 (Laya) and v3 (JAIS).
- v3 result: no test passes Holm correction (smallest corrected p = 0.19); next-day event effect +0.47 [+0.09, +0.88]; R² beyond rank ≈ 0.

---

## 5. Available but not shown

| Kind | Item | Notes |
|---|---|---|
| DB tables, empty | `article_sentiment`, `nlp_models`, `corporate_actions`, `human_labels`, `review_queue` | 0 rows |
| DB tables, not shown | `stock_prices_daily` (129,836 rows, 154 companies, Apr 2021 – Nov 2026); `index_prices_daily` (EGX30, 1,289 days); `index_constituents` (1,099); `company_aliases` (641); `news_article_provenance` (19,347); `article_companies` (21,418) | Only counts appear (on `/data-universe`); the app shows no data beyond the POC window |
| DB column | `companies.sector` | NULL for every row |
| DB views | `v_article_effective_date`, `v_daily_sentiment`, `v_news_article_quality`, `v_news_articles_preprocessed`, `v_price_factor`, `v_qlib_daily` | Not read by the API (`v_daily_sentiment` is empty because `article_sentiment` is empty) |
| News outside the POC | 18,867 articles in the DB, versus the 1,803 POC articles shown in `/news` | The feed covers the POC year only |
| Files not read by the API | `data/processed/models/lambdamart/*`, `models/robust_ranker/*` (incl. `lockbox_predictions.csv`), `nlp/news_residuals_v1/*`, `nlp/evaluation_layer/*` (poc_jais_v1.9, poc_laya_v1), `ranking/model_a_v2_experiment`, `ranking/risk_ranker_final_test`, `ranking/sentiment_comparison_lambdamart`, `ranking/short_horizon_h1_ridge`, `ranking/short_horizon_h2_ridge`, `ranking/volatility_experiment`, `ranking/ranking_dataset.csv`, `poc_features/poc_features_all.csv`, `qlib_csv_poc*` | Found by grepping the API code; a file may be used indirectly. NOT VERIFIED. |
| Experiment | PR #25 combined JAIS E3 + Laya M1 (NDCG@3 0.717 vs 0.743 price-only on the same 42 days) | Code only; its result files are not in this repo |
| API endpoints | All 17 live endpoints are called by the dashboard | — |
| Dashboard functions unused | `searchArticles`, `getArticle`, `getCompany`, `getCompanyTimeseries`, `getOverview`, `getRankings`, `getBacktest`, `getRankMovers`, `getExplainability`, `getShapWaterfall`, `getNlpQuality`, `getWatchSummaries` (and the seeded generator behind them) | No page imports them |
| Component unused | `components/shell/coming-soon.tsx` | No importer |

---

## 6. Data coverage

| Item | Value |
|---|---|
| Companies in DB | 154 (sector NULL) |
| Prices | 129,836 rows, 1 Apr 2021 – 17 Nov 2026 |
| EGX30 index | 1,289 days, 1 Aug 2021 – 18 Nov 2026 |
| Index periods | 11 (EGX100 reviews, Pre_Feb_2022 … Post_Sep_2026) |
| **POC (what the models use)** | 15 companies, prices 1 Apr 2021 – 31 Jul 2022 (4,770 rows), study year 1 Aug 2021 – 31 Jul 2022 |
| POC sectors (hardcoded) | 14 distinct: Fertilizers, Mining, Banking, Tobacco, Aluminium, Telecommunications, Automotive, Investment banking, Pharmaceutical distribution, Real estate (×2), Pharmaceuticals, Petrochemicals, Food (sugar), Electrical equipment |
| News (DB) | 18,867 articles, 1 Aug 2021 – 17 Nov 2026 (Al Mal 11,254 · Amwal Al Ghad 7,595 · Alborsa 18) |
| POC news | 1,803 articles, 2,364 article–company links |
| Sentiment | **Yes**: Laya, in the file `data/processed/nlp/laya/final_article_sentiment.jsonl` (not in the DB) |
| Events | **Yes**: JAIS, `data/interim/llm_events/jais_v1.jsonl`, 1,803 records; 916 approved (PASS) articles; 1,021 approved event–company rows |
| Guardrails | 8 checks; 887 articles held for review (shown on `/nlp-quality`) |

---

## 7. Design

| Item | Current state |
|---|---|
| Colours | Tokens in `dashboard/app/globals.css`. Primary #5E6BFF, hover #4652E0, violet #7A3FE0, light accent #8E97FF. Light: bg #F7F7FB, card #FFFFFF, text #2A2A35. Dark: bg #0E0E14, card #141414, text #FFFFFF. Semantic: positive #167A53, negative #C92B44, warning #975F10 (darkened from the brand values for AA contrast). Chart roles: news #4652E0, price #B86A1C, benchmark #8A8AA0, plus diverging and 5-step sequential ramps. |
| Fonts | DM Sans (UI, tabular numbers); IBM Plex Sans Arabic for Arabic (`--font-arabic`). Both loaded with `next/font`. |
| Dark / light | Dark by default; Dark / Light / System through next-themes (top-bar menu and Settings) |
| Shared components | `components/data/*` (PageHeader, Panel, Provenance badge, Segmented, SegmentedLinks, MetricSelect, Delta, states/skeletons, RouteChip); `components/charts/*`; `components/models/*`; `components/ui/*` (22 shadcn primitives); shell (sidebar, top bar, command palette, footer) |
| Responsiveness | Tailwind breakpoints are used throughout (sm 58, md 15, lg 38, xl 36, 2xl 3 uses). Below `lg` a Sheet menu replaces the sidebar. Earlier in this session, screenshots were taken at 390, 768, 1280 and 1440 px for some pages only; full mobile coverage is NOT VERIFIED. |
| Arabic / RTL | Arabic headlines and company names use `dir="rtl"` with the Arabic font (seen on news, company, NLP-quality and data pages). The interface itself is English only: `<html lang="en">`, no translation library, no RTL layout mode. |
| Real vs illustrative | A `Provenance` badge on each page header and panel: "Real data", "Real, partly illustrative" or "Illustrative — pending backtest" |

---

## 8. Problems

| # | Type | Finding |
|---|---|---|
| 1 | Unfinished / uncommitted | The "finish the app" work (4 models everywhere, new `/v1/data/summary`, v3 residuals, models C and D) is **uncommitted**: 21 changed files and 3 new backend files (`api/data_summary.py`, `evaluation/news_residuals_llm.py`, `models/news_models_daily.py`). Runs 24, 25 and 27 are already loaded in the local DB. |
| 2 | Tests | `npx tsc --noEmit` and eslint on the changed files: pass. `pytest tests/api tests/evaluation`: 74 pass. Full suite (3 files skipped because `optuna` is not installed): 23 fail, 1,163 pass. 22 failures are in `tests/models/test_train_ranker.py` and 1 in `tests/api/test_news_analysis_api.py`. Whether they predate this session's changes is NOT VERIFIED: the comparison run with changes stashed ended in a collection error. |
| 3 | Broken links | None. 147 internal links from 6 hub pages were checked, all < 400. An unknown route gives a 404 page. |
| 4 | Runtime errors | None in the browser console on any page |
| 5 | Dead code | 12 unused data functions and the mock generator (§5); `coming-soon.tsx` unused. The HTTP adapter points 13 paths (`/v1/overview`, `/v1/rankings`, `/v1/backtests`, `/v1/rank-movers`, `/v1/meta`, `/v1/universe`, `/v1/coverage`, `/v1/data-quality`, `/v1/articles`, `/v1/companies`, `/v1/explainability`, `/v1/nlp/quality`, `/v1/watch-summaries`) at endpoints the API **does not have**; setting `DATA_SOURCE=http` would break `/data-universe`. |
| 6 | Mock still visible | Four panels on `/data-universe` read the prepared files from the first news sample (17,981 articles, Aug 2021 – Jul 2024), while the new panels above them read the live DB (18,867 articles, to Nov 2026). The page shows two different article totals (labelled, but not the same). |
| 7 | Stale docs | `dashboard/CLAUDE.md` still says NLP outputs, rankings and metrics are illustrative (data rule 1), the ranker is "LambdaMART / ListNet", events come from "Qwen", and there are "156 securities". The code uses Ridge, JAIS and real results, and the DB has 154 companies. |
| 8 | Inconsistent design | Some panel titles are uppercase eyebrows ("IN SHORT", "THE MODELS", "COMPARE THE PRICE MODEL WITH") and others are sentence case. The three `/news-analysis/*` steps all use the same H1 "News analysis". |
| 9 | Accessibility | **Corrected:** these 9 headings are not empty. They sit inside collapsed `<details>` sections, so the crawler read their text as blank. |
| 10 | Data storage | Watchlists and alerts are stored per browser (localStorage), not per account; they do not follow a user across devices. |
| 11 | Hardcoded data | POC company English names and sectors live in `src/egx_mi/api/companies.py`, not in the DB |
| 12 | Unused dependency | `lightweight-charts` is in `package.json` but no file in `app`, `components` or `lib` imports it. |
| 13 | Repeated code | Each page declares its own `Provenance` constant; the `get*` wrappers in `lib/data/index.ts` repeat one pattern 30+ times. The extent of other duplication was not measured (NOT VERIFIED). |
| 14 | Lint debt | 10 existing ruff `RUF046` warnings in `src/egx_mi/models/news_analysis.py` |
| 15 | Overlapping test window | The unseen test (17 Apr – 22 Jun 2022) overlaps the R5 lockbox (30 May – 20 Jun 2022), whose days were already used in the Laya work. This is a research fact, not a UI bug. |

---

## Changes on branch `chore/dashboard-consistency` (after this report)

- **§3 / §8 #6:** `/data-universe` now reads only the live database (new `GET /v1/data/universe` and `GET /v1/data/news`), so it shows one article total (18,867). The sample-only panels (corpus stats, extraction flags) and the generated EGX30 tier were removed. Membership comes from `index_constituents`: 8 of 11 reviews store fewer members than `index_periods.constituent_count` states (1,099 stored against 1,117), which the page states.
- **§5 / §8 #5:** the mock adapter, its seeded generator, `source.ts`, the 13 dead HTTP paths, the unused data functions and schemas, `coming-soon.tsx` and `scripts/smoke-data.ts` were removed. `/risk-ranking` takes company names from `/v1/poc-companies`. `dashboard/data/processed/` and `scripts/prepare_data.py` remain, but no page reads them.
- **§8 #2:** the 22 `test_train_ranker` failures were caused by `optuna` (a pinned dependency) missing from the venv. They fail the same way on 1a63316 and pass once it is installed. The `test_news_analysis_api` failure came from the deliberate label rename ("Net sentiment" to "Net tone"); its expected strings were updated.
- **§8 #7:** `dashboard/CLAUDE.md` updated (Ridge, JAIS + Laya, real results, 154 companies).
- **§8 #8:** the three `/news-analysis` steps have distinct H1s, and the uppercase panel titles use sentence case.
