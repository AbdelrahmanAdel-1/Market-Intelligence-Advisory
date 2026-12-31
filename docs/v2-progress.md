# Dashboard v2: progress log

Branch `feat/dashboard-v2`, from `feat/naive-baseline`. Read this first to resume after an interruption.

## How to resume

1. `docker start egx-postgres` (or `docker compose up -d db`).
2. API: `PYTHONPATH=src .venv/Scripts/python -m uvicorn --factory egx_mi.api.risk_ranking:create_app --port 8000`
3. Dashboard: `cd dashboard && npm run dev` (port 3100). Local screenshot account: screenshots@local.test.
4. Screenshots go to `D:/mia-v2-screenshots` (outside git).
5. Checks per phase: `npx tsc --noEmit`, `npm run lint`, `npm run build` (stop the dev server first), `PYTHONPATH=src .venv/Scripts/python -m pytest -q -p no:cacheprovider tests/api`.

## Rules kept throughout

- No push, merge, data deletion, DB schema change, retraining or tuning. New endpoints are read-only.
- Never commit: `news_data.zip`, `config/lambdamart_frozen.json`, `config/ranker_frozen.json`, `src/egx_mi/models/robust_ranker.py`, `src/egx_mi/models/train_lambdamart.py`, `tests/models/test_train_lambdamart.py`, `dashboard/scripts/_shots.mjs`. Add files by explicit path only. No Claude attribution in commits.

## Phase status

| Phase | Status | Commit |
|---|---|---|
| 1 Navigation and overview | done | see git log ("feat(v2): phase 1") |
| 2 Ranking replay | not started | |
| 3 Volatility heatmap | not started | |
| 4 Why did the rank change? | not started | |
| 5 Company comparison | not started | |
| 6 Guided demo | not started | |
| 7 Whole-app polish | not started | |
| 8 Final check | not started | |

## Phase 1: what was built

- **API (read-only):** `GET /v1/models` (catalogue: each model's own dates and periods, the 141 shared dates, study window), `GET /v1/models/{model}/history` (every ranking of one model in one response), `GET /v1/market/weekly-volatility` (std of daily returns per company and EGX week), and `?model=` on `GET /v1/risk-ranking/{date}` (any of the four models; default A). Tests: `tests/api/test_models_api.py`.
- **Shared context:** `lib/model-context.ts` resolves `?model`, `?date`, `?company` the same way on every page. A date that is not a prediction day of the selected model snaps to the nearest valid day and the page says so. `components/context/*`: `ModelSwitch` (the one switch, A–D only, baseline never offered), `DatePicker` (only valid days selectable; prev/next step through valid days), `ContextBar` (switch + date + study/model/period/day count), `ModelTag` / `ModelLetter`.
- **Model colours:** A orange, B indigo, C teal, D gold (`--model-a..d` in `globals.css`, light and dark). Validated with the dataviz validator on the adjacent pair list (all checks pass in dark; in light, D is below 3:1 contrast, so the letter and label are always shown next to it).
- **Navigation:** Overview | Rankings | Models (Comparison, Explainability) | News (Insights, Articles, Quality checks) | Companies (All companies, Watchlists, Alerts; Compare added in phase 5) | Data. Settings is in the user menu and the command palette. All old URLs still resolve (same paths).
- **Overview:** context bar; dominant block (selected model's top 3 with "what happened next", biggest rank changes against 5 prediction days earlier, link to the full ranking); "How do the models compare?" (A–D, naive baseline, random on the same 42 unseen days); "Does news help?" (B, C, D minus A with 20-day block-bootstrap ranges, development in a collapsed section); actual weekly volatility heatmap preview; up to 4 headlines from the two weeks before the selected day.

## What moved where (phase 1)

| Old overview content | Now |
|---|---|
| `/?view=news` | redirects to `/#does-news-help` on the new Overview |
| Riskiest company KPI | Overview top 3 |
| Typical daily volatility (peer median) | **to do in phase 2:** Rankings page |
| Large falls in the High risk group; "Did the groups mean anything?" | Rankings, "How reliable is it?" (already there) |
| Ranking score (NDCG@3) | Overview "How do the models compare?" |
| Where the risk is (groups) | Rankings table |
| What changed in a week | Overview "Biggest rank changes" (5 prediction days, any model) |
| What drives the ranking | Explainability, "What drives the model overall" (already there) |
| News view: articles read, negative share, tone chart | News > Insights (already there) |
| News view: news-day risk hint | News > Insights, step 3 "Value beyond prices" (already there) |
| News view: best model, the models | Overview "How do the models compare?" and Models > Comparison |
| News view: latest headlines | Overview "Headlines around this day" (study period) and News > Articles |

## Decisions to review

- `/?view=news` redirects to the "Does news help?" block rather than keeping a separate news overview.
- Default date when none is chosen: the selected model's latest prediction day (A: 31 Jul 2022, outcome not known; B–D: 22 Jun 2022).
- Heatmap colours use quintile steps (each colour holds about a fifth of the cells) so a few extreme weeks do not wash out the rest; the legend gives the range.
- Weekly actual volatility = sample standard deviation of the company's daily adjusted returns in that EGX week (Sun–Thu), at least 3 returns.
