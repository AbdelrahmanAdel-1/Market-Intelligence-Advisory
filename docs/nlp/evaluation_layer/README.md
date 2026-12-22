# Evaluation & Guardrail Layer

The layer sits between NLP Level 1 and Level 2 (EGX Insight architecture, Fig. 3). It checks every Level-1 output with guardrails G1–G8 and gives each one exactly one decision: **PASS / REVIEW / REJECT**. Only PASS enters Level 2.

It validates and never rewrites a prediction: there is no cross-model correction, and the Feedback Loop is out of scope, so REVIEW is terminal here. Thresholds marked *provisional* are uncalibrated.

- Code: `src/egx_mi/nlp/evaluation_layer/`
- Config: `config/nlp/evaluation_layer.yaml`
- Schemas: `schemas/`
- Tests: `tests/nlp/evaluation_layer/`

## Run

```bash
python -m egx_mi.nlp.evaluation_layer.run --articles articles.jsonl --extractions qwen_events.jsonl \
    [--laya final_article_sentiment.jsonl] [--indirect indirect.jsonl] \
    [--trading-calendar sessions.csv] [--resolver-aliases company_aliases.csv [--resolver-companies companies.csv] | --resolver-from-settings] \
    [--aliases aliases.csv] [--company-master companies.csv] [--labels human_labels.csv] \
    [--decision-cutoff 2026-12-01T14:30:00+02:00] --out reports/run1
```

Outputs:

- `evaluation_reports.{json,csv,xlsx}`, `evaluation_metrics.json`, `evaluation_report.md`
- `level2_input.jsonl` (Direct PASS records)
- `level2_indirect_input.jsonl` (Indirect PASS records)
- `audit_log.jsonl` (secrets redacted; article text omitted)

The layer reads files only; it makes no database writes. `TradingCalendar.from_database` and `CompanyResolver.from_database` run read-only SELECTs.

Exit codes: 0 OK, 1 a report format failed, 2 bad config or input.

## Contracts (`schemas/`)

| Record kind | Built by | Content |
|---|---|---|
| `event_company` (Direct news) | `adapters.build_packets` | one per (article, event, affected company): Qwen event + company + Laya probabilities. 9D vector: D1 polarity, D2 intensity, D3 event type, D4 impact subject, D5 horizon, D6 confidence, D7–D9 Laya probabilities |
| `article_sentiment` | `build_packets` | Laya-only record when no event was extracted |
| `indirect_relevance` (Indirect news) | `adapters.build_indirect_packet` | `relevance_score` 0–5 + `scope` (market/sector/exposure/company/none) from the frozen Phase-4 configuration (`qwen_independent_p7`, `qwen_gemma_review_p7`), with `p7_applied` and `review_triggered` |

Report (`guardrail_evaluation_report.schema.json`, contract v0.2.0) contains:

- per-guardrail status (pass / fail / flag / not_applicable / not_evaluated / logged), errors (code, class E1–E6, severity, correctable, evidence) and flags
- decision with reason type, `vector_9d` (Direct only), `canonical_company_id`, `news_track`, `indirect_output`
- versions, config version and hash

An extraction record may carry `done_reason`, `eval_count` and `num_predict`; `done_reason == "length"` is reported as `model_output_truncated`.

## Guardrails

| | Direct | Indirect | Fails on | Flags |
|---|---|---|---|---|
| G1 schema | mandatory | mandatory | missing or invalid fields, enum/range errors, invalid or truncated model JSON, Laya probabilities, invalid score/scope, unknown architecture, P7 postcondition | – |
| G2 target | mandatory | n/a | company not among the Entity-Layer candidates or master, or unresolved/ambiguous ID (compared as **canonical** IDs via `company_identifiers.py`) | `company_id_not_canonical` |
| G3 evidence | mandatory | n/a | evidence not verbatim in the article (whitespace-normalised), too short | – |
| G4 Laya vs Qwen | flag only | n/a | – | opposite / neutral-vs-directional |
| G5 financial logic | mandatory | optional | **hard** contradiction only (`financial_logic.py` rules FL-01..FL-16: variable + direction + negation, modality, condition, relation, exposure) | soft contradiction, ambiguity, mixed signals, expected not confirmed; Indirect: score–scope consistency |
| G6 confidence | mandatory | n/a | confidence < `min_confidence` (0.5, **provisional**, uncalibrated; raw value kept) | – |
| G7 temporal | mandatory | mandatory | invalid or future `published_at`, after decision cutoff, look-ahead `effective_trade_date`, date-only same-day, effective date on a weekend/holiday, duplicate packet | calendar uncertain or unverifiable, no calendar, date-only publication, same story in another article |
| G8 logging | logged | logged | never | – |

