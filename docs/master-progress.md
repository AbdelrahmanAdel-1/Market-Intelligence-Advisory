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
## Part 3: evidence links
## Part 4: English and Arabic
## Part 5: design audit
## Part 6: bug hunt
## Part 7: final check

## Decisions (for review)
- 0.1: outside companies are recognised by ticker (3-5 letters; word-like tickers such as UNIT or SPIN only in capitals) and
  by full official name. Short forms the database does not hold (e.g. "Fawry") are not recognised; such a question goes to
  the language model and, if its company cannot be matched, gets the "not in our data" reply with the companies button.
- 0.1: "model I" is never flagged (it is usually the pronoun).
- 0.6: the page keeps the side panel beside it when it has at least 700 px (1280 px window + default 440 px panel + collapsed
  sidebar gives about 713 px). The prompt's 720 px would make the default panel cover the page at 1280 px, which conflicts
  with 0.6; 700 keeps both true. A wider panel that leaves less room covers the page instead.

- Part 1: research notes on pages kept their strength ("no evidence of improvement", "early research"); only names changed.
  Saved research payloads are reworded at display, not edited, so no stored value or result changed.

## Blocked / left for the user
