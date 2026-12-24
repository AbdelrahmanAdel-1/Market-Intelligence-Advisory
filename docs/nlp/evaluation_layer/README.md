# Evaluation & Guardrail Layer (v0.8, Direct-only PoC)

The layer sits between NLP Level 1 and NLP Level 2. It evaluates **Direct Financial News only**; Indirect News is
outside the current Proof of Concept.

```
Direct Financial News -> Entity Layer (company IDs, candidates) -> Financial event LLM + Laya sentiment
  -> Record Integration -> Evaluation G1-G8 -> Decision Engine (PASS / REVIEW / REJECT) -> Level 2 input
```

Every evaluation unit gets exactly one decision: **PASS**, **REVIEW** or **REJECT**.

- Only PASS units enter Level 2.
- The layer validates predictions; it never rewrites them. There is no cross-model correction.
- The Feedback Loop is out of scope, so REVIEW is terminal here.
- Values marked *provisional* are uncalibrated.

| Item | Location |
|---|---|
| Code | `src/egx_mi/nlp/evaluation_layer/` |
| Config | `config/nlp/evaluation_layer.yaml` (`evaluation-layer-config-v0.8.0-direct-only-provisional`) |
| Schemas | `schemas/` (contract `evaluation-layer-contract-v0.8.0`) |
| Tests | `tests/nlp/evaluation_layer/` |

## Run

```bash
python -m egx_mi.nlp.evaluation_layer.run \
    --articles articles.jsonl --extractions llm_events.jsonl --aliases company_mention_reference.csv \
    [--laya final_article_sentiment.jsonl] \
    [--trading-calendar sessions.csv] [--official-holidays egx_holidays.csv] \
    [--resolver-aliases company_aliases.csv [--resolver-companies companies.csv] | --resolver-from-settings] \
    [--company-master companies.csv] [--labels human_labels.csv] \
    [--decision-cutoff 2026-12-01T14:30:00+02:00] [--config evaluation_layer.yaml] [--profile llm_poc_numeric] \
    --out reports/run1 [--overwrite]
```

`python -m egx_mi.nlp.evaluation_layer.run --help` lists exactly these options.

- `--aliases` may be repeated. Later files override earlier rows for the same company and alias (a correction
  overlay).
- `--out` must be a new or empty directory. A directory that already holds run outputs is refused (exit code 2)
  unless `--overwrite` is given; `--overwrite` deletes the previous run's files first.

Exit codes:

| Code | Meaning |
|---|---|
| 0 | OK |
| 1 | a report format failed to write |
| 2 | bad configuration or input: unreadable file, alias file without usable aliases, malformed `--decision-cutoff`, output directory in use |

The layer only reads files and never writes to the database. `TradingCalendar.from_database(conn)` and
`CompanyResolver.from_database(conn)` run read-only SELECTs for library callers.

Library use:

```python
from egx_mi.nlp.evaluation_layer.run import evaluate_files

res = evaluate_files("articles.jsonl", "llm_events.jsonl", "reports/run1",
                     laya_path="final_article_sentiment.jsonl", aliases_path=["company_mention_reference.csv"],
                     trading_calendar_path="sessions.csv", official_holidays_path="egx_holidays.csv")
```

## Inputs

All input files are a JSON array or JSON Lines, unless noted otherwise.