Applicability per record kind is set in `guardrail_applicability`.

- `not_applicable` never blocks.
- A mandatory guardrail that is `not_evaluated` never passes.

Decision order:

1. REJECT `invalid_data`: unrecoverable error (class E5, listed codes, or not correctable).
2. REJECT `unresolved_prediction`: recoverable errors remain after `max_correction_attempts` (2).
3. REVIEW `recoverable_error`.
4. REVIEW `incomplete_evaluation`.
5. PASS.

## Configuration (`config/nlp/evaluation_layer.yaml`)

Any change to the config is a new `config_version`. Keys:

- `active_schema_profile`: Loop holds three Qwen/LLM schema versions; `qwen35_9b_pilot` is active (not yet confirmed by the team)
- `guardrails.*`, `guardrail_applicability`, `indirect_profile`
- `trading_calendar` (`source: none|csv`; sessions from observed market data)
- `upstream_generation` (Direct extraction `num_predict` 4096 / `num_ctx` 8192)
- `decision`, `reporting`
- `provisional_values` lists every value that is not experimentally validated

## Integration

- **Upstream:** Entity Layer canonical `company_ids` (`article_companies`), `published_at` and `effective_trade_date` (`R__views.sql` rule), Qwen events, Laya records, frozen Indirect relevance/scope.
- **Trading calendar:** `TradingCalendar.from_database(conn)` (PostgreSQL `trading_calendar`) or `--trading-calendar` CSV. No library ships an EGX calendar.
- **Company IDs:** `CompanyResolver.from_database(conn)` (`companies`, `company_aliases` with validity dates), a CSV export, or `--resolver-from-settings` (15 PoC companies).
- **Exposure:** `ctx["company_exposures"] = {company_id: {"interest_rate": "net_borrower|net_lender", "fx": "exporter|importer", "commodity": "producer|consumer"}}`. There is no source in the master yet, so FL-08..10 abstain.
- **Level 2:** Direct and Indirect outputs are separate files and must be combined only as separate L2 features (different scales).

## Key decisions

1. The contract is the 9D packet; the Indirect output is a separate record kind. No values are fabricated across tracks.
2. Cutoff: published **before** 14:30 Cairo on a trading day → that session; at/after → next session (same as `R__views.sql`). Date-only publications map to the next session (`date_only_policy`).
3. Missing market data is not a holiday: unverified weekdays and out-of-coverage dates return explicit uncertainty. Historical UTC offsets come from the IANA tz database.
4. Canonical company ID = `companies.company_id` (`EGXCO_<ISIN>`). Ambiguous or unknown identifiers are never guessed.
5. G6 calibration is **deferred** until human labels exist (P08). The threshold stays provisional and is not a measure of accuracy.
6. No Feedback Loop, no automatic threshold, prompt or rule updates.

## Metrics (`metrics.py`)

- **Label-free** (every run): pass/review/reject rates, output validity, evidence grounding, financial-logic violation rate, Laya–Qwen agreement, per-guardrail failure/flag rates, confidence and latency summaries. These are **not accuracy**.
- **Label-based** (only with `human_labels`): company-ID precision, sentiment accuracy, per-class P/R/F1, macro-F1, event-type accuracy, ECE. Each is computed for all packets and for PASS only. Without labels they report `available: false`.

## Tests

```bash
pytest -q tests/nlp/evaluation_layer
```

Fixtures are built in code or in `tmp_path`, with no external files. The tests cover guardrails, decisions, metrics, config, reporting, CLI, the financial-logic rules (synthetic and metamorphic), the trading calendar (including Cairo DST history), company identifiers, and Indirect/mixed news. Synthetic tests check the rules as specified; they do not establish real-world accuracy.
