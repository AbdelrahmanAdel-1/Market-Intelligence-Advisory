# Next steps

Written at the end of the master task (branch `feat/app-final`). First the two data issues for semester 2, then what
is left before the demo, then other semester-2 ideas. Evidence for each item is in `docs/bug-hunt.md`,
`docs/design-audit.md` and `docs/master-report.md`.

## Semester 2, first: two data issues

**Rule: decide and write down the correction method for both issues before looking at any new score.** Then apply
it, rebuild, retrain and report the new numbers next to the old ones, whatever they show. Do not try several fixes
and keep the one that scores best.

1. **Frozen adjusted prices (B1).** 107 company-days in the study year have an `adjusted_close` equal to the day
   before while the raw close moved, so `daily_adjusted_return` is 0: ASCM 54 (spread from 21 Feb to 28 Jul 2022),
   PHAR 20, MASR 14, EGAL 6, EAST 5, ETEL 2, PHDC 2, SKPC 2, ISPH 1, SWDY 1. ABUK has none.
   - Evidence: `D:/MIA-screenshots/evidence/B1-frozen-adjusted-close.csv` (every row) and `B1-README.md` next to it,
     from a read-only SELECT on `poc_stock_prices_daily`. `src/egx_mi/models/risk_ranker.py:115-116` takes the
     adjusted return first, so the zeros reach the input features (5/10/20/60-day windows and all-history
     volatility) and the 20-day future-volatility target.
   - Effect on the demo day (ABUK, 26 May 2022): ABUK's own inputs (22 Feb to 26 May) and its 20-day outcome (30 May
     to 26 Jun) have no frozen day. But the ranking is relative across the 15 companies, and 8 peers have frozen days
     in those windows (ASCM 21 in the inputs and 18 in the outcome; PHAR 14 and 1; EAST 3 and 1; MASR 1 and 1; SWDY 0
     and 1; ETEL, PHDC, SKPC in the inputs only). No date in the unseen test (17 Apr to 22 Jun 2022) is free of them,
     because ASCM is frozen throughout; 26 May is among the least affected dates. So the demo keeps ABUK on 26 May
     and says this limit out loud.
   - Method to decide: reload `adjusted_close` for these days from the source, or recompute it from the close and
     corporate actions, with each change recorded in `db/queries/corrections.sql`.
2. **REVIEW tone in features (B6).** The Laya tone of articles marked REVIEW feeds models B to D
   (`src/egx_mi/models/sentiment_daily.py:68-75`), while the project rule says only PASS records feed features.
   - Evidence: `docs/bug-hunt.md` (B6), by code reading; the reviewer labels are PASS 916 and REVIEW 887.
   - Method to decide: either the rule covers JAIS events only (then the wording changes and nothing is retrained), or
     REVIEW tone is removed and models B to D are retrained.

## Before the demo

1. **Safari.** The session cookie is Secure in production builds, so Safari cannot sign in to the local production
   build at http://localhost. Demo in Chrome, Edge or Firefox, or serve the app over HTTPS.
2. **Unknown company pages return HTTP 200** (they show the right "not found" card). A 404 needs the ticker checked
   before the signed-in layout starts streaming, for example in `dashboard/proxy.ts`.
3. **Dalil's real-provider miss** in the last run: Q39 (summarise an article) was refused instead of showing the news
   list. It was safe. Add the phrasing to the local reader if the team wants it handled without Gemini. (Q37, Apple,
   is now answered before any reading: well-known companies outside Egypt get "not listed on the Egyptian Exchange;
   this prototype studies 15 EGX companies", from a fixed list in `resolve.py`.)
4. **Article counts by month.** "How many articles about SUGR in March 2022?" gets the general data summary from the
   real provider (English and Arabic), which is true but does not answer. Teach the local reader month spans ("in March
   2022") for the news answer, then rerun the evaluation.
5. **SUGR has no Arabic name** in the data (`name_ar` is empty), so "Delta Sugar" shows in Arabic pages and answers.
   Add it through a correction with a source.
6. **Rehearse** the guided demo in both languages, with Dalil closed and open, on the demo machine and browser. Start
   the app with the real provider (no environment variables) and check that the Gemini key and the daily budget are
   set.

## Semester 2 ideas

- **A longer test on later years.** The unseen test has 42 days, only about two independent 20-day windows. Run the
  same frozen models on Aug 2022 onwards (the database has prices to Nov 2026 and news to Nov 2026) to see whether the
  news models hold up.
- **More companies.** Move from the 15 POC companies to the EGX30/EGX100 members as of each rebalance date, with the
  point-in-time universe that the data layer already stores.
- **Daily updates.** Load new prices and articles each trading day, run Laya and the event step, apply the guardrails,
  and add the next day's ranking (the `pipeline/daily.py` stub).
- **Saved chat history.** Dalil keeps a conversation only in the browser tab now. Store conversations per user in
  PostgreSQL (a new Flyway migration), with a way to delete them.
- Human review of the REVIEW queue, so more articles can become PASS, and a measured agreement rate between reviewers.
- Server-side watchlists and alerts (now in the browser only), so they follow the user between devices.
- Real-device testing on an iPhone and an Android phone (only Playwright's WebKit and Chromium phone screens were
  tested), and a screen-reader pass in Arabic.
