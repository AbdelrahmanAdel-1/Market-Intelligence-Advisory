# Evaluation & Guardrail Layer (v0.3, unified Direct + Indirect)

The layer sits between NLP Level 1 and NLP Level 2. Both news origins go through the same Level-1 models, the
same Record Integration, the same guardrails G1–G8, the same decision engine and the same report:

```
Direct news   : Entity Layer ─────────────────────────────────┐
                                                               ├─► NLP L1 (Laya + LLM) ─► Record Integration ─► Evaluation (G1–G8, decision, report) ─► NLP L2
Indirect news : Qwen relevance_score + scope (upstream) ──────┘
```

Every evaluation unit gets exactly one decision: **PASS / REVIEW / REJECT**. Only PASS enters Level 2. The layer
validates and never rewrites a prediction. There is no cross-model correction, and the Feedback Loop is out of
scope, so REVIEW is terminal here. Values marked *provisional* are uncalibrated.

The v0.2 separate Indirect track (`indirect_relevance` records sent straight to Level 2) is **obsolete** and was removed.

- Code: `src/egx_mi/nlp/evaluation_layer/`
- Config: `config/nlp/evaluation_layer.yaml`
- Schemas: `schemas/` (contract `evaluation-layer-contract-v0.3.0`)
- Tests: `tests/nlp/evaluation_layer/`

## Run

```bash
python -m egx_mi.nlp.evaluation_layer.run --articles articles.jsonl --extractions llm_events.jsonl \
    [--laya final_article_sentiment.jsonl] [--indirect-upstream qwen_relevance_scope.jsonl] [--default-news-origin direct] \
    [--trading-calendar sessions.csv] [--resolver-aliases company_aliases.csv [--resolver-companies companies.csv] | --resolver-from-settings] \
    [--aliases aliases.csv] [--company-master companies.csv] [--labels human_labels.csv] \
    [--decision-cutoff 2026-12-01T14:30:00+02:00] --out reports/run1
```

`news_origin` is set deterministically by Record Integration, in this order:

1. the article's own `news_origin` field;
2. `indirect` if the article is in `--indirect-upstream`;
3. otherwise `--default-news-origin` (default `direct`).

The LLM never sets it. A `news_type` or `news_origin` written by the model is ignored and flagged.

Outputs:

- `evaluation_reports.{json,csv,xlsx}`, `evaluation_metrics.json`, `evaluation_report.md`
- **one** `level2_input.jsonl` holding Direct and Indirect PASS records. Each record carries `news_origin`, `target_type`, company or `financial_scope`, `upstream`, the event and `vector_9d`.
- `audit_log.jsonl` (secrets redacted; article text omitted)

The layer reads files only and makes no database writes. `TradingCalendar.from_database` and `CompanyResolver.from_database` run read-only SELECTs.

Exit codes: 0 OK, 1 a report format failed, 2 bad config or input.

## Data structures

| Structure | Owner | Content |
|---|---|---|
| Raw LLM output | LLM | `{"events": [...]}`, the sole top-level field (Loop "Expected Output from the LLM"); empty list allowed |
| Raw Laya output | Laya | `final_article_sentiment` record (`docs/nlp/laya/output_schema.md`) |
| Normalized LLM output | Python (`adapters.normalized_record`) | adds `article_id`, `news_type` (= news origin) and, for Direct, `impact_scope: firm_level` |
| Integrated record (`PredictionPacket`) | Record Integration (`adapters.build_packets`) | one unit per (article, origin, event, company) = `event_company`; per (article, origin, event) for an Indirect event without companies = `event_scope`; Laya-only `article_sentiment`. Keeps raw event, normalized event, Laya record, `news_origin`, `upstream` (relevance_score, scope, provenance) and versions |
| Evaluation output | `GuardrailEvaluationReport` | per-guardrail status, errors, flags, `skipped_checks`, diagnostics, decision and reason, 9D vector, target, versions, config hash |
| Level-2 input | `run.py` | PASS reports only, one file for both origins |

