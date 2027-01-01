# Master task progress

Prompt: `docs/master-task.md`. Branch: `feat/app-final` (from `feat/dalil-redesign` at 7d8a83d).
Reread both files after any interruption and continue from the first unchecked step.

## Setup
- [x] Prompt saved to docs/master-task.md
- [x] Secrets check of the branch diff and tracked env files (placeholders only)
- [x] feat/dalil-redesign pushed (backup), feat/app-final created

## Part 0: fixes
- [x] 0.1 never drop part of a question: our own cross-check against the 154 companies in the database (tickers and
      full names), unknown model letters, dates written in full; fixed EN/AR sentences; "See the 15 companies" button
      (button-only intent `company_list`); one valid company left -> asks for another; one-company question about an
      outside company never answers about the page company. Tests: tests/assistant/test_never_dropped.py (13).
- [x] 0.2 "15 companies in this prototype": Overview, Companies (+ not-found), Data, Dalil capabilities and unknown-company reply
- [x] 0.3 Gemini privacy line restored in the full notice (EN/AR); e2e asserts both
- [x] 0.4 Dalil cards: bar tracks and the rank-change day pair are left-to-right in both languages; e2e measures an Arabic why card
- [x] 0.5 old option buttons stay visible, disabled, chosen one marked (aria-pressed); e2e
- [x] 0.6 at 1280 px Dalil collapses the sidebar first (viewer setting kept); if the page would still be under 700 px the
      panel covers instead of pushing; launcher gutter dropped while pushing; e2e
- [x] 0.7 flaky report test: PermissionError renaming a freshly written folder on Windows (antivirus/indexer holds a new
      file). Test now points the config at another output_dir instead of renaming; 25/25 passes (was 24/25).

## Part 1: plain language
- [x] 1.1 docs/glossary.md: one app name per idea (EN/AR) with the technical name kept for traceability
- [x] 1.2 page text rewritten: Laya/JAIS/LLM/POC/naive baseline/guardrails/NLP/walk-forward replaced by news tone, news
  events, AI, study year, simple rule, quality checks, trained only on the past; model B "Price + news tone", C "Price + news events"
- [x] 1.3 API provenance notes rewritten (text only, no values); saved research labels (guardrail notes, reasons, jump-rate
  conditions) reworded at display time by lib/plain.ts in the data adapter; stored data untouched; the Data page reads raw
- [x] 1.4 technical names kept in provenance "Sources" ([data-technical]), collapsed "Show the run details" on Quality
  checks, and the Data page
- [x] 1.5 Dalil: model names, glossary, factor names plain; old names still understood (laya, jais, naive baseline, walk forward)
- [x] 1.6 tests: e2e/plain-language.spec.ts (18 pages x 3 models, text + aria-label/title/alt), tests/assistant/test_plain_language.py
- [x] 1.7 checks: pytest 1,588 passed / 3 skipped; ruff, tsc, eslint clean; Playwright 85/85 (after two wording assertions moved to the new names)
## Part 2: natural Dalil
- [x] 2.1 src/egx_mi/assistant/smalltalk.py: 15 kinds (greeting, salam, how are you, thanks, goodbye, who are you, name
  meaning, who made you, are you human, how it works, compliments, laughter, ok, complaints, help) in EN, AR, Egyptian,
  Arabizi, stretched letters and emojis; never sent to Gemini; Arabizi small talk is answered in Arabic
- [x] 2.2 3-4 fixed replies per kind in both languages, never the same twice in a row (the browser sends the last reply id);
  السلام عليكم > وعليكم السلام; honest "digital assistant", Gemini may help understand, no feelings claimed
- [x] 2.3 first name: filled in by the browser from a "{name}" form, at most once per chat; never sent to the API or Gemini
- [x] 2.4 greeting + question: short greeting and the real answer; buy/sell behind small talk is still refused
- [x] 2.5 follow-ups from the last confirmed answer: "why?"/"ليه؟", "and model B?"/"طب والنموذج D؟", "the other one?"/"طب والتاني؟" (asks which model)
- [x] 2.6 unclear: specific question (ranking, company or models), short guide after 2 in a row, rotating, not cached
- [x] 2.7 interface: small-talk bubble fits its text, no icon/chips/sources, max 3 suggestions, 400-600 ms typing pause;
  mascot waves for greetings, happy for thanks and compliments, confused only when unclear
