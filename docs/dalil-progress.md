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
| 1 Allowed questions | not started | |
| 2 Answers | not started | |
| 3 Security and limits | not started | |
| 4 Mascot | not started | |
| 5 Interface | not started | |
| 6 Testing | not started | |

## Gemini requests spent

| When | Requests | Why |
|---|---|---|
| Phase 0 | 1 | one tiny structured-output test (success; 122 s) |

## Phase 0

- The known problem from the v2 report (a hidden duplicate of the sign-in/sign-up form) was fixed on `feat/dashboard-v2` in its own commit (eae7148): the form is now in the static shell, and only the session check streams.
- `feat/dashboard-v2` checks before branching: Python 1,257 passed; typecheck, lint, build clean; browser suite 47 passed.
- `.env` is git-ignored and was never committed; the API config loads `GEMINI_API_KEY`. `.env.example` lists `GEMINI_API_KEY` and `GEMINI_MODEL` with empty values.
- SDK: `google-genai==2.33.0` (added to the `api` extra and `requirements.txt`).
- Model: `gemini-3.8-flash` (official models page: stable; pricing page: free tier "Free of charge"). The docs give no per-model free-tier rate numbers (limits are per project in AI Studio), so Dalil has its own configurable daily budget.
- Plan: `docs/dalil-plan.md`.
