# Dashboard v2: final report

Branch `feat/dashboard-v2` (from `feat/naive-baseline`). Nothing was pushed or merged. No data was deleted, the database schema is unchanged, and no model was retrained or tuned.

## Phase status

| Phase | Status | Commit |
|---|---|---|
| 1 Navigation and overview | done | 146887e |
| 2 Ranking replay | done | 116e052 |
| 3 Volatility heatmap | done | e91dd08 |
| 4 Why did the rank change? | done | e8a834e |
| 5 Company comparison | done | fa8bdaf |
| 6 Guided demo | done | d018cb5 |
| 7 Whole-app polish | done | eae4ce0 |
| 8 Final check | done (one known issue: see "Known problems") | see `git log` ("feat(v2): phase 8") |

## Start the app

```powershell
.\scripts\start_app.ps1             # database container, API on :8000, production dashboard on :3100
.\scripts\start_app.ps1 -SkipBuild  # reuse the last production build
.\scripts\stop_app.ps1              # stop the API and dashboard (the database keeps running)
```

Logs and process ids go to `.run/` (git-ignored). The script was tested from a fresh start: with the API and dashboard stopped, it started both and waited until each answered.

## Feature x model results

Source: the browser suite in `dashboard/e2e` (`npm run test:e2e`), run on the production build. Every cell also had no uncaught page errors. The exact-sum check for "Why did the rank change?" comes from `tests/api/test_change_api.py`.

| Feature | A | B | C | D |
|---|---|---|---|---|
| Overview (context bar, top 3, model comparison, news verdict) | pass | pass | pass | pass |
| Ranking: replay play / pause / next | pass | pass | pass | pass |
| Ranking: "What happened next" view | pass | pass | pass | pass |
| Ranking: side by side with another model (`?vs=`) | pass | pass | pass | pass |
| Heatmap: predicted rank view and cell link | pass | pass | pass | pass |
| Heatmap: rank error view and cell link | pass | pass | pass | pass |
| Heatmap: actual volatility (the same for every model) | pass | pass | pass | pass |
| Why did the rank change (section, parts, wording) | pass | pass | pass | pass |
| Why did the rank change: parts add up exactly (more than 1,000 pairs, residual < 1e-12) | pass | pass | pass | pass |
| Company comparison (summary, rank history) | pass | pass | pass | pass |
| Company page, Volatility tab | pass | pass | pass | pass |
| Companies, Watchlists, Alerts follow the switch | pass | pass | pass | pass |
| Ranks shown equal the API ranks (Companies and Watchlists, 26 May 2022) | pass | pass | pass | pass |
| Invalid date snaps to the nearest valid day, with a notice | n/a (all dates valid) | pass | pass | pass (tested) |
| Guided demo | runs on A by design (fixed date, all models available there); the switch works during the demo | | | |

Models > Comparison shows all four models with the baseline: pass.

## Test results

- Python: full suite **1,257 passed, 3 skipped** (API tests: 41 passed). Ruff was clean on the changed Python files.
- Dashboard: `tsc --noEmit` clean, `eslint` with no warnings, `next build` exit 0 with no warnings.
- Browser suite (`dashboard/e2e`, Playwright): **47 passed**. It covers sign-up / sign-out / sign-in / wrong password / blocked outside redirect, navigation keeping model and date, old addresses, ranking row to rank change and to compare, compare add / remove, search, Articles filters, settings save and theme, watchlists, alerts, the guided demo (all six steps, Back, keys, refresh, Finish, Esc), and every model-based feature for A to D.
- Guided demo on the production build, from a fresh start: two full runs at 1440 px and one at 390 px. All steps passed, the highlight was in view, and there were no errors.
- Route sweep: 22 signed-in routes, dark and light, at 1440, 768 and 390 px (126 screenshots), plus sign-in and sign-up at the three widths. All returned 200, with no page overflow and no console errors. Broken-link crawl: 1,246 internal links, none broken.
- Displayed numbers against the API: the Overview top-3 scores for A to D, the naive baseline and random, and the "Does news help?" differences with their ranges all match. Model A's score also agrees with the mean of its 42 daily scores from a second endpoint.
- Outages, tested on separate ports while the real database container kept running: API down, the API's database down, and the sign-in database down. No page broke; each shows what to start.

## What moved where

- Old overview content: news KPIs, latest headlines and "what changed in a week" now live on Overview, Rankings, Explainability or News > Insights. The table is in `docs/v2-progress.md`, "What moved where (phase 1)". `/?view=news` opens the Overview's "Does news help?" block.
- The per-day "B/C/D vs price" table is now the replay's "Side by side" view, for any two models.
- Explainability's own model and date controls were replaced by the shared context bar.
- The company page's old A/B rank chart with red/green bands was replaced by the selected model's rank history against what happened next.
- Nothing was deleted without a new home.

## Decisions to review

1. Default date when none is chosen: the model's latest prediction day (A: 31 Jul 2022, outcome not yet known; B to D: 22 Jun 2022).
2. Demo date 26 May 2022 and demo company ABUK. The date was chosen for complete data (unseen period, outcomes for all models, news for all 15 companies in the prior 5 sessions), not for performance. ABUK is the company with the largest move in model A from 19 to 26 May 2022.
3. The demo uses model A throughout.
4. The rank-change coefficients are recomputed by rerunning the same deterministic fits. This is not retraining: any mismatch with the stored scores (largest difference 2.2e-16) stops the run. The output goes to git-ignored `data/processed/explain/score_parts.json`.
5. The score change is split with the earlier weights for the input part and the later inputs for the weight part (exact; other orderings are equally exact).
6. Heatmap colours use quintile bands; weekly actual volatility = the standard deviation of daily returns in each EGX week, from at least 3 returns.
7. Compare page: news coverage and tone are weekly, because daily counts are too sparse to read.
8. Alerts: volatility rules fire only between consecutive sessions on which the selected model has predictions (for B to D, not across the gap between the test periods).
9. The footer is pinned on large screens only; on phones and tablets it scrolls with the page.
10. "Risk signal" is kept where it names a JAIS event type, not the ranking.

## Known problems

- **Sign-in and sign-up pages keep a hidden copy of the form.** It is left over from streaming the form in: a `hidden` container at the end of the page, never visible or focusable, so the page has duplicate ids. Users see and use the first form, which works (all auth tests pass), but the HTML is not clean. The cause was not found in the time available; it appears only on these two pages, with Next 16's partial prerendering.
- Google sign-in has not been seen working in this task, so it is not claimed to work.
- Each run of the browser suite creates one or two throwaway accounts (`e2e-<time>@local.test`) in the local users table, unless `E2E_EMAIL` and `E2E_PASSWORD` are set. They were left in place, because deleting data is out of scope.
- `tests/models/test_ranking_report.py::test_lockbox_reads_only_the_configured_execution_directory` failed once in an earlier full run and passed on rerun. It is unrelated to the dashboard and passed in the final run.
- In light mode, model D's gold is below 3:1 contrast against the page, so its letter and label are always shown beside it.
- Full-page screenshots show the pinned footer partway down long pages. This is how full-page capture draws pinned elements, not a layout fault.

## Screenshots

`D:/mia-v2-screenshots/` (outside git): `phase4` … `phase7` per phase, `phase7/outage` for the outage states, `phase8/routes` for every route in both themes at three widths, and `phase8/demo` for the demo steps.