| Input | Required | Owner | Content / fields used | Missing → |
|---|---|---|---|---|
| Articles (`--articles`) | **yes** | Data / scraping | `article_id` (string or integer), `article_text` or `title` + `body`, `published_at` (ISO-8601 with offset), `effective_trade_date`, `company_ids` (Entity Layer candidates); recorded only: `collected_at`, `source`, `url`, `content_hash` | — |
| Financial event extraction (`--extractions`) | yes for event units | NLP (LLM) | `article_id`, `output` (raw `{"events": [...]}` or normalized `{"article_id", "events"}`, object or JSON string); recorded only: `model_name`, `model_version`, `prompt_version`, `architecture_id`, `architecture_version`, `attempt_count`, `latency_s`, `provenance`, `done_reason` / `eval_count` / `num_predict` | without the file: one `article_sentiment` unit per article. An article without an extraction record: `missing_model_output` (REVIEW) |
| Laya sentiment (`--laya`) | optional by default (`G1_schema.laya_required: false`, **team decision pending**) | NLP (Laya) | `final_article_sentiment` records (`docs/nlp/laya/output_schema.md`): the three probabilities, `predicted_sentiment`, aggregation results, model id and version, `processing_status` | event units may still PASS: G4 `not_evaluated`, D7–D9 empty. Flag `laya_record_missing` when a Laya file was supplied but has no record for the article. With `laya_required: true`: `missing_laya_record` (REVIEW). Empty events and no Laya: always REVIEW `missing_laya_record`. Malformed Laya: always REVIEW |
| Company-mention reference (`--aliases`) | **yes** for company grounding | Data (Company Master) | CSV: `company_id`, `alias` and optional curation columns (see G2) | every company-targeted unit is REVIEW `company_mention_not_verifiable`. A file with no usable alias is refused (exit 2). A company with no verified alias in the reference is REVIEW |
| Trading calendar (`--trading-calendar`) | recommended | Data (PostgreSQL `trading_calendar`) | CSV of observed sessions (`trade_date` or `date` column) | G7 uses a calendar-free lower bound and the flag `no_trading_calendar` |
| Official holidays (`--official-holidays`) | optional | Data | CSV with a `date` column of verified EGX holidays | a weekday without a session stays *unverified*; it is never assumed to be a holiday (`calendar_uncertain` when it could change the routing) |
| Company resolver (`--resolver-*`) | recommended | Data | Company Master export (`company_aliases`, `companies`) or the 15 PoC companies in `config/settings.yaml` | no canonical-ID certification (`canonical_company_id: null`) |
| Company Master IDs (`--company-master`) | optional | Data | CSV with `company_id` | `company_master` check `not_evaluated` |
| Human labels (`--labels`) | optional | Evaluation | CSV/JSON with labels | label-based metrics skipped |
| Decision cutoff (`--decision-cutoff`) | optional | Quant | ISO-8601 timestamp | no "after the decision" check |
| Config (`--config`) | optional | Evaluation | YAML; defaults to `config/nlp/evaluation_layer.yaml` | — |

Every run records the reference data it used and the dependencies it lacked in `run_manifest.json`
(`company_alias_reference` summary, `trading_calendar`, `official_holidays`, `company_resolver`, `company_master`,
`missing_reference_data`). Reference paths come from the command line or the config, so no path is hard-coded.

### Output contract (v0.8, approved)

```json
{"article_id": "21625", "confidence": 0.875,
 "events": [{"event_type": "earnings", "event_status": "announced", "evidence_text": "...", "time_horizon": "unclear",
             "affected_companies": [{"company_id": "EGXCO_...", "sentiment_polarity": "negative",
                                     "sentiment_intensity": -0.6}]}]}
```

- **Confidence is article-level**: one top-level `confidence` per article.
  - A valid top-level value (finite, in [0, 1]) is used directly. Event values, if also present, are ignored and the
    unit is flagged `event_confidence_ignored:article_confidence_used`.
  - Without it, the article value is the arithmetic mean of the event `confidence` values over **distinct events**
    (an event with several companies counts once; an exact duplicate event counts once). The mean is computed only
    when every distinct event has a valid value.
  - Invalid (`invalid_range`) or incomplete / missing (`missing_required_field`) confidence is never averaged, replaced
    or fabricated: every event unit of the article is REVIEW and G6 is `not_evaluated`.
  - An article with no events needs no LLM confidence (an invalid one is only flagged).
  - Reports carry `raw_confidence`, `confidence_scope: article` and `confidence_source` (`article_field` |
    `event_mean` | null); `D6_confidence` is the article value. The G6 threshold is unchanged (0.5, provisional).
- **`time_horizon`**: `short`, `medium`, `long` or `unclear`. `unclear` is a supported value, preserved as is in
  reports and at Level 2 (`D5_time_horizon: "unclear"`); it is never converted into another horizon or a duration.
  Level 2 consumers must handle it explicitly (for example, as "no horizon").
- **`sentiment_intensity`** is **unsigned** in [0, 1] inside the layer and at Level 2; the direction is carried by
  `sentiment_polarity` only. The input convention is `schema_profiles.<profile>.input_intensity_convention`:
  - `signed` (production, JAIS): positive → [0, 1], negative → [-1, 0], neutral → 0. Record Integration validates the
    original value and then normalizes it with `abs()`. Missing, non-numeric, NaN / infinite and out-of-range (|x| > 1)
    values, nonzero neutral values and polarity-sign contradictions (`polarity_sign_mismatch`) are never normalized:
    G1 reports them (REVIEW).
  - `unsigned`: no transformation.
  - The original signed value is kept in the audit log (`raw_company`, `intensity_transform`); reports carry
    `intensity_transform`; `level2_input.jsonl` records state `intensity_convention: unsigned`, so Level 2 must not
    apply the polarity sign a second time.
