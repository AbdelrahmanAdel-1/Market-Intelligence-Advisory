# Dalil (دليل) v1: plan

Dalil answers questions about the dashboard's own data and results. Gemini only classifies the question into a fixed intent with typed parameters; our code fetches the data and writes every word the user sees from fixed English and Arabic templates.

## Flow

1. Browser → `POST /api/dalil` (Next.js route). It checks the Better Auth session and the question length, then forwards to FastAPI with the server-only header `X-Dalil-Secret` and an opaque user id (for limits only, never sent to Gemini).
2. FastAPI `POST /v1/assistant/ask` (`src/egx_mi/api/assistant.py`). It rejects calls without the right secret, applies the per-user limits and the cache, then:
   - **understand**: either a structured `action` from one of our own buttons (no Gemini call), or the question sent to the provider (Gemini, or the fake provider in tests) with the allowed intents, the allowed companies, models and date range, the page context and the previous validated intent. Gemini returns JSON only, through a strict JSON schema with enums and temperature 0; one request, at most one retry.
   - **validate** (`assistant/schema.py`): pydantic with `extra="forbid"`, enums for intent, model, term and language, ISO dates only. Anything else is "not supported".
   - **resolve** (`assistant/resolve.py`): companies from ticker, English or Arabic name (normalised Arabic); models A to D; dates against the selected model's prediction days. Unclear → clarification buttons; unavailable date → nearest valid dates as buttons. Missing model or date → page context, shown in the answer; no context → ask.
   - **data** (`assistant/data.py`): read-only functions that call the existing endpoint functions (`risk_ranking.day / explanation / scorecard`, `change._change`, `models_api.catalogue / history`, `baseline.baseline`, `companies.company`, `news_analysis.feed`, `data_summary.summary`) with the same read-only connection, so values are identical to the pages.
   - **render** (`assistant/templates.py`): one template per intent and language. Templates take only typed values; a missing required value gives the fixed "not found" message. Number and date formats copy `dashboard/lib/format.ts`.
   - **check**: the response is built only from template strings, values from data functions and links built by our code. Raw Gemini output is never placed in a response.
3. The panel renders the structured answer (text, lists, sources, follow-up buttons) without HTML from the server.

## Intents

ranking, company_rank, why_rank, rank_change, predicted_vs_actual, compare_companies, compare_models, news_help, company_summary, news, available_data, glossary, capabilities, clarification_needed, buy_sell_or_price_prediction, not_supported.

## Security and limits

- Server-only secret `DALIL_API_SECRET`, generated locally into `.env` (API) and `dashboard/.env.local` (Next), both git-ignored. Never in `NEXT_PUBLIC_*`.
- Limits (env-configurable, in memory for v1): question length, requests per minute per user, questions per day per user, and a global daily Gemini budget so the free tier is never exceeded.
- Cache: same question + context + data version → same answer, no new Gemini call.
- Logs: time, intent, status, duration only. No conversations stored.

## Interface

`components/dalil/`: `DalilMascot` (the given SVG, CSS-only states), launcher (bottom-right, above the footer, hidden during the guided demo and while the panel is open), panel (420 px right panel on desktop, full screen on mobile), context chip, progress steps, copy / stop / retry, notice, both languages and themes.

## Gemini

`google-genai==2.33.0`, model `gemini-3.8-flash` (stable; free tier "Free of charge" on the official pricing page, 31 Dec 2026), configurable with `GEMINI_MODEL`. Structured output via `response_mime_type="application/json"` and `response_json_schema`, temperature 0. The first test request worked but took 122 s, so the provider uses a short timeout and one retry. Thinking level: LOW (this model refuses MINIMAL with a 400 error; found in phase 6).
