# Dalil (دليل): the dashboard's assistant, version 1

Dalil means both "guide" and "evidence". It answers questions about the data and results already in this app, and every answer shows its evidence. It is the controlled semester 1 version: a question is read by our own local reader when it is clear, and by Gemini otherwise; either way our code writes every word the user sees.

## The main rule: no invented answers

- Gemini returns structured JSON only (intent, parameters, language). Its text is never shown, not even as a fallback or an error.
- Our code validates that JSON, reads the data with read-only functions, and fills fixed English and Arabic templates.
- Missing data gives the fixed "not found" message. There are no estimates, guesses or general knowledge.
- News is shown only as the stored headline, date, source, link and a short stored excerpt. No AI summary or translation.
- Every data answer shows what Dalil understood, the model, the date or period, and at least one link to the dashboard page with the same numbers.

## Architecture

```mermaid
flowchart LR
  U[Browser: Dalil panel] -->|POST /api/dalil| N[Next.js route<br/>same origin + session check]
  N -->|X-Dalil-Secret, opaque user id| F[FastAPI /v1/assistant/ask<br/>secret, limits, cache]
  F -->|button action| V
  F -->|typed question| L[Local reader<br/>English / Arabic rules]
  L -->|clear| V
  L -->|not clear| G[Gemini<br/>JSON schema only]
  G -->|intent JSON| V[Validate<br/>strict schema + allowlists]
  V --> R[Resolve<br/>companies, model, date, page context]
  R -->|unclear| C[Clarify with buttons]
  R --> D[Read-only data functions<br/>same handlers as the pages]
  D --> T[Fixed templates EN / AR]
  T --> K[Check<br/>every number from a formatter,<br/>every link one of our pages]
  K --> U
  C --> U
```

| Part | File |
|---|---|
| Panel, launcher, context chips, messages, answer cards, suggestions | `dashboard/components/dalil/` (`dalil.tsx`, `context-chips.tsx`, `messages.tsx`, `visuals.tsx`, `suggestions.ts`, `types.ts`) |
| Mascot | `dashboard/components/dalil/mascot.tsx`, styles in `dashboard/app/globals.css` (`dalil-m-*`) |
| Server route (session check, secret) | `dashboard/app/api/dalil/route.ts` |
| Endpoint, limits, logs | `src/egx_mi/api/assistant.py` |
| Intents and strict schema | `src/egx_mi/assistant/schema.py` |
| Local reader (clear questions, no Gemini), best-company check | `src/egx_mi/assistant/local.py` |
| Gemini and fake provider, quota pause | `src/egx_mi/assistant/provider.py` |
| Company, model and date resolution | `src/egx_mi/assistant/resolve.py`, `plan.py` |
| Read-only data functions | `src/egx_mi/assistant/data.py` |
| Templates, formatting, the check | `src/egx_mi/assistant/templates.py`, glossary in `glossary.py` |
| Orchestration, the three paths, cache, steps | `src/egx_mi/assistant/engine.py` |
| Evaluation (local reader, real Gemini) | `src/egx_mi/assistant/evaluate.py` |

### Three ways a question is understood

Each ends in the same validated reading, then the same plan, data functions, templates and check. The log line says which path was used (`path=button|local|gemini|cache`).