- **`attempt_count`** in the extraction envelope means Loop-1 correction attempts already used for this prediction
  (first pass: 0 or absent). It is **not** an upstream retry counter: with `attempt_count >= 2` a recoverable error is
  REJECT `unresolved_prediction`.

### Rejected inputs (permanent protections)

- **Non-genuine model output.** An input whose model id starts with an `input_provenance.rejected_model_markers` entry
  (`simulated`), or whose envelope `provenance.kind` is not `real`, is REJECT `simulated_input_in_production`. The
  temporary simulation-testing mode used during development was removed; `simulation_testing` or `testing_only` settings are
  refused at config load.
- **Records that are not Direct news.** Such records are REJECT `unsupported_news_scope`. This covers:
  - a `news_type` / `news_origin` value other than `direct`;
  - an Indirect relevance or scope classification;
  - `impact_scope` other than `firm_level`;
  - the legacy event type `indirect_event_1` (that event only).

  Records are never converted to Direct.

## Outputs (`--out`)

| File | Content |
|---|---|
| `evaluation_reports.{json,csv,xlsx}` | one `GuardrailEvaluationReport` per unit (schema `schemas/guardrail_evaluation_report.schema.json`): `evaluation_id`, `packet_id`, `packet_occurrence`, per-guardrail status / errors / flags / details, `skipped_checks`, `decision`, `decision_reason`, `reason_type`, `enters_level2`, `vector_9d`, diagnostics, `versions`, config version and hash |
| `level2_input.jsonl` | PASS units only, unique by `packet_id`: `run_id`, `packet_id`, `article_id`, `record_kind`, `company_id`, `canonical_company_id`, `event` (type, status, time horizon, `impact_scope: firm_level`, evidence level), `decision`, `vector_9d`, `confidence_scope`, `intensity_convention: unsigned`, `evidence`, `versions` |
| `audit_log.jsonl` | one line per event; `packet_evaluated` lines carry `evaluation_id`, `packet_id`, `packet_occurrence`, raw and normalized inputs (`raw_company` with the original intensity, `normalized_company`, `intensity_transform`, `article_confidence`), every guardrail result, errors, flags, decision and versions. Secrets are redacted and article text is omitted |
| `evaluation_metrics.json`, `evaluation_report.md` | label-free metrics with explicit denominators, plus label-based metrics when labels are given |
| `run_manifest.json` | `run_id`, schema and config version and hash, inputs, `decision_cutoff`, `session_cutoff_local`, `market_timezone`, reference sources, `missing_reference_data`, `laya_required`, files written, the Level-2 file and its record count, decision counts |

`vector_9d` contains:

| Dimension | Field |
|---|---|
| D1 | `D1_sentiment_polarity` |
| D2 | `D2_sentiment_intensity` (unsigned, [0, 1]; the direction is D1) |
| D3 | `D3_event_type` |
| D4 | `D4_impact_subject` |
| D5 | `D5_time_horizon` (`short` / `medium` / `long` / `unclear`) |
| D6 | `D6_confidence` (article-level raw LLM confidence, **not calibrated**) |
| D7–D9 | `D7_positive_probability`, `D8_negative_probability`, `D9_neutral_probability` (Laya; empty when Laya is missing, never fabricated) |

**Identifiers:**
- `run_id`: one per run, written in every file.
- `packet_id` = `article_id|e<event>|<company_id>[#n]|a<attempt>`, the evaluation unit (unchanged).
- `evaluation_id` = `<run_id>-<sequence>`, unique per evaluation record, including repeated occurrences of one
  article.
- `packet_occurrence` is 1 for the first occurrence of a `packet_id` and 2 or more for later copies, which are
  always REJECT `duplicate_article` / `duplicate_packet`.

Level 2 receives at most one record per `packet_id`.

## Guardrails

