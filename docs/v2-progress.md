# Dashboard v2: progress log

Branch `feat/dashboard-v2`, from `feat/naive-baseline`. Read this first to resume after an interruption.

## How to resume

1. `docker start egx-postgres` (or `docker compose up -d db`).
2. API: `PYTHONPATH=src .venv/Scripts/python -m uvicorn --factory egx_mi.api.risk_ranking:create_app --port 8000`
3. Dashboard: `cd dashboard && npm run dev` (port 3100). Local screenshot account: screenshots@local.test.
4. Screenshots go to `D:/mia-v2-screenshots` (outside git).
5. "Why did the rank change?" needs `data/processed/explain/score_parts.json` (gitignored). Build it once with `PYTHONPATH=src .venv/Scripts/python -m egx_mi.models.score_parts` (about a minute; it refuses to write if any rebuilt score differs from the stored one by more than 1e-9).
6. One command for the production app: `.\scripts\start_app.ps1` (stop with `.\scripts\stop_app.ps1`).
7. Browser suite: with the app running, `cd dashboard && npm run test:e2e` (47 tests, about 1.5 minutes).
8. Checks per phase: `npx tsc --noEmit`, `npm run lint`, `npm run build` (stop the dev server first), `PYTHONPATH=src .venv/Scripts/python -m pytest -q -p no:cacheprovider tests/api`.

## Rules kept throughout

- No push, merge, data deletion, DB schema change, retraining or tuning. New endpoints are read-only.
- Never commit: `news_data.zip`, `config/lambdamart_frozen.json`, `config/ranker_frozen.json`, `src/egx_mi/models/robust_ranker.py`, `src/egx_mi/models/train_lambdamart.py`, `tests/models/test_train_lambdamart.py`, `dashboard/scripts/_shots.mjs`. Add files by explicit path only. No Claude attribution in commits.

## Phase status

| Phase | Status | Commit |
|---|---|---|
| 1 Navigation and overview | done | see git log ("feat(v2): phase 1") |
| 2 Ranking replay | done | see git log ("feat(v2): phase 2") |
| 3 Volatility heatmap | done | see git log ("feat(v2): phase 3") |
| 4 Why did the rank change? | done | see git log ("feat(v2): phase 4") |
| 5 Company comparison | done | see git log ("feat(v2): phase 5") |
| 6 Guided demo | done | see git log ("feat(v2): phase 6") |
| 7 Whole-app polish | done | see git log ("feat(v2): phase 7") |
| 8 Final check | done | see git log ("feat(v2): phase 8"); full report in `docs/v2-report.md` |

## Phase 1: what was built

