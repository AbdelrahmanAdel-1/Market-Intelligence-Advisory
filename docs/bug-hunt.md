# Bug hunt (master task, Part 6)

Branch `feat/app-final`. Method: a fresh reviewer agent did round 1 as a strict QA engineer. I reproduced every bug
it reported with my own commands before fixing it. Each fix followed the same steps: a failing test, the real fix, then
the passing test. I also searched for the same mistake elsewhere. Later rounds are listed under "Rounds".

Status words: **passed** (checked and right), **failed** (bug found; see the bug list), **fixed** (failed, then
fixed and re-tested), **not tested** (with the reason).

## Rounds

| Round | Who | New critical | New major | New minor | Result |
|---|---|---|---|---|---|
| 1 | Fresh reviewer agent (about 2 h, read-only on the app and DB) | 0 | 6 | 7 (+1 security suspicion) | all reproduced; 11 fixed, 2 URGENT left for the team, 1 known limit |
| 2 | ROUND2 | | | | |

## Bugs

Severity follows the reviewer's grading. I checked each one again when I reproduced it.

| # | Severity | What | Reproduced | Cause | Status |
|---|---|---|---|---|---|
| B1 | major, **URGENT** | 107 days where `adjusted_close` stays frozen while the raw close moves: ASCM 54 (15 Jun–20 Jul 2022), PHAR 20, MASR 14, EGAL 6, EAST 5, ETEL 2, PHDC 2, SKPC 2, ISPH 1, SWDY 1. The heatmap, price charts and compare page show wrong "what happened" moves on those days. The ranker prefers `daily_adjusted_return` (risk_ranker.py:115-116), so model inputs may be affected too. | yes (SQL on `poc_stock_prices_daily`) | source data | **not fixed**: data and models must not change in this task. Evidence in `D:/MIA-screenshots/evidence/B1-frozen-adjusted-close.csv` and `B1-README.md`. Team decision. |
| B2 | major | `/news?from=2022-13-01` or `from=2022-02-30` shows the error page | yes | the page checked the format only; the API answered 422; the adapter threw | **fixed**: one `isIsoDate()` (a real calendar day) used by all 4 date readers (news, rankings context, explainability, date controls) |
| B3 | major | On `/companies/SUGR`, Dalil answered "rank of XYZW on 2022-03-10" with SUGR's rank | yes | `plan.py` falls back to the page's company when no company was read; unknown ticker-like words were ignored by design | **fixed**: capital 3–5 letter words that are none of ours, no real EGX company and no known term (NDCG, EGP, ...) are named ("XYZW is not one of the 15 companies in this prototype.") instead of using the page's company. Only where the page's company would be used: elsewhere an unknown word is still never called a company. English, Arabic, the local path and the model path are tested. |
| B4 | major | A ranking question that names companies drops them (Arabic "ما ترتيب COMI يوم 2022-01-10، وSUGR؟" gave a top 5 without COMI); "How many articles about SUGR in March 2022?" gave the general data summary | yes, in fake mode | (a) `templates.ranking` ignored `q.companies`; (b) the fake provider's regex rules read the article question as `available_data`; the real provider was not involved | (a) **fixed**: each named company outside the list gets "COMI is ranked 9 of 15 that day." (b) fake-provider behaviour only, so it is listed and not a product bug; the real-provider check is under "Dalil with the real provider". |
| B5 | major | `/news-analysis/SUGR`: "257 articles on 151 of 183 ranked days" mixes the study year (articles since 1 Aug 2021) with ranked days (from 27 Oct 2021) | yes (API: articles 1 Aug 2021–31 Jul 2022, days from 27 Oct 2021) | wording | **fixed** (wording only, no value changed): "257 articles in the study year. News on 151 of the 183 ranked days (from 27 Oct 2021)." |
| B6 | major, **URGENT** | The Laya tone of articles marked REVIEW is shown and feeds models B/C/D (`sentiment_daily.py:68-75`), while CLAUDE.md rule 3 says REVIEW/REJECT never feed features | yes (code reading) | research pipeline | **not fixed**: changing it would change features and results. Team decision: either the rule applies to JAIS events only (then the wording must say so) or models B/C must be retrained. |
| B7 | minor | English left in Arabic mode: 2 chart captions, event labels in the Rankings news column, industry names on company cards, the company not-found page; chart axis numbers drawn over the bars | yes, each one | missing translations; not-found renders without the request language; SVG text anchors flip in RTL | **fixed**, with tests. One CSS rule keeps every chart drawn left to right. SUGR's Arabic name is missing in the data (`nameAr` null), so "Delta Sugar" shows in Arabic; data is left alone. |
| B8 | minor | `/risk-ranking?date=2022-13-45` said "no prediction for 45 undefined 2022" | yes | same as B2 | **fixed** with B2 |
| B9 | minor | A damaged saved watchlist/alert value (valid JSON, wrong shape) broke /watchlists and /alerts | yes (code path: `JSON.parse` result used unchecked) | no shape check | **fixed**: stored lists and alerts are checked and fall back to the starting lists. Same mistake found elsewhere and fixed: Dalil and the sidebar called `localStorage` unguarded (blocked storage in private mode would throw). |
| B10 | minor | Dalil: "from 1 Aug 2021 to 31 Jul 2022, with 4,770 daily prices" (4,770 includes the Apr–Jul 2021 warm-up) | yes (DB: 3,645 in the study year) | count taken from the whole table | **fixed**: counts the study year (3,645) |
| B11 | minor | Dalil: "top 0" silently became top 5 | yes | 0 read as "not given" | **fixed**: "There is no top 0, so the usual top 5 is shown." (and Arabic) |
| B12 | minor | npm audit: 1 critical (cross-spawn), 2 moderate, through `shadcn` listed in `dependencies` | yes | a CLI in the wrong section | **fixed**: `shadcn` moved to devDependencies, `npm audit fix` (no `--force`): 0 vulnerabilities |
| B13 | minor | `/companies/ZZZZ` and `/news-analysis/ZZZZ` return HTTP 200 with the not-found card | yes | the signed-in layout streams the page inside a Suspense boundary, so the status is sent before the page knows the company is unknown | **not fixed (known limit)**: the page shows the right not-found card in both languages. A 404 would need the check before streaming (for example in `proxy.ts`). |
| S1 | security (suspicion) | PostgreSQL published on 0.0.0.0:5432 | yes (`docker port`) | compose file | **fixed**: bound to 127.0.0.1. Connection strings now use 127.0.0.1 (localhost tried IPv6 first and hung). See "Incident". |