`indirect` is never used as a company ID, name, ticker or alias. Scope-level packets have `company_id: null`
and target `scope:<scope>`.

## Guardrails and applicability

| | Direct | Indirect | Fails on | Flags / never blocks |
|---|---|---|---|---|
| G1 schema | active | active | official contract: required fields, enums (event_type, event_status, time_horizon, polarity), confidence and intensity in [0,1], neutral ⇔ 0.0, duplicate events/companies, invalid or truncated JSON, article_id mismatch, missing/invalid `news_origin`, Indirect upstream score/scope; Laya probabilities, sum (±1e-3), argmax, aggregation results, selected method, chunk_count, vote counts, `methods_agree` | extra top-level fields, model-supplied metadata ignored |
| G2 company/entity grounding | canonical `EGXCO_<ISIN>` format, resolution (unknown/ambiguous never guessed), Entity-Layer candidates, Company Master, name in article | a supplied company ID is validated the same way; company-independent events (no ID): all company checks `not_applicable`, G2 never blocks and never passes | invalid/unresolved/non-canonical ID, not a candidate, not mentioned | informational: upstream scope `none` or `company` without an ID |
| G3 evidence | active | active | levels `exact` / `normalized` pass; `loose`, `segmented`, `approximate` → `evidence_not_verbatim`; `not_found` → `evidence_not_in_article`; `cannot_evaluate` → not evaluated | non-exact pass level, headline evidence |
| G4 independent signals | where comparable | aggregation diagnostics only | – | Laya methods disagree; LLM vs Laya opposite / neutral-vs-directional (single-direction articles only; mixed = not comparable) |
| G5 financial logic | **disabled** | **disabled** | not executed (`status: deferred`, `affects_decision: false`) | – |
| G6 confidence | active | active | LLM confidence < 0.5 (**provisional**, uncalibrated, P08 deferred) | Laya diagnostics informational |
| G7 temporal & duplicates | active | active | invalid/future `published_at`, after cutoff, look-ahead or non-session `effective_trade_date`, duplicate unit | calendar uncertain, no calendar, same story in another article, article processed in both origins |
| G8 audit | logged | logged | never | – |

Statuses: `pass`, `fail`, `flag`, `not_applicable`, `not_evaluated`, `disabled`, `logged`. `not_applicable` and
`disabled` never block and are never counted as passes. A mandatory guardrail that is `not_evaluated` never passes.

Decision order (per evaluation unit, so one bad event never invalidates another):

1. REJECT `invalid_data`: unrecoverable error (class E5, listed codes, or not correctable).
2. REJECT `unresolved_prediction`: recoverable errors remain after `max_correction_attempts` (2).
3. REVIEW `recoverable_error`.
4. REVIEW `incomplete_evaluation`.
5. PASS.

G4 disagreements never reject or review. A missing company never reviews company-independent Indirect news.
High confidence never overrides another failure.

## Laya diagnostics (`reliability.py`)

One shared implementation, used by G1, G4, G6, metrics and reports:

- max probability, top-2 margin
- entropy (nats), normalized entropy (/ln 3)
- Jensen–Shannon divergence (base 2, [0,1]) between aggregation methods
- recomputed `methods_agree`

They are reliability diagnostics, not accuracy, and no threshold is applied to them. `majority_vote` probabilities
are vote shares (tie-break neutral > negative > positive), so JSD against them is only indicative.

## Configuration (`config/nlp/evaluation_layer.yaml`, `v0.3.0-provisional`)

- `active_schema_profile: llm_poc_numeric`, the official Loop LLM contract. `qwen35_9b_pilot` is kept only to replay older outputs.
- `news_origins`, `indirect_upstream` (scores 0–5, scopes)
- `guardrails.*`: G2 `scope_grounding` (disabled, deferred: not an approved requirement), G3 `pass_levels` / `approx_min_coverage`, G5 disabled
- `guardrail_applicability` per record kind
- `trading_calendar`
- `upstream_generation`: Direct extraction `num_predict` 4096 / `num_ctx` 8192 (P06). The short Indirect relevance/scope classification keeps `num_predict` 24 / `num_ctx` 4096.
- `decision`, `reporting`
- `provisional_values`: every value that is not experimentally validated