| | Responsibility | Fails on | Flags / never blocks |
|---|---|---|---|
| G1 schema + scope | official Direct contract, Laya contract, input provenance | required fields; event_type (13), event_status (7), time_horizon (4, incl. `unclear`), polarity; article confidence and (normalized) intensity finite in [0,1]; `polarity_sign_mismatch`; neutral ⇔ 0.0; missing companies; invalid or truncated JSON; article_id mismatch; Laya probabilities / sum / argmax / aggregation / vote counts; `unsupported_news_scope`; `simulated_input_in_production`; `missing_laya_record` (empty events, or `laya_required`) | extra top-level fields |
| G2 company/entity grounding | one company target | non-canonical or unresolved ID (`unknown`, `ambiguous`, `not_valid_as_of`), not in Company Master, not an Entity Layer candidate, not named in the article (`company_not_mentioned`), mention not verifiable (`company_mention_not_verifiable`) | company not named in the evidence |
| G3 evidence | quotation from the original article | `exact` and `normalized` pass; `loose` / `segmented` / `approximate` fail with `evidence_not_verbatim`; `not_found` fails with `evidence_not_in_article` | non-exact pass level |
| G4 independent signals | informational | — | `cross_model_agreement`, `laya_aggregation_agreement`, `laya_record_missing` |
| G5 financial logic | **disabled** | not executed (`status: deferred`) | — |
| G6 confidence | raw article-level LLM confidence | article confidence < `G6_confidence.min_confidence` (0.5, **provisional**, configurable) | Laya diagnostics. Raw confidence is self-reported, **not calibrated accuracy** (`calibration: none`) |
| G7 temporal & duplicates | timing, look-ahead, repeated signals | invalid or future `published_at`; after the decision cutoff; look-ahead or non-session `effective_trade_date`; `duplicate_article`; `duplicate_packet` | `calendar_uncertain`, `no_trading_calendar`, `published_after_session_close`, `date_only_publication`, `effective_date_session_unverified`, same story in another article |
| G8 audit | logging | never | — |

Statuses: `pass`, `fail`, `flag`, `not_applicable`, `not_evaluated`, `disabled`, `logged`.
- `not_applicable` and `disabled` never block, and are never counted as passes.
- A mandatory guardrail that is `not_evaluated` never passes.

Decision order (per unit, so one bad event or company never invalidates another):

1. REJECT `invalid_data`: an unrecoverable error (class E5, a listed code, or not correctable).
2. REJECT `unresolved_prediction`: recoverable errors remain after `max_correction_attempts` (2).
3. REVIEW `recoverable_error`.
4. REVIEW `incomplete_evaluation`.
5. PASS.

Flags never change a decision.

### G1 duplicates

- **Same article.** Within one run, a later occurrence of the same `(article_id, attempt)` is REJECT
  `duplicate_article` on every unit; the first occurrence is evaluated normally.
- **Same article, different content.** The later occurrence also gets `duplicate_article_content_conflict`, and the
  first gets `article_id_reused_with_different_content`.
- **Repeated identical event.** REJECT `duplicate_event`.
- **Repeated company in one event.** Each occurrence is its own unit (target `company_id#n` from the second
  occurrence).
  - Identical copies: the first is evaluated normally; each later copy is REJECT `duplicate_company_record`.
  - Different records for the same company: every record of that company is REVIEW `conflicting_company_records`.
    Other companies of the event are unaffected.

### G2 company grounding

- **Canonical company ID.** A canonical `company_id` is checked for existence directly. Alias validity windows do
  not apply to it.
- **Ticker or alias.** Resolved as of the publication date. An alias with no record valid on that date gives
  `company_id_not_valid_as_of` (REVIEW); today's mapping is never used.
- **Mention check (`entity_mention`).** `company_mentions.MentionMatcher` is built once per run from the alias
  reference and checks that the target company is named in the headline or body.
  - Exact whole-word matching after Arabic normalization, with one-letter clitics.
  - No partial-name, fuzzy, embedding or model-based matching.

**Reference columns:**

| Column | Values / meaning |
|---|---|
| `company_id`, `alias` | required |
| `verification_status` | `verified_safe` (grounds), `verified_context` (grounds with its context rule), `ambiguous`, `unverified_candidate`, `rejected` (never ground) |
| `alias_type` | e.g. name, ticker |
| `language` | alias language |
| `valid_from`, `valid_to` | historical validity window |
| `preceded_by`, `exclude_after` | `\|`-separated phrases |
| `financial_context` | |
| `case_sensitive` | |
| `exclusion_scope` | `occurrence` or `article` |
| `source` | |

**Matching rules:**
- A row without `verification_status` (a plain Company Master export) is treated as a verified name, or as a ticker
  when it has the shape of 2–6 capitals or digits. Defaulted rows are counted in `run_manifest.json`
  (`company_alias_reference.status_defaulted`) and marked per match (`details.mention.alias_status_defaulted`).