- [x] 2.8 old names still understood (laya, jais, naive baseline, walk forward, sentiment); new names shown
- [x] 2.9 tests: tests/assistant/test_smalltalk.py (40 small-talk messages, 20 EN + 20 AR, 10 greeting + question,
  rotation, name slot, follow-ups, unclear, limits); 3 new e2e tests in dalil.spec.ts
- [x] 2.10 checks: pytest 1,654 passed / 3 skipped; ruff, tsc, eslint clean; Playwright 88/88
## Part 3: evidence links
- [x] 3.1 wide screens (1280 px+): from full screen Dalil shrinks to the side panel (width animates 300 ms) and the page
  opens beside it; already a side panel: stays open; a "Back to full screen" control appears
- [x] 3.2 phones and tablets: Dalil slides down (kept mounted, inert), the page shows in full, a small "Back to
  conversation" / "العودة إلى المحادثة" bar; the page gets bottom padding so the bar covers nothing
- [x] 3.3 same model, date, company: the links carry them; the page scrolls to the exact evidence (company row on
  Rankings, #anchor section, else the page heading), soft 2 s highlight, focus moved to it; missing: said, nothing highlighted
- [x] 3.4 browser Back / phone back restore the size, answer and scroll; messages, typed text, context and loading
  answers are kept (minimising never aborts)
- [x] 3.5 labels say where they go ("Open in Rankings", "Open why here in Explainability"); Ctrl/Cmd-click keeps the
  browser's new tab; news stories open in a new tab; progress shown, repeated clicks ignored
- [x] 3.6 reduced motion respected; Arabic bar and notes in Arabic
- [x] 3.7 tests: e2e/evidence.spec.ts (12): full screen, side panel, company row, why section, Ctrl-click, slow page,
  missing evidence, refresh, phone bar, phone Back, Arabic bar; Back/Forward
- [x] 3.8 checks: pytest 1,654 / 3 skipped; ruff, tsc, eslint clean; Playwright 99/99
## Part 4: English and Arabic (done; every page body translated, see 4.2c)
- [x] 4.1 English / العربية in the top bar, Settings (Language panel) and sign-in / sign-up; a `locale` cookie (1 year,
  no DB change); the same URL re-renders in place (router.refresh), so page, model, date, company, filters, sign-in and
  Dalil's conversation stay; `<html lang dir>` rendered on the server, so no flash; first visit: Arabic if the browser's
  Accept-Language starts with "ar", otherwise English
- [~] 4.2 next-intl 4.17.5; messages/en.json + ar.json (389 keys) plus typed Arabic tables in i18n/data-ar.ts (model
  names, inputs, periods, study labels, industries) and Dalil's own two-language interface table. Translated: shell
  (sidebar, top bar, footer, search, skip link), Settings, sign-in / sign-up / errors, not-found, every page title and
  header, the model switch, date picker + calendar, study chips, provenance badges, loading labels, the guided demo,
  Dalil's interface (chips, calendar, side column, welcome, suggestions), company page header, and the full body of
  Overview and Rankings (top 3, model scores, does news help, heatmap block, headlines, ranking replay, predicted vs
  actual, rankings table, reliability, metric picker, ranking reasons, volatility groups, news tone tags).
  NOT yet translated: the body text of the other pages (about 850 strings by a rough count: data-universe, quality
  checks, company tabs, news insights, explainability, model comparison, compare, watchlists, alerts, charts) and API-supplied notes
  (provenance notes, verdict sentences). In Arabic mode those parts show English.
- [x] 4.2b second pass (part 5 round 3 commit): Model comparison and Explainability bodies fully in Arabic (verdicts,
  likely ranges, baseline, model parts, limits, score chart, risk explanation, business view, "why did the rank
  change?"), API ranking evidence notes (template translator, 510/510 real notes matched) and ranking reasons on the
  Rankings table and company page. The rank-change "In plain words" sentences are rebuilt in the browser from the
  API's numbers by the same rules as src/egx_mi/api/change.py; the English output equals the API's sentences on 55/55
  real responses (models A and B), so both languages make the same claims. Signed numbers and percentages are kept
  left-to-right inside Arabic text (invisible LRI/PDI isolates, as Dalil does); checked by measuring positions.
  Still English in Arabic mode: data-universe, quality checks, company tabs, news insights / market / value, compare,
  watchlists, alerts.
- [x] 4.2c third pass: every remaining page body in Arabic: company tabs, companies list, compare, news insights
  (overview, market, value, company), Articles (feed, filters, finding chips, source names), the volatility heatmap page
  and component, quality checks (decisions, the eight checks, findings by code, held list, tone confidence, by company,
  by month, run details), data universe (data layer, study, membership swimlane and matrix, coverage heatmap, article
  links, records, rules), watchlists, alerts (rule kinds, sentences, hit details), the Watch button, page errors and
  the company not-found page. API texts are translated by exact key or by code (finding codes, guardrail ids, provenance
  notes, research labels), never by machine translation; an unknown API text stays in English rather than being guessed.
  Arabic counts use the right noun form (1 / 2 / 3-10 / 11+) with 0-9 digits. Time-based grids (both heatmaps) run
  left to right in both languages, like the charts.
  Checks: tsc, eslint clean; clean production build; Playwright 127 passed + 1 known flaky (evidence "Dalil slides away",
  passes 4/4 alone); Arabic screenshots of the new pages in D:/MIA-screenshots/p4b/.
- [x] 4.3 Modern Standard Arabic, terms from docs/glossary.md; warnings kept as strong (checked in docs/arabic-review.md)
- [x] 4.4 headlines, excerpts, source names, tickers, emails and technical names untranslated; "Arabic source" label next
  to Arabic headlines in English mode (Articles, Overview, News insights, company pages)
- [x] 4.5 0-9 digits in both languages (test); dates "26 May 2022" / "26 مايو 2022"; same values and rounding (test)
- [x] 4.6 real RTL: lang/dir on <html>, logical properties in the shell, Dalil mirrored to the left, arrows flip
  (global rule), tour arrow keys follow reading direction; logo, play button, charts and the replay timeline are not mirrored
- [x] 4.7 Dalil's chips, side column, welcome and buttons follow the app language; answers follow the message language
- [x] 4.8 tests: e2e/i18n.spec.ts (30): key parity, variable parity, same numbers, 0-9 digits, one term per idea, no
  hardcoded English in fully translated files, first visit (ar / en), switch keeps URL and state and is remembered,
  switch keeps Dalil's conversation, Dalil in Arabic, Settings radio group, no unexpected English in sidebar / top bar /
  header on 13 pages and in Settings, same numbers in the Rankings table, Arabic-source label
- [x] 4.9 back-translation pass: docs/arabic-review.md
- [x] checks: pytest 1,654 / 3 skipped; ruff, tsc, eslint clean; production build OK; Playwright 127/127
## Part 5: design audit (done; details in docs/design-audit.md)
- [x] 5.1 audit script dashboard/scripts/design-audit.mjs: production build, signed in, real data, 877 states (widths
  360-2560, 1366x768, zoom 125/150/200 %, Dalil closed/min/default/max/full, sidebar open/collapsed, EN dark full
  matrix, EN light, AR dark/light, Dalil open). Checks: sideways scroll, hidden under header/footer/Dalil, clipped,
  overlapping, second scrollbar, unequal cards, tap targets, layout shift, console errors, axe WCAG 2.2 AA.
  Screenshots outside git: D:/MIA-screenshots/ (before/, audit/).
- [x] 5.2 round 1 (a9bd1cc): 44 px controls on touch widths, 24 px standalone links, primary buttons darkened to pass
  AA contrast, sidebar width drawn by the server (CLS 0.13-0.68 -> 0), collapsed-sidebar links named, page dimmed
  when Dalil covers it, Chart/Table switch 26 px and translated.
  Found on the way (bugs, fixed): rare wrong-language text / hydration error when English and Arabic visitors load
  pages at the same time (language kept in one shared variable); API "database not reachable" when about a dozen
  page loads happen at once (over PostgreSQL's 100 connections): request connections now capped at 30 (async wait).
- [x] 5.3 rounds 2-4 (4053e11, 4c5c7ce, this commit): final 877 states: 0 critical, 0 major; 9 minor tap-target
  states and 58 in-frame table scrollers (Data page, by design). Screenshots reviewed by eye in both languages.
- [x] 5.4 scores before -> after (lowest page): EN 5.9 -> 9.5, AR 5.8 -> 9.5; every page >= 9.5 in both languages.
  Arabic pages whose body was English before Part 4 are shown capped at 6 "before".
  Open minor: Data page, Arabic review headers wrap to 3-4 lines.
  Also: the glossary test now scans the Arabic written in code (it only read messages/ar.json); it found and we
  fixed off-glossary terms (فحوص الجودة -> فحوصات الجودة, REVIEW -> يحتاج مراجعة). Playwright 128/128.
## Part 6: bug hunt
- Round 1 (fresh reviewer agent): 13 bugs reported (0 critical, 6 major, 7 minor), plus a Postgres port suspicion.
  Every one reproduced with my own commands before fixing (user's rule). Details and statuses: docs/bug-hunt.md.
- URGENT, not fixed (research data/decisions): B1 107 frozen adjusted-close days (evidence in
  D:/MIA-screenshots/evidence/), B6 REVIEW-article Laya tone feeds models B/C/D.
- Fixed with failing-then-passing tests: B2/B8 impossible dates (all 4 date parsers), B3 unknown ticker on a company
  page, B4 named companies in a ranking, B5 coverage wording, B7 English left in Arabic, B9 damaged saved lists (and
  blocked storage in Dalil and the sidebar), B10 study-year price count, B11 "top 0", B12 npm audit (0 left),
  Postgres bound to 127.0.0.1.
- Not fixed: B13 (unknown company page returns 200: the signed-in layout streams before the page decides; the page
  shows the not-found card).
- Clean copy (git clone into D:/MIA-clean, team setup doc): pip and npm installs work; 3 test files failed to import
  `optuna` (not in requirements.txt) -> pinned there (same pin as pyproject); `npm run typecheck` failed before the
  first build (Next's generated types missing) -> now runs `next typegen` first. Clean copy: 1,637 passed, 17 skipped
  (local data files that git does not carry).
- Cross-browser: Firefox 33/34 (1 "page crashed" in a Dalil test). WebKit could not sign in to the production build:
  the session cookie is `__Secure-` and WebKit does not send Secure cookies to http://localhost. Left as is (security
  setting, works over HTTPS); WebKit and the iPhone-size Arabic run use the dev server on the same port instead.
- Incident: the compose change made start_app.ps1 recreate egx-postgres; the first start failed on the port, a manual
  `docker start` fixed it; all data present (counts checked).
- Round 2 (fresh reviewer agent): all 9 round-1 fixes verified; 0 critical, 0 major, 5 minor + 3 wording, all
  reproduced and fixed with tests R2-1..R2-5. Stop rule met after 2 rounds. Random clicks: 15 min, 178 actions, 0 errors.
## Part 7: final check
- [x] pytest 1,671 passed / 3 skipped; CI ruff rules clean; tsc, lint clean; Chrome 141/141, 3 runs on the final build
  141/140/141 (the unstable evidence test: race in the test, fixed, 5/5); Firefox 33/34, WebKit 33/34 (dev server),
  phone Arabic 5/5 (Chromium) and 4/5 (WebKit dev, dev badge over "Finish")
- [x] Dalil local evaluation 24/24 and 17/17 (first unseen run 16); real provider: 25 requests in total
- [x] demo in both languages, Dalil closed (the tour) and open, normal settings: D:/MIA-screenshots/demo/
- [x] research values unchanged (below); README, docs/next-steps.md, docs/master-report.md
- [x] app left running with the normal settings (no environment variables; .env has DALIL_PROVIDER=decision)

## Decisions (for review)
- Part 6: the auth session cookie stays Secure in production builds. Safari (WebKit) therefore cannot sign in to the
  local production build at http://localhost; a Mac demo needs Chrome, Edge or Firefox, or HTTPS.
- Part 6: an unknown capitalised ticker-like word (XYZW) is named as "not one of the 15 companies" only where Dalil
  would otherwise answer about the page's company; elsewhere unknown words are still never called companies.
- Part 6: PostgreSQL now listens on 127.0.0.1 only; connection strings use 127.0.0.1 (not localhost).
- Part 5: tap targets are 44 px on widths up to 1024 px and on any coarse pointer, through one shared CSS rule
  (globals.css) instead of per-component sizes; desktop keeps the compact 32-36 px controls (WCAG 2.5.8 AA needs 24).
- Part 5: when Dalil's panel covers the page (tablets, or a wide panel at 1280 px), the page is dimmed instead of
  reflowed; pushing would leave the page under 700 px.
- Part 5: the API's database connections are capped at 30 for page requests and 10 for Dalil (PostgreSQL allows 100);
  more requests wait up to 20 s for a slot.
- Part 5: design score per page = average over its states of 10 - 3 (any critical) - 1.5 (any major) - 0.5 (any
  minor). Mechanical on purpose, so before and after compare the same way.
- Part 5: the Data page's two big tables keep their own scroll frame (counted as minor by the audit) instead of a
  4,000 px page.
- 0.1: outside companies are recognised by ticker (3-5 letters; word-like tickers such as UNIT or SPIN only in capitals) and
  by full official name. Short forms the database does not hold (e.g. "Fawry") are not recognised; such a question goes to
  the language model and, if its company cannot be matched, gets the "not in our data" reply with the companies button.
- 0.1: "model I" is never flagged (it is usually the pronoun).
- 0.6: the page keeps the side panel beside it when it has at least 700 px (1280 px window + default 440 px panel + collapsed
  sidebar gives about 713 px). The prompt's 720 px would make the default panel cover the page at 1280 px, which conflicts
  with 0.6; 700 keeps both true. A wider panel that leaves less room covers the page instead.

- Part 1: research notes on pages kept their strength ("no evidence of improvement", "early research"); only names changed.
  Saved research payloads are reworded at display, not edited, so no stored value or result changed.

- Part 2: whole-message small talk counts against the button limit (30/min), not the typed-question limit (6/min),
  because it never calls Gemini. The fake-provider test server runs with DALIL_PER_MINUTE=40 so parallel browser tests
  are not throttled; the app's default stays 6.
- Part 2: the user's first name never leaves the browser: the server returns a "{name}" form of greeting replies.

- Part 4: the language is a cookie, not a URL prefix, so every existing link and bookmark keeps working.
- Part 4: `cacheComponents` / `partialPrefetching` were turned off so `<html lang dir>` can follow the cookie on each
  request (otherwise the static shell would flash English). Pages were already per-request; no data changed.
- Part 4: model names, periods and study labels are read through a locale-aware table (lib/models.ts), so every page
  that already used them switched language without call-site changes.
- Part 4: the brand "Market Intelligence & Advisory" stays in Latin letters in Arabic mode (brand rule).
- Part 4: English wording aligned with the glossary while translating: "the baseline" -> "the simple rule" on Model
  comparison, "trained only on the past" in provenance notes. No value changed.
- Part 4: the rank-change summary in Arabic is rebuilt from the structured fields instead of translating the API's English
  sentences, so no sentence is machine-translated; parity with the API rules is checked (55/55).
- Part 4: English wording aligned while translating (no value changed): "session" -> "trading day" in labels and hints
  (filters "Trading day from / to", watchlist columns, alert texts, data rules); "sentiment" -> "news tone";
  "sentiment feature" -> "news-tone input"; company-page note "Laya labels and JAIS events" -> "news tone and news
  events"; page error text no longer names "the FastAPI adapter"; "Fixed by The AI event step" -> "the AI event step".
- Part 4: in Arabic, model names inside quality-check texts are "نموذج النبرة" (tone model) and "نموذج الأحداث" (events
  model) instead of Laya / LLM, following the plain-language rule; the run-details section keeps technical names.
- Part 4: the three starting watchlists show Arabic names until their owner renames them; names people typed are never
  changed.
- Part 4 (superseded by the Part 5 fix): known minor risk: month names in client components are chosen from a module-level language during server
  rendering; two simultaneous requests in different languages could in theory render one date in the other language
  until the browser hydrates. Not observed.

## Blocked / left for the user
- Part 3, not covered: a page that fails to load during evidence navigation. Next.js then falls back to a full page
  load, which resets Dalil's conversation (client state). Dalil shows "The page did not open" after 20 s if the
  navigation never completes, but no browser test simulates a network failure; left for the user to decide whether
  to keep the conversation in sessionStorage.
- Part 4: full translation of the deeper page bodies (about 1,000 strings) and of API-supplied notes is not done; the
  translated surfaces are listed in 4.2. Arabic mode is usable for the shell, the demo path headers, Settings, sign-in
  and Dalil, but mixes English on inner pages.

## Research values unchanged (checked 2027-01-01, Part 7)
- git: no change since 7d8a83d (task start) under src/egx_mi/{models,features,nlp,ingestion,evaluation},
  database/migrations, config, qlib_workflows or data.
- Database: every model run predates the task (latest 2026-12-31 17:48 UTC; task start 2027-01-01 12:30 UTC);
  `predictions` has had 0 row updates (pg_stat_user_tables). Only auth tables (user, account, session) were written
  (throwaway e2e accounts). Prediction fingerprints (md5 over company, day, score, rank), for later comparison:
  A run 5: 62f5b93ad041464c6bc162cc17ad8932 (2,745 rows) · B run 19: d5dc6500e322385705b65c1e294f0e8f (2,115) ·
  C run 24: 804b09f3e837eadca87f88adf9059877 (2,115) · D run 25: c0b694e3d46c77680a11a2a3d4bfcec5 (2,115) ·
  simple rule run 28: 823feaa0ee5e894b25df13081990d333 (2,115).