Config validation forbids enabling G5 while its status is `deferred`.

### Simulation testing mechanism (generic; no simulation profile in this repository)

Since v0.5 the official config defines **no** simulation profile. A controlled test harness (outside this repository)
supplies its own schema profile with `testing_only: true` as a `load_config` override, together with
`simulation_testing.enabled: true`. The repository keeps only the generic mechanism:

- `normalized_input: true` profiles validate the normalized record `{article_id, news_type, events[...]}` (with
  `impact_scope` inside each event, validated and never reassigned). `origin_values` gives origin-specific allowed
  values (`require_empty_companies` -> `companies_not_allowed_for_origin`); `news_type` must equal the Record
  Integration origin (`news_type_origin_mismatch`).
- A `testing_only` profile is refused unless `simulation_testing.enabled: true` is passed as an override (default `false`).
  Enabling simulation alone does not activate a testing profile; the default stays `llm_poc_numeric`.
- `simulation_testing.reserved_temporary_values` (currently the v0.4 Indirect placeholder `indirect_event_1`) is refused
  in every profile that is not `testing_only`, so a temporary value cannot become a production value.
- A simulation run writes `level2_input.SIMULATION_TEST_ONLY.jsonl` (every record `simulation_test: true`) in its output
  directory, never `level2_input.jsonl`.
- Under a production profile, any input whose model id starts with a `simulated_model_markers` entry, or whose extraction
  envelope `provenance.kind` is not `real` (e.g. `simulated`, `transformed_pilot`), is rejected
  (`simulated_input_in_production`, E5) and cannot reach Level 2.
- An extraction envelope may carry `provenance` (kind, seed, source), copied to `versions.input_provenance` and the audit
  log. It is never part of the model-output schema.

### v0.5 policy corrections

- **Duplicates (G7, G8).** Within one run (one downstream decision context), a later occurrence of the same
  `(article_id, news_origin, attempt)` is rejected on every unit as `duplicate_article` (E5); the first occurrence is
  evaluated normally. A later occurrence with different content also gets `duplicate_article_content_conflict`, and the
  first occurrence is flagged `article_id_reused_with_different_content`. Distinct events, companies of one event and
  units of one article are never duplicates; separate runs never share this context. A repeated identical event inside
  one output (same type, status, evidence and companies) is rejected as `duplicate_event` (not correctable); the first
  occurrence and the article's other events are unaffected.
- **Company IDs (G2).** A supplied canonical `company_id` is checked for existence directly, and alias validity windows
  do not apply (`historical_alias_resolution: not_applicable`). A ticker or alias is resolved as of the publication date.
  If the alias exists but no record is valid on that date, the resolver returns `not_valid_as_of`: G2 reports
  `company_id_not_valid_as_of` with today's candidates and the windows (REVIEW). It never resolves with today's mapping.
  The canonical format, existence, historical alias resolution, Entity Layer candidates and name-in-article checks are
  reported as separate sub-checks.
- **G4 sub-checks.** `details.subchecks` reports `cross_model_agreement` (LLM company polarity vs Laya article sentiment)
  and `laya_aggregation_agreement` on their own. For each: agree -> pass, disagree -> flag, not comparable (scope-level
  Indirect events, article-only records, mixed-polarity articles) -> not_applicable, missing signal -> not_evaluated.
  Metrics (`g4_subchecks`) never count not_applicable or not_evaluated as agreement. G4 never causes REVIEW/REJECT.
