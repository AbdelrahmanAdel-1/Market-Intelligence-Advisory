# Dalil (دليل): the dashboard's assistant, version 1

Dalil means both "guide" and "evidence". It answers questions about the data and results already in this app, and every answer shows its evidence. It is the controlled semester 1 version: Gemini only reads the question; our code writes every word the user sees.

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
  F -->|typed question| G[Gemini<br/>JSON schema only]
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
| Panel, launcher, context chip, suggestions | `dashboard/components/dalil/` (`dalil.tsx`, `suggestions.ts`, `types.ts`) |
| Mascot | `dashboard/components/dalil/mascot.tsx`, styles in `dashboard/app/globals.css` (`dalil-m-*`) |
| Server route (session check, secret) | `dashboard/app/api/dalil/route.ts` |
| Endpoint, limits, logs | `src/egx_mi/api/assistant.py` |
| Intents and strict schema | `src/egx_mi/assistant/schema.py` |
| Gemini and fake provider | `src/egx_mi/assistant/provider.py` |
| Company, model and date resolution | `src/egx_mi/assistant/resolve.py`, `plan.py` |
| Read-only data functions | `src/egx_mi/assistant/data.py` |
| Templates, formatting, the check | `src/egx_mi/assistant/templates.py`, glossary in `glossary.py` |
| Orchestration, cache | `src/egx_mi/assistant/engine.py` |
| Evaluation with real Gemini | `src/egx_mi/assistant/evaluate.py` |

### What Gemini receives

Only: the question, the list of allowed intents, the valid company tickers and names, the models, the date range, the page context (page, model, date, company) and the previous validated intent. Never user details, answers, results or database rows. One request per question, with at most one retry (server errors only).

Settings: `google-genai` SDK, `response_mime_type="application/json"` with a strict `response_json_schema`, temperature 0, thinking level LOW (this model refuses MINIMAL), 2,048 output tokens, 25 s timeout.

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
- Suggested questions and follow-up buttons send a structured action, so they cost no Gemini request.

## Templates

One template per intent and language: a direct answer, short reasons, sources and 2 supported follow-up buttons. Templates take only typed values from the data functions; a missing required value gives "not found", never a partial sentence. Number formats copy `dashboard/lib/format.ts` (round half up, the real minus sign, % with 1 decimal, points, `±x.x%` daily volatility, `EGP 43.6m`). Arabic answers keep Western digits wrapped in invisible left-to-right marks; dates use Arabic month names.

Fixed messages: not found, not supported, advice, unavailable (exact text in `templates.py`). Notes kept everywhere they apply: historical study Aug 2021 – Jul 2022; "Early research" for B, C and D; the 42-day note for results not yet seen; "no evidence of improvement in this test period" for news; "why" answers explain the model's rank, not the stock's movement.

**The check** runs on every answer before it leaves the server: every number in the text must have come from the formatter (or a fixed sentence), and every link must point to one of our pages. A failure is logged and the user gets "not found".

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
| `DALIL_GEMINI_DAILY_BUDGET` | 400 | Gemini requests per day for the whole app |
| `DALIL_GEMINI_TIMEOUT_S` | 25 | Per request |

- Cache: same question, page context, previous intent and data version → the stored answer, no Gemini call (256 entries, in memory).
- Logs: one line per request with time, intent, status, duration and whether it was cached. No question, answer or user. Nothing is stored in the database.

## Setup

1. `.env` in the project root: `GEMINI_API_KEY`, optionally `GEMINI_MODEL` (default `gemini-3.8-flash`), and `DALIL_API_SECRET` (any random string of 32+ characters).
2. `dashboard/.env.local`: the same `DALIL_API_SECRET`.
3. Start the app as usual (`scripts/start_app.ps1`). Without a key or secret, Dalil shows "Dalil is unavailable right now" and the rest of the dashboard works.
4. Tests use the fake provider (`DALIL_PROVIDER=fake`), never the free Gemini quota: `PYTHONPATH=src python -m pytest tests/assistant` and `npm run test:e2e` in `dashboard/`.
5. Evaluation with real Gemini: `PYTHONPATH=src python -m egx_mi.assistant.evaluate --run <name>`, then `--score <name>`. It resumes where it stopped and spends at most 80 requests per run.

## Known problems

- Gemini 3.8 Flash on the free tier is often slow (several seconds, sometimes 15+) and returns 503 "high demand" at busy times. Dalil then shows the fixed "unavailable" message; suggestions and buttons keep working because they don't use Gemini.
- Limits and cache live in memory in one process. Several API workers would each have their own.
- There is no streaming, so the panel shows one honest "looking up" line instead of step-by-step progress.
- The first-visit bubble overlaps one table column on desktop until it is dismissed (shown once).
- On phones the launcher sits over the bottom-right of the content until the page scrolls, when it steps aside.
- Dalil reads one question at a time with only the previous intent as memory, so long follow-up chains are not understood.

## Ideas for semester 2

- A shared store (Redis or the database) for limits and cache, so several workers agree.
- Streaming progress steps from the server.
- A larger, team-reviewed evaluation set, run in CI against recorded Gemini answers.
- More intents: sector views, the heatmap, portfolio-level questions.
- Feedback buttons on answers to collect misunderstood questions (without storing the conversation).
- A local or self-hosted model for understanding, so no question leaves our servers.