- **API (read-only):** `GET /v1/models` (catalogue: each model's own dates and periods, the 141 shared dates, study window), `GET /v1/models/{model}/history` (every ranking of one model in one response), `GET /v1/market/weekly-volatility` (std of daily returns per company and EGX week), and `?model=` on `GET /v1/risk-ranking/{date}` (any of the four models; default A). Tests: `tests/api/test_models_api.py`.
- **Shared context:** `lib/model-context.ts` resolves `?model`, `?date`, `?company` the same way on every page. A date that is not a prediction day of the selected model snaps to the nearest valid day and the page says so. `components/context/*`: `ModelSwitch` (the one switch, A–D only, baseline never offered), `DatePicker` (only valid days selectable; prev/next step through valid days), `ContextBar` (switch + date + study/model/period/day count), `ModelTag` / `ModelLetter`.
- **Model colours:** A orange, B indigo, C teal, D gold (`--model-a..d` in `globals.css`, light and dark). Validated with the dataviz validator on the adjacent pair list (all checks pass in dark; in light, D is below 3:1 contrast, so the letter and label are always shown next to it).
- **Navigation:** Overview | Rankings | Models (Comparison, Explainability) | News (Insights, Articles, Quality checks) | Companies (All companies, Compare, Watchlists, Alerts) | Data. Settings is in the user menu and the command palette. All old URLs still resolve (same paths).
- **Overview:** context bar; dominant block (selected model's top 3 with "what happened next", biggest rank changes against 5 prediction days earlier, link to the full ranking); "How do the models compare?" (A–D, naive baseline, random on the same 42 unseen days); "Does news help?" (B, C, D minus A with 20-day block-bootstrap ranges, development in a collapsed section); actual weekly volatility heatmap preview; up to 4 headlines from the two weeks before the selected day.

## What moved where (phase 1)

| Old overview content | Now |
|---|---|
| `/?view=news` | redirects to `/#does-news-help` on the new Overview |
| Riskiest company KPI | Overview top 3 |
| Typical daily volatility (peer median) | Rankings, "Details for {day}" |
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

## Phase 2: what was built

- `/risk-ranking` (now titled "Rankings") for all four models through the shared switch. The replay (`components/replay/replay.tsx`) loads every model's history with the page, so playback never waits for the network: play / pause (at the last day it restarts from the first), speed 0.5x to 4x, previous / next, and a slider over the model's own prediction days. The slider track shades development, unseen test and outside-both days, and marks gaps longer than 10 calendar days; crossing a gap shows a note with its length.
- Companies keep their element and slide to their new place (CSS transform; no motion with prefers-reduced-motion).
- "What happened next": predicted rank against the actual rank 20 sessions later, the three biggest misses (3 places or more) highlighted, average miss and top-3 hits. Days whose outcome is not in the data say so.
- "Side by side": the selected model against any other on their shared dates; switching to it from a day the other model lacks moves to the nearest shared day and says so.
- The date, view, compared model and selected company stay in the URL (`?date`, `?view`, `?vs`, `?company`). During playback only the address changes; on pause the server parts (day details) refresh.
- Volatility groups (High / Medium / Low) now use the sequential scale with an icon and word, never green / red (`components/risk-ranking/risk-light.tsx`, used app-wide).
- Day details for any model: reasons, typical daily volatility (moved from the old overview), daily volatility, news context, what happened next; "Why here?" and "Why did the rank change?" links on every row. Reliability table for the selected model.

## What moved where (phase 2)

| Old | Now |
|---|---|
| Per-day table "B/C/D vs the price model" (`components/risk-ranking/compare.tsx`) | Replay "Side by side" (any two models, not only vs A) |
| Date controls on Rankings | the replay's own controls (the context bar hides its date picker on this page) |

## Phase 3: what was built

- `/risk-ranking/heatmap`, a second tab of Rankings (Replay | Heatmap; the tabs keep model, date and company). 15 companies by EGX week, three views (`?heat=`): actual volatility (same for every model), predicted rank and rank error (both follow the model switch). Each view states how its weekly value is computed; a one-line summary gives the main message; the values are also available as a table (collapsed).
- Weekly values (`lib/heatmap.ts`): actual = sample standard deviation of daily returns in the week (API); predicted = the model's average rank over its prediction days that week; error = average |rank - actual rank| over the week's days with a known outcome. Weeks without a value are hatched, never shown as zero; the gap between the test periods stays visible.
- A cell opens Explainability for that company, the selected model and its last prediction day of the week; if the model has no prediction that week, the company page opens instead. The Overview preview follows the same rule and links to the full heatmap.
- One Tab stop for the grid; arrow keys, Home / End and Page Up / Down move between cells; Enter opens. Colours: five quintile bands on the sequential scale (inverted for predicted rank, so rank 1 is the strongest colour).
- Bug fixed: the visually hidden corner header dropped out of the grid and shifted every row by one column.

## Phase 4: what was built

- **Score parts (`src/egx_mi/models/score_parts.py`):** rebuilds the same purged walk-forward fits that produced the stored predictions (same frames, schedules and Ridge alpha; nothing tuned, no new results), and records each fit's intercept, coefficients and training cut-off, plus each day's model inputs. Before writing, it checks every rebuilt score against `predictions.score`: largest difference 2.2e-16 for all four models (A 2,745 rows / 23 fits; B, C, D 2,115 rows / 19 fits each). The rebuilt ranks match the stored ranks on every row.
- **API (read-only):** `GET /v1/models/{model}/change?company=&to=&from=` (default: `to` = the model's latest day, `from` = 5 prediction days earlier). With weights w, intercept b and inputs x of the fits in use on the two days, `s2 - s1 = sum w1 (x2 - x1) + sum (w2 - w1) x2 + (b2 - b1)`, exact. Returns parts per input (price or news), totals per kind, the refit cut-offs, and the rank split: its new score against the others' earlier scores (own effect) against the actual new place (the others' effect). A rule-based summary (no LLM) ends with "These figures describe the model's arithmetic, not real-world causes." Tests: `tests/api/test_change_api.py` (synthetic cases, endpoint errors, and every company and day pair 5 prediction days apart for all four models from the real parts: residual below 1e-12).
- **Explainability:** now uses the shared context bar (model switch, prediction date, study chips); the old page-level switch and date controls are gone. The new section "Why did the rank change?" (`#change`, `components/explainability/rank-change.tsx`) sits after "Why … ranks …". It has a "Compare with" picker (only this model's days before the selected date; an invalid day snaps to the nearest earlier one and says so) and the place before and after with the score change. A waterfall from the earlier score to the later score shows the changed inputs per factor (price factors first, then news), then the new weights and new intercept (striped) when refitted. It also shows "Its own score, or the others?", the plain-words summary, and a collapsed table of every input, weight and part, with the sum check. The ranking rows' "Why did the rank change?" links land on it.
- Units: points = score x 100, as elsewhere on the page.

## Decisions to review (phase 4)

- The coefficients are not stored in the database, so they are recomputed by rerunning the same fits (deterministic Ridge, same data). This is not retraining: the output is checked against the stored scores and refused if it differs. The JSON lives under `data/processed/` (gitignored) and is rebuilt by one command.
- The score change is split with the earlier weights for the input part and the later inputs for the weight part. Other orderings are equally exact; this one reads as "what the inputs did under the old model, then what the refit did".
- "Mainly because of the others" compares the number of places moved by its own score (its new score against the others' earlier scores) with the places moved by the others' changes.
- Known flaky test: `tests/models/test_ranking_report.py::test_lockbox_reads_only_the_configured_execution_directory` failed once in a full run and passed on rerun and alone (unrelated to the dashboard).

## Phase 5: what was built

- `/companies/compare` (Companies > Compare in the navigation and the command palette). 2 or 3 companies in `?companies=AAA,BBB[,CCC]`; unknown or repeated tickers are dropped. The shared context bar (model switch, prediction date, study chips) applies; the companies stay when the model or date changes.
- With fewer than 2 companies: an empty state with suggestions from the selected model's real ranking on that day (top two, first against last; or, for one company, its neighbours and the other end of the ranking).
- "The main differences" first: rule-based sentences (`lib/compare.ts`, no LLM) on the place that day, the average place over the model's days (or the share of days one was above the other), actual weekly volatility, price change over the aligned sessions, news coverage and tone, and the factor that differs most in the model's drivers that day.
- Follow the model switch: place in the volatility ranking over the model's prediction days (gaps stay gaps: lines break where dates jump by more than 10 days, so B, C and D show the gap between their test periods), and what drives the model that day (points per factor, exact). Same for every model: weekly actual volatility, adjusted close indexed to 100, articles per week, average Laya net tone per week (weeks without news are gaps, not neutral). Every chart shares one time axis (the 183 ranked sessions, 27 Oct 2021 to 31 Jul 2022), marks the selected day and has a table view.
- Compared companies have their own colours (`--co-1..3`: violet, magenta, green; validated as a set in light and dark, none used by a model), plus a line style (solid, dashed, dotted) and an end label, so colour is never the only cue.
- "Compare" on every ranking row (with its neighbour in that day's ranking, keeping model and date), in the replay's selected-company footer, and as a button on each company page.
- Data: existing read-only endpoints only (`/v1/models/{model}/history`, `/v1/poc-companies/daily`, `/v1/market/weekly-volatility`, `/v1/risk-ranking/{date}/explanation`).

## Decisions to review (phase 5)

- News coverage and tone are shown per EGX week rather than per session, because daily article counts are too sparse to read; the table view gives the weekly values.
- The company page's own rank chart still shows models A and B only, with red/green bands: to be brought onto the shared model switch in phase 7.

## Phase 6: what was built

- "Start demo" on the Overview header opens a 6-step tour over the real pages (`lib/tour.ts`, `components/tour/guided-tour.tsx`, mounted once in the app layout): 1 the volatility ranking (Rankings, day details), 2 the replay, 3 why did the rank change (Explainability, `#change`), 4 compare the four models (Overview), 5 does news help (Overview), 6 limits and next steps (Models > Comparison).
- Each step opens its page with `?tour=N&date=…`, dims the rest of the page and outlines the block, and shows a card with 1-2 sentences, progress, Back, Next / Finish and Exit. Keys: → next, ← back, Esc exit (ignored while typing or inside a slider, grid, menu or open dialog). A refresh keeps the step; following a link out of the tour ends it. If a block does not load, the card says so and the tour can go on.
- Blocks still streaming in can push the target down, so the tour keeps it aligned for up to 3 seconds unless the user scrolls. Motion respects prefers-reduced-motion.
- New block "Limits and next steps" at the end of Models > Comparison (`components/models/limits.tsx`): every number from the API (study window, unseen and development days, independent windows, shared days, news coverage range, database coverage). The next steps say what would make the result firmer; they are not claims of work done.

## Decisions to review (phase 6)

- Demo date 26 May 2022: among the 141 shared days it is in the unseen period, every model has a prediction and a known outcome for all 15 companies and a prediction 5 days earlier; of those 42 days it is the earliest on which all 15 companies had news in the five sessions up to the day. No model's performance was looked at.
- Demo company ABUK (step 3): the company whose place in model A moved most between 19 and 26 May 2022 (10 to 8; four companies moved 2 places, ties broken alphabetically), so the step has a change to explain.
- The tour uses model A throughout; the model switch on each page still works during the tour.

## Phase 7: what was built

- Wording sweep across every page: "volatility ranking", "volatility rank", "volatility group" and "most volatile" replace the remaining "risk rank / risk level / risk score / riskiest". The sign-in tagline is now "Which stocks were expected to move most, and why."
- Company page follows the model switch: the context bar sits on the Summary and Volatility tabs, the tabs keep model and date, the "Place in model X's ranking" figure and "Why it ranks here" come from the selected model on the selected day, and the Volatility tab draws that model's rank history against what happened next (actual place), with links to the why, the rank change and that day's ranking. The old model-A-only rank chart was removed.
- Models > Comparison names models with the shared labels and letters (`ModelLetter` in each model's colour) instead of separate icons.
- Companies, Watchlists and Alerts follow the shared model switch (watchlists and companies also the date, offering only that model's prediction days). Prices and news stay on every session; the volatility rank comes from the selected model, with no rank on days that model made no prediction, so rank changes and rank alerts only compare consecutive sessions that both have one. Company cards keep the model and date when opened. Checked for A, B, C and D on 26 May 2022: every card and watchlist rank matches the API.
- Watchlists: rank moves are neutral (no green/red). The selected list is kept in this browser, so a refresh reopens it.
- Page titles match the navigation: Articles, Quality checks, News insights.
- Fixes found by the checks: the Arabic company name now aligns with the card, the guardrail filter buttons no longer overflow, the user-menu "Search" item opens the search (it was a disabled hint), the search finds the heatmap page by name, and the footer is pinned only on large screens.
- Outage states: with the API down, every page says "The data service (API) is not running" and gives the start command. With the database down, pages say "The database is not reachable". If the sign-in database is down, sign-in and sign-up show that notice instead of crashing, and signed-in pages send the user there.
- `scripts/start_app.ps1` starts the database container, the API and the production dashboard (logs and process ids in `.run/`); `scripts/stop_app.ps1` stops the API and dashboard only. Both are documented in the root README and `scripts/README.md`.

## Phase 7 checks

- Typecheck, lint (no warnings), production build and API tests (41) pass.
- Broken-link crawl over 22 start pages: 1,246 internal links, none broken.
- End to end in the browser, all passing: sign-up (with the mismatched-password check), sign-out from the user menu and from Settings, protected page sends you to sign-in, wrong password rejected, sign-in, outside redirect blocked, profile save survives a reload, theme switches, search goes to a company and to a page, watchlist create / add / rename / remove / delete with reload, watch button, alert add / pause / delete with reload, Articles search / company / source / dates / tone chips / clear / next page, Companies sort (all four), company tabs keep the model, metric selector.
- Outage runs on separate ports (the running database container was never stopped): API down, API database down, sign-in database down. No page crashed. Screenshots in `D:/mia-v2-screenshots/phase7/outage`.
- Changed pages screenshotted at 1440 dark and light, 390 dark and 768 light: no overflow, no console errors.
- The end-to-end run created one local test account (`e2e-…@local.test`) in the users table. It was left in place, because deleting data is out of scope.

## Decisions to review (phase 7)

- Alerts replay over every session of the year: news rules fire on any session, volatility rules only where the selected model has predictions on two consecutive sessions (for B, C and D, not across the gap between the development and unseen periods).
- The footer stays pinned to the bottom on large screens (as before) but scrolls with the page below 1024 px, to give phones the space.

## Phase 8: what was built

- Browser suite in the repo: `dashboard/playwright.config.ts` and `dashboard/e2e/`, run with `npm run test:e2e` against a running app (`BASE_URL` changes the target). The setup signs in with `E2E_EMAIL` / `E2E_PASSWORD`, or creates a throwaway local account. Tests: `auth.spec.ts` (sign-up, sign-out, sign-in, wrong password, outside redirect), `journeys.spec.ts`, `models.spec.ts` (every model-based feature for A to D), `demo.spec.ts`.
- Fixes found by the final check: the "moved to the nearest day" notice on Rankings disappeared right after loading (the replay re-fetched the page on first render); search now finds the heatmap page before Rankings; the demo addresses no longer get a doubled hash after Back; the last "risk" wording on Explainability and News > Value; the compare drivers table fits 390 px.
- Results, the feature x model table, decisions and known problems: `docs/v2-report.md`.