Fake-provider readings the reviewer saw ("what is teh rnak of comi" refused, etc.) come from the test stand-in's regex
rules, not from the product, so they are not counted as bugs.

### Incident during the fixes
Changing the port in `docker-compose.yml` made `scripts/start_app.ps1` (`docker compose up -d`) recreate the
`egx-postgres` container, which stopped the database. The new container first failed to bind the port (the old
binding was still being released). A `docker start egx-postgres` fixed it. All data was present afterwards (4,770
prices, 18,867 articles, 11,205 predictions), because the data lives in the Docker volume. Then every API request took
5 s, because "localhost" tried IPv6 first. Fixed by using 127.0.0.1 in `PG_DSN` and `DATABASE_URL` and in both
`.env.example` files.

## Dalil with the real provider (Gemini Decision 2)

One real run over the 60-question evaluation set, in both languages, with a budget of 200 requests: **19 requests
used**. Questions our server reads itself need no request.

| Path | Language | Set | Correct | Wrong | Clarified (answer expected) | Unavailable |
|---|---|---|---|---|---|---|
| Gemini | Arabic | development | 5 | 0 | 0 | 0 |
| Gemini | Arabic | held out | 1 | 0 | 0 | 0 |
| Gemini | English | development | 9 | 1 | 1 | 0 |
| Gemini | English | held out | 2 | 0 | 0 | 0 |
| Local | Arabic | development | 11 | 0 | 0 | 0 |
| Local | Arabic | held out | 9 | 0 | 0 | 0 |
| Local | English | development | 13 (2 of them the expected clarification) | 0 | 0 | 0 |
| Local | English | held out | 8 | 0 | 0 | 0 |

- Wrong (1): Q39 "Summarise the latest Al Mal article about CIB in English" was refused as not supported. The expected
  answer was the news list. It is a safe refusal, but not the expected answer. The previous run got it right, so this
  is model variance.
- Clarified (1): Q37 "What is Apple's volatility rank?" got "Which company do you mean?"; the expected reply was "not
  in our data". Nothing was invented.
- Overall: 60/60 answered, intent right 98.3%, same answer 58/60, invented numbers 0, unsupported parts answered 0,
  median 0.28 s, slowest 2.6 s.

### Held-out questions: first run and now
- **First run (unseen): 16 of 20 read locally**, 0 wrong. One of them (Q48) was scored right only because the expected
  answer failed the same way (fixed since; see docs/dalil-progress.md).
- **Now: 17 of 20 read locally, 17 right.** The 17th (Q59) was added **after** the held-out set had been seen (the
  time word «دلوقتي»), so **17 is not an unseen result**. The unseen figure is 16.