- **G7 classification.** `details.temporal_classification`: `same_session`, `next_session_after_cutoff`,
  `next_session_after_non_trading_day`, `next_session_date_only`, `lookahead_assignment`, `invalid_session_assignment`,
  `published_after_decision`, `unverified_calendar_gap`, `missing_or_invalid_temporal_information`. The boundary is
  inclusive: at or after the cutoff (14:30 Cairo, provisional) routes to the next session. A collection time after the
  decision cutoff is flagged only (`collected_after_decision_cutoff`); availability is the publication time.
- **Upstream independence.** Only the normalized upstream contract is validated: `article_id` consistency,
  `relevance_score` (integer 0-5), `scope` (allowed values). Architecture, model, review and post-rule fields (e.g. A2
  P7 or an H3 review) are optional provenance (`upstream`, `versions.upstream_*`) and never change a validation result.

## Integration

- **Upstream:** Entity Layer canonical `company_ids` (`article_companies`), `published_at` and `effective_trade_date` (`R__views.sql` rule), LLM events, Laya records, Qwen Indirect relevance/scope.
- **Trading calendar:** `TradingCalendar.from_database(conn)` or `--trading-calendar` CSV.
- **Company IDs:** `CompanyResolver.from_database(conn)`, a CSV export, or `--resolver-from-settings` (15 PoC companies). Company-independent Indirect records need no database.

## Known gaps (not invented here)

- Loop defines the raw/normalized LLM output for **Direct** news only (`news_type: "direct"`, `impact_scope: "firm_level"`). It has no official representation of a company-independent (scope-level) event. `event_scope` is this layer's provisional representation, pending team confirmation.
- No Loop page defines Indirect news, Record Integration, the Evaluation Layer, NLP L2 inputs or guardrail policies.
- Financial scope grounding is not an approved requirement. The v0.3 lexical check is kept for research only (`scope_grounding.enabled: false`); G1 validates the scope's allowed values. Possible future improvement.
- G5 (financial semantic correctness) is deferred. `financial_logic.py` and its tests are preserved, so this layer does **not** establish financial correctness.
- G6 calibration needs human labels (P08).
- Company Master ticker aliases carry validity windows that start at the first observed market data (153 of 155
  tickers: `valid_from` = first `stock_prices_daily` date; for example a ticker valid only from 2022-08-01). Tickers in
  earlier articles therefore resolve as `not_valid_as_of` (REVIEW). The resolver never guesses outside the window; the
  fix belongs in the reference data (historical validity start dates).
- The trading calendar has no verified holiday list: weekdays without an observed session stay unverified gaps
  (`calendar_uncertain`), never holidays. The 14:30 Cairo cutoff is provisional.

## Metrics (`metrics.py`)

- **Label-free** (every run), each with an explicit denominator:
  - per guardrail: eligible / evaluated / passed / failed / not evaluated / not applicable / disabled
  - JSON parse success and truncation rate
  - schema validity, Record Integration success
  - Direct company-ID resolution and entity-grounding sub-checks, company-independent Indirect units (G2 not applicable)
  - evidence levels, LLM–Laya agreement on comparable pairs, Laya aggregation agreement and diagnostics
  - temporal violations, duplicates
  - article / event / company-event / scope-event coverage
  - breakdowns by origin, record kind, event type, status, scope and model

  These are **not accuracy**. There are no G5 rates.
- **Label-based** (only with `human_labels`): company-ID precision, sentiment accuracy, per-class P/R/F1, macro-F1, event-type accuracy, ECE.

## Tests

```bash
pytest -q tests/nlp/evaluation_layer
```

Fixtures are built in code or in `tmp_path`, with no external files. The tests cover:

- the official contract, origin assignment and the G2 Direct and Indirect paths
- G3 matching levels, Laya validation and diagnostics
- G5 disabled (cannot influence decisions), decisions and metrics denominators
- the unified Level-2 file, JSON Schema validation, the trading calendar and company identifiers
- the preserved financial-logic rules (unit and metamorphic, with the engine run only through an explicit research override)

Synthetic tests check the rules as specified; they do not establish real-world accuracy.