- A ticker grounds only in upper case with a market cue within 60 characters, or with a `.CA` suffix.
- An alias that is shared by several companies, unverified, rejected, outside its validity window, or failing its
  context rule never grounds.

**Outcomes:**

| Situation | Result |
|---|---|
| No grounding alias found in the text | `company_not_mentioned` (REVIEW) |
| No reference supplied | `company_mention_not_verifiable` (REVIEW) |
| The reference has no verified alias for the company | `company_mention_not_verifiable` (REVIEW) |
| The target ID itself already failed | mention check recorded as `not_evaluated`, no second error |

`require_alias_in_text: false` switches the check off explicitly; it is then reported as `not_applicable`.

### G4 sub-checks

| Situation | Result |
|---|---|
| Signals agree | pass |
| Signals disagree | flag |
| Not comparable (mixed-polarity article, article-level unit) | not_applicable |
| A signal is missing | not_evaluated |

G4 never affects the decision. Probabilities are never filled in.

### G7 timing

- **Routing.** The decision cutoff is `G7_temporal_and_duplicates.session_cutoff_local`, 14:30 Africa/Cairo.
  - Published before the cutoff on a session day → that session.
  - Published at or after the cutoff, or on a non-session day → the next session.
- **Look-ahead.** An `effective_trade_date` earlier than the earliest eligible session is REJECT
  `effective_date_lookahead`. So is publication after `--decision-cutoff`.
- **Date-only `published_at`.** Maps to the next session after its date.
- **Timezones.** Converted with `zoneinfo`. Egypt had no daylight saving in 2021–2022; DST rules for later years come
  from the tz database.
- **Decision cutoff vs session close.** The cutoff is a *project routing rule* (`config/settings.yaml
  market.session_close`, `R__views.sql`), not the exchange's closing time.
  - It is configurable, but `session_cutoff_local` and `trading_calendar.ranking_cutoff` must be equal (validated).
  - Verified session hours (`trading_calendar.session_hours`):

    | Period | Hours (Cairo) |
    |---|---|
    | Regular, 2021-08 to 2022-07 | 10:00–14:30 |
    | Ramadan 1443 (2022-04-03 to 2022-04-28) | 10:00–13:30 |

  - Publication after a verified close but before the cutoff keeps its routing and is flagged
    `published_after_session_close`.
  - **The Quant Layer owner must confirm the cutoff policy.**
- **Unverified days.** A weekday with no observed session that is not in the official-holidays list is
  *unverified*.
  - It raises `calendar_uncertain` only when it could change the routing.
  - Holidays are never invented.
  - A holiday that is also an observed session is refused.

### G8 audit and run isolation

- One run per output directory, with one `run_id` in every file.
- A unique `evaluation_id` for every audit and report record.
- Level 2 is unique by `packet_id`.

## Configuration

| Key | Purpose |
|---|---|
| `active_schema_profile: llm_poc_numeric` | the official Loop Direct contract (the only profile) |
| `input_provenance.rejected_model_markers` | model-id markers that are never evaluated |
| `guardrails.G1_schema.laya_required` | Laya policy switch (default `false`) |
| `guardrails.G2_target_grounding` | `require_alias_in_text`, `mention_matching` (ticker cues, window) |
| `guardrails.G3_evidence_grounding` | `pass_levels`, `approx_min_coverage` |
| `guardrails.G5_financial_logic` | disabled (deferred) |
| `guardrails.G6_confidence` | `min_confidence` (provisional), `calibration: none` |
| `guardrails.G7_temporal_and_duplicates` | `session_cutoff_local`, `market_timezone`, `date_only_policy` |
| `trading_calendar` | `source` (`none` or `csv`), `csv_path`, `official_holidays_csv`, `ranking_cutoff`, `session_hours` |
| `decision` | unrecoverable codes, `max_correction_attempts`, Level-2 policy |

## Integration

- **NLP team (Level 1).** Deliver articles and extraction records as above.
  - `article_id` must match across all files.
  - `published_at` must carry a UTC offset.
  - Put model provenance in the extraction envelope; it is recorded and never validated, so the layer is
    model-agnostic.
  - Never mark a simulated or transformed output as `provenance.kind: real`.
- **NLP team (Level 2).** Read `level2_input.jsonl` only.
  - Every record is PASS and unique by `packet_id`.
  - Use `run_id` + `packet_id` as the key, and `evaluation_id` to trace a record back to the audit log.