1. **Button**: a suggestion or follow-up button sends a structured action. Nothing is read.
2. **Local reader** (`local.py`): deterministic rules for English and Arabic, including common Egyptian phrasing (ليه، كام، إيه، عايز، هات، اتغير، أنهي، بتساعد، اشتري ولا أبيع). It takes only these intents: ranking, company rank, why, rank change, model comparison, does news help, one company's news, glossary, buy/sell advice. It takes a question only when all of this holds; otherwise the question goes to Gemini:
   - every word is on its allowlist (an unknown company, an unread date or an extra request means Gemini);
   - no negation (not, don't, without, مش، لا، بدون، غير …);
   - exactly one intent (a multi-part question goes to Gemini, which can name the unsupported part; advice together with anything else always goes to Gemini);
   - companies written word for word, at most one for company questions; a model only as its letter ("model B", "النموذج B"); dates only in full (2022-05-26, 26 May 2022, ٢٦ مايو ٢٠٢٢);
   - model and date may come from the page context through the same plan step, which shows them in "What I understood"; the company only from an explicit "this company" / "الشركة دي";
   - planning the reading needs no question back, except two stated facts: "no ranking on that day" (with the nearest days as buttons) and "no earlier day".
3. **Gemini**: everything else, as before.

### What Gemini receives

Only: the question, the list of allowed intents, the valid company tickers and names, the models, the date range, the page context (page, model, date, company) and the previous validated intent. Never user details, answers, results or database rows.

Settings: `google-genai` SDK, `response_mime_type="application/json"` with a strict `response_json_schema`, temperature 0, 2,048 output tokens, 25 s timeout. Thinking level: LOW for `gemini-3.8-flash` (it refuses MINIMAL); for other models the model's default, unless `DALIL_GEMINI_THINKING` sets one.

Requests:
- One request per question. A 503 ("busy") is retried once after a 3 s wait. Timeouts and other errors are not retried.
- A 429 ("quota") is never retried. Gemini is paused for that model until the quota resets: until midnight Pacific time for a daily limit (and when the error doesn't say which), or for the delay the error gives for a per-minute limit. The pause is saved in `.run/dalil-gemini-quota.json`, so a restart doesn't spend requests on a used-up quota. Delete the file to lift it early.
- While Gemini is paused or down, clear questions still work through the local reader, and buttons always work. Other questions get the fixed "unavailable" message with 4 buttons that work without Gemini (the page model's top 5, compare the models, does news help, what Dalil can do).

Models (`GEMINI_MODEL`): `gemini-3.8-flash` (default) and `gemini-3.5-flash-lite`. Google's model pages list both as free of charge on the free tier with structured outputs supported (checked 1 Jan 2027). The docs don't publish their free-tier request limits; see the AI Studio rate-limit page for the project.

Decision model (`DALIL_PROVIDER=decision`, `src/egx_mi/assistant/decision.py`): `gemini-decision-2` (Decisions API, same `GEMINI_API_KEY`). It writes no text: one request scores our fixed options for each field (intent, model, top N, term, period, unsupported part) and gives a yes/no per study company; dates are read by the local reader's date parser. Its free tier is 200 requests a minute and 10,000 a day (AI Studio rate-limit page, checked 1 Jan 2027), and answers take under a second. It cannot pass on a company name outside the study list, so "What is Apple's rank?" gets "Which company do you mean?" rather than "not in our data". Results: `docs/dalil-evaluation.md`.

## Intents

| # | Intent | Answer | Source link |
|---|---|---|---|
| 1 | `ranking` | Top N for a model and date, with group and daily volatility | Risk ranking |
| 2 | `company_rank` | One company's rank, group, daily volatility, actual rank when known | Risk ranking |
| 3 | `why_rank` | Exact factor and measure contributions (Ridge is linear) | Explainability |
| 4 | `rank_change` | Change between two dates, same arithmetic as Explainability | Explainability |
| 5 | `predicted_vs_actual` | Predicted rank vs the actual rank 20 sessions later, or the 42-day note when unseen | Risk ranking |
| 6 | `compare_companies` | 2 or 3 companies side by side | Compare companies |
| 7 | `compare_models` | NDCG@3 for A to D, the naive baseline and random, development and unseen test | Model comparison, Overview |
| 8 | `news_help` | Each news model minus A with its interval; "no evidence of improvement in this test period" | Overview: does news help?, Model comparison |
| 9 | `company_summary` | Rank, group, volatility and news count for one company | Company page, Risk ranking |
| 10 | `news` | Stored headlines for a company or period | News |
| 11 | `available_data` | Dates per model, companies, price rows, article counts | Data universe |
| 12 | `glossary` | A fixed definition of an app term | The page where the term is used |
| 13 | `capabilities` | What Dalil can do | — |
| 14 | `clarification_needed` | Asks with buttons | — |
| 15 | `buy_sell_or_price_prediction` | Fixed advice refusal | — |
| 16 | `not_supported` | Fixed "not supported" message | — |

Rules applied in code:

- Companies are resolved from ticker, English or Arabic name (normalised Arabic, joined و/ف/ب/ل/لل prefixes). Unclear or unknown → buttons; never a guess.
- No model or date in the question → the page context is used and shown in "Understood". No context → ask.
- A date the model has no prediction for → "not available" with the nearest valid dates as buttons. Never switched silently.
- `rank_change` with one date compares with 5 prediction days earlier, shown in the answer.
- A question with an unsupported part: the supported part is answered and the other part named.
- Suggested questions and follow-up buttons send a structured action, so they cost no Gemini request. Clear typed questions cost none either (local reader).

## Templates

One template per intent and language: a direct answer, short reasons, sources and its own follow-up buttons. `with_related` then adds related questions for the same company, model and day (or study-wide ones), up to 4 in all, never one that repeats the question just answered and never two alike. The panel lists them under "Related questions" ("أسئلة ذات صلة") below the latest answer only. Templates take only typed values from the data functions; a missing required value gives "not found", never a partial sentence. Number formats copy `dashboard/lib/format.ts` (round half up, the real minus sign, % with 1 decimal, points, `±x.x%` daily volatility, `EGP 43.6m`). Arabic answers keep Western digits wrapped in invisible left-to-right marks; dates use Arabic month names.

Fixed messages: not found, not supported, advice, unavailable (exact text in `templates.py`). Notes kept everywhere they apply: historical study Aug 2021 – Jul 2022; "Early research" for B, C and D; the 42-day note for results not yet seen; "no evidence of improvement in this test period" for news; "why" answers explain the model's rank, not the stock's movement.

**Answer cards.** Answers that have a picture carry a `visual` block next to the text: ranking, why (factor bars), rank change (rank before and after, factor bars), predicted vs actual (two ranks and a position strip), compare companies (side-by-side cards), compare models (top-3 score bars with the naive baseline and random order marked) and does news help (difference from model A with its 95% range around zero). The block is a structured copy of values already in the answer: every string in it was made by the formatter, and its raw numbers are used only as bar lengths, never shown. The panel only lays it out; each card's numbers are also readable as text.

**Best company.** "Best company" / «أحسن شركة» (and variants) never gets a pick: before any reader runs, a fixed check answers with a question back that explains Dalil ranks by expected volatility, not by what is best to buy, and offers Most volatile, Least volatile and Compare models. "Least volatile" is the ranking read from the bottom (`order: "least"`).

**The check** runs on every answer before it leaves the server: every number in the text and in the card block must have come from the formatter (or a fixed sentence), and every link must point to one of our pages. A failure is logged and the user gets "not found".

## Security and limits

- The browser never talks to FastAPI. The Next.js route checks the origin and the Better Auth session, then forwards with the server-only secret `DALIL_API_SECRET` and an HMAC of the user id. FastAPI compares the secret in constant time; without a configured secret (32+ characters) every call gets 503.
- The question is untrusted. Injection can only produce one of the 16 intents, which then goes through the same validation, so the worst case is a refusal or a wrong (but real and sourced) answer.
- Limits, all set by env variables and kept in memory in one API process (they reset on restart; fine for version 1, not for several workers):

| Variable | Default | Meaning |
|---|---|---|
| `DALIL_MAX_QUESTION_CHARS` | 300 | Question length |
| `DALIL_PER_MINUTE` | 6 | Typed questions per user per minute |
| `DALIL_ACTIONS_PER_MINUTE` | 30 | Button clicks per user per minute |
| `DALIL_PER_DAY` | 60 | Typed questions per user per day |
| `DALIL_GEMINI_DAILY_BUDGET` | 400 | Gemini requests per day for the whole app (counted per request sent; when used up, clear questions and buttons still work) |
| `DALIL_GEMINI_TIMEOUT_S` | 25 | Per request |

- Cache: same question, page context, previous intent, data version and reader (provider and model) → the stored answer, no Gemini call. 256 entries, in memory and saved in `.run/dalil-cache.json` (git-ignored), so it survives API restarts. The file holds hashed keys and our own answers only: no question text, no user. It is emptied when the data version changes or when the assistant code that shapes answers (templates, glossary, plan, local reader, data functions) changes. `DALIL_CACHE_FILE=off` keeps it in memory only.
- Logs: one line per request with time, path, intent, status, duration, whether it was cached and how many Gemini requests were sent. No question, answer or user. Nothing is stored in the database.

## Interface

- Three sizes. Side panel: from 1280 px wide it pushes the page (default 440 px, drag or arrow keys on its edge for 380 to 600 px, remembered); narrower windows get it as an overlay; phones always get it full screen with the text box above the keyboard. Full screen: messages in a centred 820 px column, charts and comparison cards up to 1100 px, and on wide screens a side column with the current context and suggestions. Changing size keeps the conversation, the typed text and the scroll position. Esc leaves full screen first, then closes.
- Page layouts follow the width of the content area, not the window (`main-sm` … `main-2xl` variants in `globals.css`, container queries on `<main>`). With Dalil closed they match the old breakpoints; when the panel pushes the page, pages switch to their narrower layouts instead of squeezing a desktop grid.
- Header: mascot, name, Beta, status, new chat, full screen, close. Chips under it show the real model, day and company and only offer valid choices (the calendar lists prediction days only).
- Dalil is a chat participant: avatar, name and time on the first of consecutive replies; the user's messages on the other side with their picture or initial; a typing bubble with the real current step. Arabic mirrors positions, never the mascot.
- The mascot has 10 states (idle, greeting, listening, thinking, explaining, happy, confused, refusing, sleepy after 2 minutes, unavailable), follows the pointer with its eyes, animates only in the newest message, pauses in hidden tabs and keeps still with reduced motion.
- Refusals, not-found and questions back are calm boxes with alternatives. If one would offer exactly the buttons of the previous Dalil message, the panel offers other fixed questions instead.
- The footnote "Answers come only from this app's data" has an info button with the full notice.

### Placement and progress


- Large screens: the launcher floats bottom-right inside the page's right gutter. The main area and the footer both keep that gutter empty, so it never covers data, controls or the footer. The first-visit bubble is sized to fit the same gutter.
- Phones and tablets: the launcher is a compact 44 px button in the header. The first-visit note sits at the top of the page, in the flow, where it pushes content down instead of covering it.
- A browser test checks 15 pages at 1440 and 390 px, at the top, middle and bottom of each page: no visible data, control or text under the launcher or the bubble, and no sideways overflow.
- Progress: the server streams each step as it really starts (understand via local / Gemini / button, check, read data, check numbers and links, or found in cache). The panel shows those steps and nothing else (reading a typed question shows "Thinking" / "أفكّر" whichever reader takes it, so the panel never names the server or Gemini); before the first one it shows "Sending your question".
- The text box is cleared as soon as a question is sent. Only Stop puts the question back (its message is taken back too); after an outage, Retry sends it again.

## Setup

1. `.env` in the project root: `GEMINI_API_KEY`, optionally `GEMINI_MODEL` (default `gemini-3.8-flash`), and `DALIL_API_SECRET` (any random string of 32+ characters).
2. `dashboard/.env.local`: the same `DALIL_API_SECRET`.
3. Start the app as usual (`scripts/start_app.ps1`). Without a key or secret, Dalil shows "Dalil is unavailable right now" and the rest of the dashboard works.
4. Tests use the fake provider (`DALIL_PROVIDER=fake`), never the free Gemini quota: `PYTHONPATH=src python -m pytest tests/assistant` and `npm run test:e2e` in `dashboard/`.
5. Evaluation: `--local` runs all 60 questions through the local reader only (no Gemini). `--plan` prints the run order and the maximum requests. A real run needs one model and its daily limit: `--run <name> --model <id> --daily-limit <n>`. It asks Arabic and unsupported questions first, stops before the daily limit, at a 429 or when Gemini is down, resumes where it stopped, and refuses to mix two models in one run. Then `--score <name>` and `--report <name>`.
6. `DALIL_PROVIDER=off` runs Dalil without Gemini: clear questions and buttons only.
7. `DALIL_PROVIDER=decision` uses Gemini Decision 2 instead of the generative model (see above).

## Demo questions

Each passed in the real app (typed into the panel, answered with its evidence link), checked 1 Jan 2027. All five are read by the local reader, so they need no Gemini request and work while Gemini is busy or out of quota.

- Which 5 companies does model A expect to be most volatile on 26 May 2022?
- Why is ABUK ranked where it is by model B on 26 May 2022?
- Does adding news improve the rankings?
- ترتيب التجاري الدولي في النموذج C يوم 26 مايو 2022 كام؟
- هل الأخبار بتساعد في الترتيب؟

## Known problems

- Gemini 3.8 Flash on the free tier is often slow (several seconds, sometimes 15+) and returns 503 "high demand" at busy times. Dalil then shows the fixed "unavailable" message with buttons; clear questions, suggestions and buttons keep working because they don't use Gemini.
- The local reader is deliberately narrow: paraphrases with words outside its allowlist (for example "explain the reasons behind", "evidence", "ولا لأ") go to Gemini. That is by design: a wrong local answer is worse than a Gemini request.
- Limits live in memory in one process; the cache and the quota pause are files on one machine. Several API workers would each have their own limits.
- Google's docs don't describe how a 429 says "daily" or "per minute". Dalil reads the error's quota id and retry delay when present, and otherwise assumes a daily limit (the safe reading for the free tier).
- Dalil reads one question at a time with only the previous intent as memory, so long follow-up chains are not understood.

## Ideas for semester 2

- A shared store (Redis or the database) for limits and cache, so several workers agree.
- A larger, team-reviewed evaluation set, run in CI against recorded Gemini answers.
- More intents: sector views, the heatmap, portfolio-level questions.
- Feedback buttons on answers to collect misunderstood questions (without storing the conversation).
- A local or self-hosted model for understanding, so no question leaves our servers.
