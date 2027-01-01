# Dalil: progress log

Branch `feat/dalil`, from `feat/dashboard-v2`. Read this first to resume.

## How to resume

1. Start the app: `.\scripts\start_app.ps1` (database, API on :8000, dashboard on :3100).
2. Python checks: `PYTHONPATH=src .venv/Scripts/python -m pytest -q -p no:cacheprovider tests`; dashboard: `npx tsc --noEmit`, `npm run lint`, `npm run build`, `npm run test:e2e`.
3. Secrets: `GEMINI_API_KEY` in `.env` (never print it). `DALIL_API_SECRET` in `.env` and `dashboard/.env.local` (generated, never printed).
4. Gemini requests spent so far are counted in the table below; automated tests use the fake provider.

## Phase status

| Phase | Status | Commit |
|---|---|---|
| 0 Prepare | done | see git log ("dalil: phase 0") |
| 1 Allowed questions | done | see git log ("dalil: phase 1") |
| 2 Answers | done | see git log ("dalil: phase 2") |
| 3 Security and limits | done | see git log ("dalil: phase 3") |
| 4 Mascot | done | see git log ("dalil: phase 4") |
| 5 Interface | done | see git log ("dalil: phase 5") |
| 6 Testing | partial: all tests pass; real-Gemini evaluation 8 of 40 (free quota) | see git log ("dalil: phase 6") |

## Gemini requests spent

| When | Requests | Why |
|---|---|---|
| Phase 0 | 1 | one tiny structured-output test (success; 122 s) |
| Phase 6 debugging | 2 | two direct calls to find the MINIMAL-thinking error (400) |
| Phase 6 evaluation, run "first" | 19 | 8 questions answered; the rest failed with 503 "high demand" (counted, 2 requests each with the retry), then 429 quota exceeded; stopped cleanly |
| **Total** | **22** | |
| Reliability round | 0 | no real Gemini request: tests use a fake SDK client and the fake provider |
| Phase 6 plan | at most 160 | evaluation: at most 80 per run (40 questions x 1 request + at most 1 retry), first run and final run; stops cleanly at the free limit |

## Phase 0

- The known problem from the v2 report (a hidden duplicate of the sign-in/sign-up form) was fixed on `feat/dashboard-v2` in its own commit (eae7148): the form is now in the static shell, and only the session check streams.
- `feat/dashboard-v2` checks before branching: Python 1,257 passed; typecheck, lint, build clean; browser suite 47 passed.
- `.env` is git-ignored and was never committed; the API config loads `GEMINI_API_KEY`. `.env.example` lists `GEMINI_API_KEY` and `GEMINI_MODEL` with empty values.
- SDK: `google-genai==2.33.0` (added to the `api` extra and `requirements.txt`).
- Model: `gemini-3.8-flash` (official models page: stable; pricing page: free tier "Free of charge"). The docs give no per-model free-tier rate numbers (limits are per project in AI Studio), so Dalil has its own configurable daily budget.
- Plan: `docs/dalil-plan.md`.

## Phase 1

- Code: `src/egx_mi/assistant/` with `schema.py` (16 intents, strict pydantic model, JSON schema for Gemini), `glossary.py` (fixed terms), `resolve.py` (tickers, English/Arabic names and aliases, dates), `provider.py` (Gemini and a fake provider), `plan.py` (turns what was understood into a query or a clarifying question with buttons).
- Decisions:
  - The answer language comes from our own check of the question (Arabic letters), never from Gemini.
  - Gemini's company mentions are re-matched in code; a close spelling gives buttons, never a guess. Names written word for word in the question are added by our own scan.
  - "Unsupported part" is a category enum (advice, price prediction, outside the app, code or changes), so no Gemini text can be echoed.
  - No date and no context: ask with "latest day" / "first day" buttons. On a page that shows its default (latest) day, that day is used and shown as page context.
  - Unavailable date: buttons for the nearest day before and after; never a silent switch.
  - Rank change with one date: compared with 5 prediction days earlier (shown in the answer).
- Tests: `tests/assistant/test_understanding.py` (59, no database, no Gemini).