- **Quant team.**
  - `effective_trade_date` follows the decision cutoff.
  - Confirm the 14:30 cutoff vs the actual close (13:30 in Ramadan).
  - The 13 PoC articles concerned carry `published_after_session_close`.
- **Data team.** Supply the alias reference, the Company Master resolver and the trading calendar, plus the verified
  holiday list.
  - The v0.7 reference files and the proposed corrections are handed off outside the repository
    (`final_reference_data_handoff/README_HANDOFF.md`).
  - Do not replace the database alias table with the curated file; add the verified rows.

## Assumptions that need confirmation

1. **Laya required or optional** for event units (currently optional; `laya_required`). Owner: NLP lead.
2. **Decision cutoff 14:30 all year** vs the actual session close. Owner: Quant Layer.
3. **The 18 verified 2021–2022 holidays** come from press reports of EGX announcements; confirm them against EGX
   circulars before writing them to the database. Owner: Data team.
4. **G6 threshold 0.5** is provisional. Calibration needs human labels.
5. **Company Master validity windows.** Several historical names and tickers are unresolved (see the handoff).
6. **Pipeline completeness (proposal, not implemented).** An empty `events` array cannot be told apart from events
   dropped inside the extraction pipeline (v0.8 real-output evaluation: 41 of 124 empty JAIS outputs). Proposed
   optional envelope metadata: `pipeline_completeness` = {`status`: complete | partial | events_dropped,
   `candidate_events`, `emitted_events`, `dropped_events`, `drop_reasons` {reason: count}, `stage`}. If adopted it
   would first be recorded and flagged only; any decision policy is a separate team decision. Owner: NLP lead + JAIS
   owner.
7. **Official schemas.** No Loop page defines Record Integration, the Evaluation Layer, NLP Level 2 inputs or the
   guardrail policies. The fields above are this layer's contract until the team publishes one.

## Laya diagnostics (`reliability.py`)

Max probability, top-2 margin, entropy and normalized entropy, Jensen–Shannon divergence between aggregation methods,
and recomputed `methods_agree`. These are reliability diagnostics, not accuracy.

## Metrics (`metrics.py`)

- **Label-free** (every run), each with an explicit denominator:
  - per-guardrail counts, parse and truncation rate, schema validity;
  - company-ID resolution and entity-grounding sub-checks;
  - evidence levels, G4 sub-checks, Laya diagnostics;
  - temporal classes, duplicates, coverage, out-of-scope units;
  - breakdowns by company, event type, status, horizon, model version, input provenance, error class and temporal
    class.

  These are **not accuracy**.
- **Label-based** (only with `--labels`): company-ID precision, sentiment accuracy, per-class P/R/F1, macro-F1,
  event-type accuracy, ECE.

## Tests

```bash
pytest -q tests/nlp/evaluation_layer
```

All layer tests live in one file, `test_evaluation_layer.py`, with one class per area:

| Class | Covers |
|---|---|
| `TestG1SchemaAndDataIntegrity` | Direct and Laya contracts, field types, truncation, duplicate articles / events / company records |
| `TestG2CompanyGrounding` | company IDs, Company Master validity windows, candidates, mention matcher, missing-reference behaviour |
| `TestG3EvidenceGrounding` | evidence matching levels |
| `TestG4SentimentAgreement` | Laya validation, agreement sub-checks, the `laya_required` switch |
| `TestG5FinancialLogicDisabled` | G5 never affects a decision; unit tests of the deferred engine |
| `TestG6ConfidenceAndReliability` | configurable, uncalibrated threshold; Laya diagnostics |
| `TestG7TemporalValidation` | calendar, cutoff, look-ahead, holidays, session hours, timezone |
| `TestG8AuditAndTraceability` | metrics, reports, audit log, `evaluation_id`, report schema |
| `TestDecisionEngine` | decision order; flags never change a decision |
| `TestRecordIntegration` | units per article / event / company; missing inputs never dropped |
| `TestLevel2Eligibility` | PASS-only, unique Level 2 output from file runs |
| `TestProductionSafetyAndIsolation` | input provenance, Direct-only scope, config validation, CLI exit codes, run isolation |

Shared builders are in `el_helpers.py` (fixtures in `conftest.py`). Inputs are built in code or in `tmp_path`; the
only file fixture is `fixtures/g2_mention_reference_TEST.csv`, a small test copy of the alias reference.

They check the rules as specified. They do not establish real-world NLP accuracy.
