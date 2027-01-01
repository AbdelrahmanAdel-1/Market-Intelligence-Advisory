# Next steps

Written at the end of the master task (branch `feat/app-final`). First what is left before the demo, then ideas for
semester 2. Evidence for each item is in `docs/bug-hunt.md`, `docs/design-audit.md` and `docs/master-report.md`.

## Before the demo (team decisions first)

1. **Frozen adjusted prices (B1, URGENT).** 107 company-days have an `adjusted_close` that does not move while the raw
   close does (ASCM 54 days from 15 Jun to 20 Jul 2022; PHAR, MASR, EGAL, EAST, ETEL, PHDC, SKPC, ISPH, SWDY fewer).
   The ranker uses the adjusted return, so the inputs of all four models may be affected. Evidence:
   `D:/MIA-screenshots/evidence/B1-frozen-adjusted-close.csv`. Decide: fix the source prices with evidence in
   `db/queries/corrections.sql`, then rebuild features and retrain; or state the limit in the results.
2. **REVIEW tone in features (B6, URGENT).** Laya tone from articles marked REVIEW feeds models B to D, while the
   project rule says only PASS records feed features. Decide which is right, then make the code or the wording match.
   Changing the code means retraining B to D.
3. **Safari.** The session cookie is Secure in production builds, so Safari cannot sign in to the local production
   build at http://localhost. Demo in Chrome, Edge or Firefox, or serve the app over HTTPS.
4. **Unknown company pages return HTTP 200** (they show the right "not found" card). A 404 needs the ticker checked
   before the signed-in layout starts streaming, for example in `dashboard/proxy.ts`.
5. **Dalil's real-provider misses** in the last run: Q37 (an outside company, Apple) asked "Which company?" instead of
   "not in our data"; Q39 (summarise an article) was refused instead of showing the news list. Both were safe. Add the
   two phrasings to the local reader if the team wants them handled without Gemini.
6. **Article counts by month.** "How many articles about SUGR in March 2022?" gets the general data summary from the
   real provider (English and Arabic), which is true but does not answer. Teach the local reader month spans ("in March
   2022") for the news answer, then rerun the evaluation.
7. **SUGR has no Arabic name** in the data (`name_ar` is empty), so "Delta Sugar" shows in Arabic pages and answers.
   Add it through a correction with a source.
8. **Rehearse** the guided demo in both languages, with Dalil closed and open, on the demo machine and browser. Start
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