## Phase 2

- Code: `data.py` (typed read-only functions that call the existing API handlers: `day`, `explanation`, `_change`, `scorecard`, `baseline`, `company`, `feed`, `catalogue`, `data_summary`), `templates.py` (one English and one Arabic template per intent, fixed messages, number formatting copied from `dashboard/lib/format.ts`, source links built in code, 2 follow-up buttons), `engine.py` (validate, resolve, read, fill, check).
- Decisions:
  - "Predicted volatility": the models predict a rank, not a number. Answers give the rank and group, and the "Daily volatility" (last 20 sessions) exactly as the Risk ranking table shows it, named as such.
  - "Why" answers use the Explainability numbers only (factor and measure effects in points); the stored English "reason" sentences are not reused, so English and Arabic say the same thing.
  - Rank change uses the same `_change` arithmetic as the Explainability page; the answer ends with "These figures describe the model's arithmetic, not real-world causes."
  - The check step proves each number shown came from a formatter (or a fixed sentence), and that each link points to one of our pages. A failure gives the fixed "not found" message.
  - Arabic: numbers keep the dashboard format (Western digits, real minus sign) inside invisible left-to-right marks; dates use Arabic month names; headlines are shown as stored.
  - Glossary question with no clear term: ask with 6 term buttons.
  - Arabic company names with a joined proclitic (والسويدي, لابن سينا, للتجاري) are matched.
- Tests: `tests/assistant/test_answers.py` with fake data functions (`tests/assistant/fakes.py`): every data intent x 4 models x 2 languages, model-free intents, rounding, missing data, missing template values, refusals, buttons, cache, the check.
- Live check against the real database with the fake provider: 300 questions (25 questions x 4 models x 3 dates); every one answered or correctly asked back (first-day rank change says there is no earlier day).

## Phase 3