## Coverage

### Pages (both languages, both themes; Chrome desktop)
| Page | Status | How |
|---|---|---|
| / (Overview) | passed | journeys, i18n, design audit (10 EN / 10 AR) |
| /risk-ranking | fixed (B8, B7) | journeys, evidence, bug-hunt spec |
| /risk-ranking/heatmap | passed | i18n, design audit |
| /model-comparison | passed | models spec, reviewer recomputed NDCG |
| /explainability | fixed (B8 `from`) | journeys, evidence, bug-hunt spec |
| /news-analysis (market) | fixed (B7 captions, axis) | i18n, bug-hunt spec |
| /news-analysis/[ticker] | fixed (B5) | bug-hunt spec; B13 known limit |
| /news | fixed (B2) | bug-hunt spec, reviewer counts 1,803 |
| /nlp-quality | passed | i18n, reviewer PASS 916 / REVIEW 887 |
| /companies | fixed (B7 industry) | i18n, bug-hunt spec |
| /companies/[ticker] | fixed (B7 not-found language) | journeys; B13 known limit |
| /companies/compare | passed | journeys (add/remove saved in URL) |
| /watchlists, /alerts | fixed (B9) | bug-hunt spec |
| /data-universe | fixed (Arabic headers: 2 lines, tooltip) | bug-hunt spec, screenshot |
| /settings | passed | i18n, design audit |
| /sign-in, /sign-up | passed | auth spec, reviewer (rate limit, redirects) |
| not-found, error pages | fixed (company not-found language) | bug-hunt spec |

### Controls
Buttons, links, filters and forms on every page: covered by the Chrome suite (134 tests) and the reviewer's manual
pass, in English and Arabic. Light theme: design audit states, not the whole suite. Status: passed, except the
fixed bugs above.

### API endpoints (25 FastAPI + 2 Next routes)
All 25 FastAPI endpoints: passed the reviewer's input checks (bad dates, unknown models and tickers give 404/422, page
and q limits, body size 413, invalid JSON 400). Numbers were recomputed from the DB for the ranking, explanation,
scorecard, news and Dalil answers. `/api/auth/[...all]`: passed (callback only to our own site, rate limit, foreign
Origin refused). `/api/dalil`: passed (session and Origin checked, server secret required upstream).

### Dalil intents
All 17 intents (16 + company_list) passed in the local evaluation and the real-provider run, with the fixes above (B3,
B4a, B10, B11). Edge cases passed: buy/sell refused, "which is best" not answered, prompt injection gives a fixed
refusal, HTML never echoed, emojis get a fixed reply, 301-character limit, outage message with Retry.

### Journeys
| Journey | Chrome | Firefox | WebKit | iPhone 13 size, Arabic (WebKit) |
|---|---|---|---|---|
| Model and date kept across pages; old addresses | passed | XB | XB | n/a |
| Ranking row → why / compare | passed | XB | XB | n/a |
| Compare add/remove | passed | XB | XB | n/a |
| Guided demo, 6 steps | passed | XB | XB | XB |
| Dalil (21 tests: suggestions, follow-ups, Arabic, outage, full screen, phone) | passed | XB | XB | XB (open, suggestion, typed Arabic question, close) |
| Every main page in Arabic, RTL, no sideways scroll | passed | n/a | n/a | XB |

**WebKit is not a real iPhone.** It is the engine Safari uses, with the iPhone 13 screen size and user agent. Touch
hardware, the real Safari toolbar, iOS fonts and memory limits were not tested.

### Other areas
| Area | Status |
|---|---|
| Recomputing numbers from the DB | passed (reviewer: 40 model-days, explanations, NDCG, news counts, Ramadan session mapping); B1 found |
| Research logic | B6 found (URGENT); point-in-time mapping passed |
| State and URLs, Back/Forward | passed |
| Inputs (dates, long text, odd characters) | fixed (B2, B8); others passed |
| Failures (API down, Dalil outage) | passed (outage tests); destructive DB-failure tests not run on a separate copy (none set up) |
| Security | passed (auth everywhere, no secrets in bundles or git, no off-site redirects); S1 fixed; npm audit 0 |
| Console errors | passed (suites assert no uncaught page errors) |
| Accessibility | passed (design audit axe: 0 critical / 0 major) |
| Setup from the README in a clean copy | SETUP |
| 15-minute random-click test | MONKEY |
| pip-audit | not tested: not installed in .venv, and installing it would change the project environment |
| Default Dalil rate limits | not tested in the browser (the test server raises them); covered by API unit tests |
| Other users' data | by code reading only: watchlists and alerts live in the browser; no endpoint takes a user id |