- `POST /v1/assistant/ask` (`src/egx_mi/api/assistant.py`), registered in `create_app`. Needs header `X-Dalil-Secret` equal to `DALIL_API_SECRET` (compared in constant time). No secret configured (or shorter than 32 characters): every call gets 503, so the endpoint is never open by accident.
- `dashboard/app/api/dalil/route.ts`: same-origin check, session check (Better Auth), body under 16 KB, then forwards with the secret. The user is an HMAC of the user id (32 characters), never an email or a name. 70 s time limit; the browser's Stop aborts the upstream request.
- Secret generated into `.env` and `dashboard/.env.local` (both git-ignored) without printing it. Variable names added to both `.env.example` files.
- Limits (env, in memory, one API process; reset on restart): question length 300 characters, 6 requests per user per minute, 60 questions per user per day (buttons count per minute only), 400 Gemini requests per day for the app. Breaking a limit gives a fixed message; the Gemini budget gives the fixed "unavailable" message.
- Cache: identical question + page context + previous intent + data version (each model's day count and last day) returns the stored answer without calling Gemini (256 entries, in memory).
- Logs: one line per request, `time dalil intent=... status=... ms=... cached=...`. No question, answer or user. No conversation is stored in the database.
- Tests: `tests/assistant/test_api.py` (secret, strict body, limits, budget, outage, timeout, database down, injection, model text never shown, cache, logs).

## Phase 4

- `dashboard/components/dalil/mascot.tsx` (styles now in `app/globals.css`, see phase 5): `<DalilMascot state size hop />` from the given SVG; the gradient id comes from `useId()`, so every instance has its own.
- States show only their own parts: idle (eyes, pulse, blink every 5 s), thinking (eyes look left and right, bars move like an equalizer), happy (happy eyes, one hop, idle again after 2 s), error (flat line, narrow eyes, tilted 5 degrees, no movement).
- Hop: 0.9 s, squash > 20-unit jump > landing squash > small bounce; the shadow shrinks in the air. A hop plays once when the figure remounts with a new key (a new `hop` number from the parent, or a new happy state); nothing loops. The hop moves a wrapper group, so the error tilt and the hop never fight.
- Hidden tab: animations pause (`useSyncExternalStore` on `document.hidden`). `prefers-reduced-motion`: no movement at all.

## Phase 5

- `dashboard/components/dalil/dalil.tsx` (launcher and panel), `suggestions.ts` (5 per page), `types.ts`; mounted in `app/(app)/layout.tsx` on every signed-in page, in its own Suspense boundary (the dashboard works without it).
- Launcher: bottom-right, 64 px (desktop) / 56 px (mobile), label and tooltip "Open Dalil", focus ring, hidden while the panel is open and during the guided demo, never opens by itself. First visit: one hop per session and a dismissible bubble.
- Not covering the page: on large screens the main area has a right gutter and the launcher sits above the sticky footer; on phones and tablets it steps aside while the page scrolls, and the page and footer end with room for it.
- Panel: 420 px on the right (desktop), full screen on mobile (`100dvh`, input at the bottom with the safe-area inset). Header: mascot, "Dalil | دليل", Beta, clear, close. Empty state with both taglines and 5 suggestions. Editable context chip (model, date, company). Copy, Stop, Retry; the question stays in the box when a request fails. Notice in English and Arabic.
- Suggestions send the structured action they stand for, so they cost no Gemini request. Typed questions go to Gemini.
- Progress: one honest line ("Looking up the answer in our data…") while waiting; no invented steps (the server does not stream stages).
- Keys: Enter sends, Shift+Enter adds a line, Esc closes and focus returns to the launcher. Touch targets 44 px. Screen readers: a polite status line announces "looking up" and each answer; the conversation is a log. Each answer sets its own `dir` and `lang`.
- Mascot styles moved from a CSS module into `app/globals.css` (`dalil-m-*` classes): in this production build (Turbopack) the module's class names compiled to empty strings, so none of its styles applied.
- Arabic text: dates get a right-to-left mark, tickers in a sentence are isolated one by one (rank order reads right to left), and "الـ20"-style number prefixes were reworded.
- Browser check (scratch scripts outside git): 390 and 1440 px, dark and light, reduced motion and full motion; all mascot states verified in the real panel.

## Phase 6

- Python: 1,446 passed, 3 skipped (whole suite); `tests/assistant`: 189 tests (understanding, answers, API). Every intent in both languages, every model where a model applies, with the fake provider only.
- Proven by tests: Gemini text never reaches the user (the provider's raw text is never placed in a response, also on errors and outages); every number shown comes from the formatter (the check); invalid JSON, unknown companies, unavailable dates and missing values are refused or asked back; prompt injection only yields an allowed intent; secret, strict body, limits, Gemini budget, timeout and outage.
- New limit: button clicks have their own per-minute limit (`DALIL_ACTIONS_PER_MINUTE`, 30), so clicking suggestions does not use up the typed-question limit (found by the e2e tests).
- Dashboard: tsc, lint, production build clean; Playwright 54 passed (47 existing including the guided demo, plus 8 in `e2e/dalil.spec.ts`).
- Browser check at 390 and 1440 px, dark and light, English and Arabic, all mascot states, reduced motion (scratch scripts and screenshots outside git).
- Gemini: thinking level MINIMAL is refused by `gemini-3.8-flash` (400), so the provider uses LOW. The model often answered 503 "high demand"; then 429 (quota exceeded) after about 22 requests today, which looks like the free tier's daily limit.
- Evaluation (`src/egx_mi/assistant/evaluate.py`): 40 questions with expected answers computed from our data with no Gemini; resumable runs (`--run`), scoring (`--score`), and `--report`, which also opens every source link in the running dashboard with a signed-in session (an unknown company page counts as invalid) and writes `docs/dalil-evaluation.md`.
- Run "first": 8 of 40 answered, all 8 with the right intent and exactly the expected answer, 0 invented values, 8 of 8 links valid, median 3.0 s, max 17.8 s. Not run yet: questions 9 to 40, including all Arabic and unsupported questions. No "final" run, because there was nothing to fix and no quota left.
- To finish: after the quota resets, `PYTHONPATH=src .venv/Scripts/python -m egx_mi.assistant.evaluate --run first` (resumes at question 9), then `--report first`.
- Docs: `docs/dalil.md`, `docs/dalil-evaluation.md`, `docs/dalil-arabic-review.md` (rendered Arabic answers for every intent plus every Arabic string with file and line).

## Reliability round (after phase 6)

Branch `feat/dalil`. No real Gemini request was sent in this round.

- Local reader first (`src/egx_mi/assistant/local.py`): deterministic English and Arabic (with Egyptian phrasing) for ranking, company rank, why, rank change, model comparison, does news help, one company's news, glossary and buy/sell advice. It takes a question only when every word is known, there is no negation and exactly one intent, and companies, model letters and full dates are written exactly; otherwise Gemini. Same validation, plan, data functions, templates and check as the Gemini path; logs say `path=local|gemini|button|cache`.
- Held-out set: 20 paraphrases (10 English, 10 Arabic) were committed before the reader's rules (commit "20 held-out paraphrased questions, written before the local parser").
- Local-only evaluation (`--local`, `docs/dalil-local-evaluation.md`):
  - development 40: 24 read locally, 24 right, 0 wrong;
  - held out 20, first run: 16 read locally, 0 wrong answers. One of them (Q48, glossary "rank error") was scored right only because the expected answer failed in the same way: the glossary links to `/risk-ranking/heatmap` and `/nlp-quality` were missing from the allowed pages (a phase 2 bug). Fixed for every term, with a test; the scoring now never counts an "unavailable" answer as right.
  - held out 20, final run: 17 read locally, 17 right, 0 wrong. The one change after seeing the held-out set was general: time words such as "دلوقتي" were never added to the known words, so Arabic advice questions with them went to Gemini (Q59). The 3 others still go to Gemini ("explain the reasons behind", "evidence ... sentiment", "ولا لأ").
  - Found by the tests while writing the reader, before any evaluation: a joined "و" hid the advice word in "...وأشتريه؟" (the buy request would have been dropped); fixed by looking for cues in words without their joined prefix.
- Why 8 questions used 19 requests (run "first"): 8 answers at 1 request each; 4 attempts (2 at question 1, 2 at question 9) got 503 twice, a request and its retry each (8 requests); 2 requests sent by my retry loop after the quota was used up (429, not retried); and 1 single request at question 1 that failed without a retry, most likely the 400 that refused MINIMAL thinking (the state file counts requests, not their errors).
- Requests now: 503 is retried once after 3 s; timeouts and other errors are not retried; a 429 is never retried and pauses Gemini for that model until the quota resets (midnight Pacific for a daily limit, the given delay for a per-minute one; daily when the error doesn't say). The pause is saved in `.run/dalil-gemini-quota.json`. The app's daily budget counts requests actually sent and no longer blocks clear questions.
- Cache: saved in `.run/dalil-cache.json` (hashed keys and our answers only), survives restarts, emptied when the data version or the answer-shaping code changes; keyed by reader (provider and model), so fake or other-model answers are never reused.
- Gemini unavailable: clear questions still work; others get the fixed message with 4 buttons that work without Gemini. `DALIL_PROVIDER=off` runs without Gemini.
- Lighter model: `gemini-3.5-flash-lite` (stable; free of charge on the free tier, structured outputs supported, per Google's model page). Selectable with `GEMINI_MODEL`; the default is still `gemini-3.8-flash`. Its thinking level is left to the model's default (the docs name no levels), or `DALIL_GEMINI_THINKING`.
- Interface: large screens keep the launcher and the first-visit bubble inside the right gutter (main and footer both reserve it); phones and tablets have a compact 44 px header button and the first-visit note in the page flow. A browser test checks 15 pages at 1440 and 390 px, top, middle and bottom: nothing visible under the launcher or bubble, and no sideways overflow. The panel shows the server's real steps as they start (streamed NDJSON), not a fixed line. The notice now says clear questions are read on our server and other questions by Google Gemini.
- Real-Gemini run prepared, not run (waiting for the model and its daily limit): `--plan` gives 60 questions, 19 needing Gemini, at most 38 requests; Arabic and unsupported first; one model per run name.
- Checks: Python suite, ruff on changed files, tsc, lint, production build, all 60 Playwright tests (including the guided demo).
