# Evaluation & Feedback Layer (v1.9, Direct-only PoC)

Feedback architecture, the four schemas and the two feedback paths: [UNIFIED_FEEDBACK.md](UNIFIED_FEEDBACK.md); old
routes and interfaces, removal of the candidate stage and schemas 1.4: [MIGRATION.md](MIGRATION.md). Contracts for the other teams, storage and the PostgreSQL
proposal: [INTEGRATION.md](INTEGRATION.md).

The layer sits between NLP Level 1 and NLP Level 2. It evaluates **Direct Financial News only**; Indirect News is
outside the current Proof of Concept.

```
Original article + complete PoC universe (15 companies, the same list for every article)
  -> JAIS: events, companies and their sentiment   +   Laya: article sentiment
  -> Record Integration -> Evaluation G1-G8 -> Decision Engine (PASS / REVIEW / REJECT)
                                                  -> article-level release protection -> Level 2 input
       PASS -> Level 2      REJECT -> blocked and audited (terminal)
       REVIEW -> taxonomy E1-E6 -> Evaluation Feedback -> two paths:
         1 Immediate Correction:  one ticket per article -> NLP Level 1 -> response -> G1-G8 again (at most 2 attempts, then REJECT)
         2 Long-term Improvement: one record per article -> Feedback Repository
                                                                                   |
       Loop 2: pattern analysis -> improvement routing -> Component G (prompt / system proposal)
                                                        -> Component H (fine-tuning, verified data only)
                                                        -> upstream owner / infrastructure / monitoring
               -> candidate version -> independent validation -> release decision (or rollback)
```

**Companies (v1.8).** There is no Entity Layer and no list of candidate companies per article. JAIS receives the article and all
15 PoC companies, decides which ones are relevant (none, one or several) and links each to its event. G2 checks that link
against the article and against the fixed universe in the config (`G2_target_grounding.poc_company_universe`). The
`company_ids` of the source dataset are historical tags: kept as metadata, read by no guardrail, and never proof that a
company is right, wrong or missing.

> Known gap in the producer: the JAIS notebook inspected on 2026-12-26 still builds a shorter company list per article
> (the source `company_ids` plus full names found in the text) and drops other companies. A company it never offered to the
> model cannot be seen by this layer. The notebook owner must pass the complete universe.

Every evaluation unit gets exactly one decision: **PASS**, **REVIEW** or **REJECT**.

- Only PASS units enter Level 2, and only when no other part of their article is unresolved (v1.2, below).
- The layer validates predictions; it never rewrites them. There is no cross-model correction.
- REVIEW units enter the Feedback Layer and Loop 1; recurring patterns feed Loop 2 (sections below). Loop 2 improves
  NLP Level 1 for future articles only; it never changes a past decision.
- Values marked *provisional* are uncalibrated.

| Item | Location |
|---|---|
| Code | `src/egx_mi/nlp/evaluation_layer/` |
| Config | `config/nlp/evaluation_layer.yaml` (`evaluation-layer-config-v1.9.0-direct-only-provisional`) |
| HTTP API | `api.py` (FastAPI, Swagger at `/docs`); schema `api/evaluation_feedback.openapi.json` |
| Schemas | `schemas/` (contract `evaluation-layer-contract-v1.2.0`); `schemas/v1.4/` the four feedback schemas and the NLP response |
| Tests | `tests/nlp/evaluation_layer/` |

## Conservative validation (v1.2)

A materially questionable prediction is never passed silently. Confidence, or agreement between models, never overrides
a blocking finding; missing validation information is not a successful validation.

| `finding_type` | Meaning | Decision |
|---|---|---|
| `error` | a rule shows that something is wrong | REVIEW; REJECT when unrecoverable, or still open after 2 corrections |
| `material_uncertainty` | the available evidence does not settle whether it is right | REVIEW; the responsible component corrects; REJECT when still open after 2 corrections |
| `missing_information` | the information needed to validate is not delivered | REVIEW; the producer delivers it; REJECT when still open after 2 corrections |
| (flag) | harmless observation | none |

Three separate results: the **unit decision** (never changed afterwards), the **article decision** (REVIEW while any
unit or article-level finding is open) and the **Level 2 release** (`released`, `held`, `none`). A PASS unit of an
article in REVIEW is `held`: it keeps its decision and has `enters_level2: false`. A REJECT unit with a
fatal error is terminal and holds nothing. An article still open after two completed corrections is REJECT as a whole:
nothing of it is released (`rejected_after_corrections`). When Loop 1 resolves the article, held units are released with their original prediction.

| Rule | Setting (v1.1 behaviour) | Finding |
|---|---|---|
| Evidence must support the company (`evidence_attribution.py`, G2) | `G2_target_grounding.evidence_attribution.enabled` (`false`) | `evidence_names_other_company` (error, R1), `evidence_target_unverified` (uncertainty, R1), `company_reference_ambiguous` (uncertainty, R1) |
| Opposite sentiment on comparable signals | `G4_independent_signals.comparable_opposite_direction` (`flag`) | `material_sentiment_disagreement` (uncertainty, R5) |
| Empty output must be verified (`generation_status.py`, G1) | `G1_schema.generation_completeness.empty_events_policy` (`pass`) | `generation_failed_empty_output` (error), `event_extraction_loss`, `generation_status_unverified` (missing information); all R3 |
| Lost events hold a non-empty article | `...event_loss_policy` (`note`) | article finding, no unit decision changes |
| Article-level release (`article_release.py`) | `decision.article_release_protection` (`false`) | - |

**Non-empty output without metadata** (documented policy): its events are checked one by one, so it is evaluated
normally; the gap is listed in `article_release.missing_metadata` and does not block. Loss that is not reported can
therefore not be detected.

## Run

```bash
python -m egx_mi.nlp.evaluation_layer.run \
    --articles articles.jsonl --extractions llm_events.jsonl --aliases company_mention_reference.csv \
    [--laya final_article_sentiment.jsonl] \
    [--trading-calendar sessions.csv] [--official-holidays egx_holidays.csv] \
    [--resolver-aliases company_aliases.csv [--resolver-companies companies.csv] | --resolver-from-settings] \
    [--company-master companies.csv] [--labels human_labels.csv] \
    [--decision-cutoff 2026-12-01T14:30:00+02:00] [--config evaluation_layer.yaml] [--profile llm_poc_numeric] \
    --out reports/run1 [--overwrite] \
    [--feedback-repository feedback.jsonl [--correction-queue queue.jsonl] [--correction-responses responses.jsonl]]
```

`python -m egx_mi.nlp.evaluation_layer.run --help` lists exactly these options.

- `--aliases` may be repeated. Later files override earlier rows for the same company and alias (a correction
  overlay).
- `--feedback-repository` runs the Feedback Layer on the run's reports (Error Analysis, routing, Loop 1) and writes
  `feedback_summary.json`. Loop 1 requests go to `--correction-queue` for the model owner (no inference in the run);
  genuine responses recorded in `--correction-responses` are replayed and re-evaluated. This step runs before
  `level2_input.jsonl` is written, so an accepted correction is delivered (with a `correction` field). Repeating a run
  on the same repository resumes: nothing is recorded or queued twice.
- `--out` must be a new or empty directory. A directory that already holds run outputs is refused (exit code 2)
  unless `--overwrite` is given; `--overwrite` deletes the previous run's files first.

Exit codes:

| Code | Meaning |
|---|---|
| 0 | OK |
| 1 | a report format failed to write, or the feedback storage failed (`feedback_summary.json`: `storage_failed`) |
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
| Articles (`--articles`) | **yes** | Data / scraping | `article_id` (string or integer), `article_text` or `title` + `body`, `published_at` (ISO-8601 with offset), `effective_trade_date`, `company_ids` (historical source tags, optional, not used by any check); recorded only: `collected_at`, `source`, `url`, `content_hash` | — |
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
| `article_release.jsonl` | one row per article: article decision, `level2_status`, held units, reasons, `generation_state`, `missing_metadata` |
| `guardrail_results.jsonl` | Schema 01: one line per guardrail and evaluation unit |
| `level2_approved_articles.{jsonl,csv}`, `nlp_level1_correction_feedback.json`, `nlp_level1_correction_config.json` | the official external outputs: [EXTERNAL_OUTPUTS.md](EXTERNAL_OUTPUTS.md) |
| `level2_input.jsonl` | released PASS units only (including accepted Loop 1 corrections), one row per unit: `run_id`, `packet_id`, `article_id`, `record_kind`, `company_id`, `canonical_company_id`, `event` (type, status, time horizon, `impact_scope: firm_level`, evidence level), `decision`, `vector_9d`, `confidence_scope`, `intensity_convention: unsigned`, `evidence`, `versions` |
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
| G2 company/entity grounding | one company target | non-canonical or unresolved ID (`unknown`, `ambiguous`, `not_valid_as_of`), not in Company Master, outside the 15 companies of the PoC (`company_outside_poc_universe`), not named in the article (`company_not_mentioned`), mention not verifiable (`company_mention_not_verifiable`), evidence that does not support the company (v1.2) | company not named in the evidence but clearly referred to |
| G3 evidence | quotation from the original article | `exact` and `normalized` pass; `loose` / `segmented` / `approximate` fail with `evidence_not_verbatim`; `not_found` fails with `evidence_not_in_article` | non-exact pass level |
| G4 independent signals | comparison never blocks; findings -> REVIEW | `material_sentiment_disagreement`, `missing_laya_record`, `inconsistent_event_sentiment` | `cross_model_agreement`, `laya_aggregation_agreement`, `laya_record_missing` |
| G5 financial logic | **disabled** | not executed (`status: deferred`) | — |
| G6 confidence | raw article-level LLM confidence | article confidence < `G6_confidence.min_confidence` (0.5, **provisional**, configurable) | Laya diagnostics. Raw confidence is self-reported, **not calibrated accuracy** (`calibration: none`) |
| G7 temporal & duplicates | timing, look-ahead, repeated signals | invalid or future `published_at`; after the decision cutoff; look-ahead or non-session `effective_trade_date`; `duplicate_article`; `duplicate_packet` | `calendar_uncertain`, `no_trading_calendar`, `published_after_session_close`, `date_only_publication`, `effective_date_session_unverified`, same story in another article |
| G8 audit | logging | never | — |

Statuses: `pass`, `fail`, `flag`, `not_applicable`, `not_evaluated`, `disabled`, `logged`.
- `not_applicable` and `disabled` never block, and are never counted as passes.
- A mandatory guardrail that is `not_evaluated` never passes.

Decision order (per unit, so one bad event or company never invalidates another):

1. REJECT `invalid_data`: an unrecoverable error (class E5, a listed code, or not correctable).
2. REJECT `unresolved_prediction`: any blocking finding, or a guardrail that could not be evaluated, remains after
   `max_correction_attempts` (2) completed corrections.
3. REVIEW `recoverable_error`.
4. REVIEW `incomplete_evaluation`.
5. PASS.

Flags never change a decision. When only uncertainties or missing information are open, step 3 gives REVIEW with
`reason_type` `material_uncertainty` or `missing_information`.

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

### G2 evidence attribution (v1.9)

Runs when the company is named in the article. Deterministic; no model is called. The class, the match, the sentence that
decided and the reason are in `details.evidence_attribution`.

| Class | The evidence | Result |
|---|---|---|
| `explicit` | holds a verified name of the company | supported |
| `alias_in_article`, `shortened_name` | holds a short form that the article ties to the company, e.g. «هيرميس» | supported |
| `contextual` | says "الشركة", "العمومية", ... or has no subject ("وأضافت أن ..."), and refers to the company | supported |
| `multi_company` | "the company" and a named counterparty are the two sides of one deal that the headline names | supported |
| `other_antecedent` (v1.9) | says "الشركة", but refers to another organisation | `evidence_target_unverified` |
| `comparison_only` (v1.9) | is led by another company; ours is only its yardstick ("متفوقة على ...") or a former employer | `evidence_target_unverified` |
| `other_company` | names another company, and the headline does not name ours | `evidence_names_other_company` |
| `market_list` (v1.9) | names the company only in a price ranking or an index report, with no action or result of its own | `evidence_target_unverified` |
| `shared_story`, `market_wide`, `insufficient` | does not show the company's part | `evidence_target_unverified` |
| `subsidiary_or_parent`, `ambiguous_reference` | uses a name that may be another entity | `company_reference_ambiguous` |

How "the company" is resolved since v1.9: an organisation named before it inside the quote; otherwise the nearest of the
three sentences before the quote that names an organisation; otherwise the headline. An organisation outside the reference
("شركة X", "بنك X") counts when it is the subject of its sentence. A sentence that names both companies counts for ours only
when the headline names ours alone. A quote without a subject looks at one sentence only and never at the headline.

Limits: the check reads names and word order, not meaning. A company named as background in another company's event still
reads as `explicit` unless a `comparison_terms` phrase precedes it. A subsidiary that is not in the reference (e.g. «بالم هيلز
للتعليم») reads as the parent. Executives, plants and lists of companies are not resolved and stay REVIEW.

### G4 sub-checks

| Situation | Result |
|---|---|
| Signals agree | pass |
| Signals disagree | flag |
| Not comparable (mixed-polarity article with an explained or no difference, article-level unit) | not_applicable |
| A signal is missing | not_evaluated |

The G4 status itself never affects the decision; its explicit findings do (REVIEW):

- v1.2 `comparable_opposite_direction`: opposite directions with one event-company target and a stable Laya label.
- v1.4 `unexplained_disagreement`: every other difference between the event-company polarity and Laya's article label that
  the article does not explain. It is explained only when Laya's three aggregations agree and another grounded target
  (another company, or another event with its own passage) carries Laya's label, or Laya is neutral and the article has
  both a positive and a negative target. The reason is in `details.disagreement`.
- v1.5 `unexplained_disagreement` selects the policy for a difference that no other target explains: `review` (v1.4,
  strict), `context`, `advisory` (default since v1.6), `flag` (v1.3). JAIS judges the effect of one event on one company, Laya the
  tone of the whole article, so a difference is not an error by itself. `context` reads the event's own quote with the
  deterministic financial-logic rules, and Laya's probabilities: a supported or harmless difference is PASS with the
  non-blocking flag `cross_scope_disagreement_warning` (PASS WITH WARNING; no new decision value), a material one is
  REVIEW. G5 as a guardrail stays disabled.
- v1.6 `advisory` (team agreement: NLP Level 2 processes disagreements): a JAIS-Laya difference is never a finding. Every
  unit is compared on its own, also in mixed news: PASS, with the flag of its type when the labels differ. JAIS
  self-consistency and record checks stay blocking and do not depend on a
  disagreement. A quote whose figures contradict the unit's own sentiment is `event_sentiment_contradicted_by_quote`
  (REVIEW), whether or not the models agree.
- v1.6 `level2_export.py` writes the two approved-article files: 22 JSONL fields, 24 CSV columns, with
  `disagreement_flag`, `disagreement_type` (`none`, `neutral_vs_directional`, `opposite_direction`) and
  `evaluation_decision`. `event_confidence` in that file is JAIS's article-level audit score, not a score per event.
- v1.5 `unsupported_negative_article_label` (only with `context`; off since v1.6): Laya negative without a negative event
  in the article -> REVIEW.
- v1.7.1: Laya's aggregation methods giving different labels is a diagnostic only (`details.laya`, flag
  `laya_aggregation_methods_disagree`). It never causes REVIEW, REJECT or a correction request. The v1.5 rule
  `weighting_changes_label` is removed; `unstable_article_sentiment` is kept only to read earlier records. G1 still
  validates Laya's official final output: article ID, required fields, probabilities, their sum and the selected label.
- v1.5 `same_passage_conflict`, `cross_article_conflict`: the extraction model gives one passage two sentiments, or one
  transaction opposite sentiments in two articles -> `inconsistent_event_sentiment` (REVIEW, both sides).
- v1.5 outside G4: G3 `event_label_cues` (`event_label_unsupported`) and G7 `published_after_session_close`
  (`effective_date_after_close`). Both are REVIEW; the word lists are provisional.
- v1.4: Laya output supplied for the run but missing for the article gives `missing_laya_record`. A Laya record of another
  article is rejected with `article_id_mismatch`.

A different scope alone is not an explanation, and a disagreement is not proof of an error. Neither model is ground truth
and no prediction is changed. G4 reads the evidence only when the labels differ: if both models are wrong together, it cannot tell.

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

## Feedback Layer and Loop 1 (v0.9)

v1.3: these modules are the internal engine of the Immediate Correction path; the route names below are internal action
names (see MIGRATION.md).

Architecture Figure 3, B + D. Modules: `taxonomy.py`, `error_analysis.py` (B), `routing.py` (D), `feedback.py`,
`correction.py`, `loop1.py`, `feedback_repository.py`. Configuration: `feedback_layer` and `decision`.

- **Error Taxonomy.** E1 structural, E2 entity and target, E3 semantic and financial, E4 reliability, E5 data and
  temporal, E6 systematic. Every code G1-G8 can emit is catalogued (a test scans the source). E6 is secondary only:
  a recurring pattern of another category over >= `min_pattern_occurrences` articles. Unknown codes are recorded
  as `unmapped` and stay pending for the Evaluation Layer owner.
- **Error Analysis (B)** describes, never repairs: field, observed value, expected constraint, evidence, suspected
  origin, root-cause certainty (confirmed / probable / possible / undetermined), recoverability, route. A code with
  several possible causes keeps all of them unless the report itself narrows them (e.g. `company_not_mentioned`:
  an alias known but not valid at the publication date -> reference data; otherwise -> extraction model).
- **Routing (D)** gives one primary route and secondary routes; it never changes PASS / REVIEW / REJECT.

| Rule | Primary route | When |
|---|---|---|
| P1 | R6 `terminal_reject` | decision REJECT, blocking E5 / not-correctable error, or budget used up |
| P2 | R3 `upstream_component` | blocking error with an upstream origin (GPU / generation, reference data, Laya, dates) |
| P3 | R3 `upstream_component` | incomplete evaluation, or the article text is missing |
| P4 | R1 `loop1_correction` | every blocking error model-correctable, evidence available, budget left, model can correct |
| P4b | R3 `upstream_component` | as P4, but the originating model has no correction capability (Laya) |
| P5 | R2 `approved_deterministic` | PASS with the approved v0.8 intensity normalization |
| P6 | R7 `informational_log` | PASS (flags are observations, e.g. LLM-Laya disagreement) |

  Secondary: R1 deferred behind P2 / P3, R4 `loop2_pattern_record` (E6 members, hidden event loss reported by
  `pipeline_completeness`), R7 for observations.
- **Structured Feedback** (`schemas/feedback_packet.schema.json`) = error + evidence + corrective action +
  constraints: the targets, observed values, constraints, fields that must stay unchanged, allowed candidates and
  schema, temporal restriction, attempt number and history. It never contains a predetermined label, another model's
  output (Laya is not ground truth) or later information; article text is declared untrusted data and is stored only
  as a hash.
- **Loop 1** (`loop1.Loop1Orchestrator`): the same model corrects (provider registered per model; a response from
  another model, for another article or using later information is an integrity violation). The corrected output
  passes the full G1-G8 again; the comparison counts resolved, remaining and introduced blocking errors (code +
  field), lost PASS units, changed, dependent and unrelated fields. Accepted: resolved or partial with no regression.
  A confidence-only change is not progress. Budget: `decision.max_correction_attempts` (2) per lineage (article
  output of one model), counted from the repository, so a new prediction id cannot reset it. The initial inference and
  JAIS's `pipeline_stage_retry_limit` are not correction attempts.
- **Stops.** `passed`; `no_loop1_route` (another component corrects first, or terminal units); `budget_exhausted`,
  `integrity_violation` -> the article is REJECT; `provider_unavailable`, `unsupported_capability`,
  `pending_external`, `provider_failure`, `timeout` -> stays REVIEW (pending), no attempt is counted. A correction without
  progress is a completed attempt: the second one is still asked for.
- **Capabilities.** JAIS: structured corrective prompt, executed externally (`ExternalQueueCorrectionProvider` writes
  requests for the owner's GPU environment and replays genuine responses). Laya: none (fixed classifier).
- **Feedback Repository.** Append-only (JSON Lines locally; PostgreSQL needs an approved migration). Every record is
  `unverified` and `training_label_eligible: false`: a PASS or an accepted correction is never a training label.
  Synthetic records are refused unless the repository is created for an isolated test.
- **Pipeline completeness (optional contract, `schemas/pipeline_completeness.schema.json`).** An extraction envelope
  may carry `pipeline_completeness` = {`status`, `candidate_events`, `emitted_events`, `dropped` [{`stage`,
  `reason`}], `source`}. Failure reasons (`attribution_validation_failed`, `generation_error`, `parse_error`,
  `timeout`, `truncated`, `stage_error`) are hidden event loss; legitimate filtering (`not_linked`,
  `reconciliation_drop`, `duplicate_merged`, `out_of_scope`, `no_company_evidence`) is not; any other reason is
  `undetermined`. Absent or invalid metadata is never inferred. `source: offline_trace_derived` marks metadata
  rebuilt from saved traces; it is reported separately from production metadata. Since v1.2 it
  decides whether an empty output is a verified "no event" result, and reported loss holds the article; offline metadata
  can show a loss but cannot certify an empty result.
- **Generation failures** are classified from the run error: `gpu_out_of_memory`, `input_length_limit`,
  `other_infrastructure_failure`. All route upstream (R3) and are never correction or fine-tuning candidates.

## Automatic correction loop (v1.7)

Human Review is removed: no route, status, queue or file waits for a person.

```mermaid
flowchart TD
  A["Attempt 0: whole article through G1-G8"] --> D{"Article decision"}
  D -->|PASS| L2["Level 2 (disagreement flag when labels differ)"]
  D -->|fatal integrity error| RJ["REJECT at once, audited"]
  D -->|REVIEW| T["One ticket with all findings; each names its component"]
  T --> J["JAIS"] & Y["Laya"] & M["Data / temporal alignment"]
  J & Y & M --> Q{"Correction received?"}
  Q -->|no answer, timeout, failure, repeated answer| P["PENDING, no attempt counted"] --> Q
  Q -->|yes: attempt + 1| E["Whole article through G1-G8 again"]
  E -->|PASS| L2
  E -->|REVIEW after attempt 1| T
  E -->|REVIEW after attempt 2| RX["Article REJECT, unresolved findings recorded, loop ends"]
```

- **Attempt** = a correction came back and the whole article was evaluated again. `decision.max_correction_attempts` (2)
  counts model and upstream corrections together, per article and model. Another failing guardrail, a new prediction or a
  restart never resets it. The first PASS ends the loop; attempts are never compared or voted on.
- **Not an attempt:** no answer, `FAILED`, `UNRESOLVED`, timeout, an answer that changes nothing without inference, a repeated
  answer, a refused answer (other model, other article, later information, human verdict).
- **Destinations** (`responsible_component` of a finding): `jais`, `laya`, `data_temporal_alignment` (dates and
  reference data);
  `evaluation_layer` only for an unknown code.
- **Laya and data** have no automatic receiver. Their tickets stay PENDING. When a new input file brings a
  changed record of that component, its first evaluation is counted as one attempt.
- **Validation of an answer.** A correction that changes an event without a finding, or adds a new blocking finding, is a
  completed attempt but is not accepted: the last accepted prediction stays.
- A JAIS-Laya disagreement never opens a ticket.
- Training of a new model version (Component H, offline) still needs verified labels; it has no part in this loop.

## Feedback Loop 2, Component G, Component H and release (v1.0)

Modules: `loop2.py`, `prompt_optimization.py` (G), `fine_tuning.py` (H), `release.py`, composed by `service.py`.
Configuration: `feedback_layer.loop2`.

- **Ingestion.** Repository records are grouped per lineage. Synthetic records are excluded unless explicitly
  included (they never enter training); genuine and human-verified records are counted separately.
- **Patterns.** Grouped by pattern type, origin, model, model version and prompt version: structural, entity, evidence,
  semantic, temporal, low confidence, generation failure, hidden event loss (failure drops only), repeated
  unsuccessful correction, prompt- or model-version-specific (frequency ratio >= `version_specific_ratio`) and monthly
  trends. Each pattern has an id, codes, article ids, distinct-article count, its own denominator (lineages of that
  version; articles with completeness metadata; lineages with correction attempts), frequency, component, certainty,
  versions, evidence, recommended action and verification requirements. A pattern needs
  `pattern_min_distinct_articles` (>= 2) and `pattern_min_frequency`; below that it is listed, not acted on. A pattern
  is a **candidate** until a person verifies it (`verifications`).
- **Evidence status (v1.2).** `rule_confirmed_errors` (a rule shows the error; still not verified by a person),
  `unverified_suspicions` or `mixed`. `observations` lists flags, missing metadata and compatibility notes
  (`legacy_*`, one aggregated line each) apart from patterns; they never reach G or H.
- **Improvement routing.** infrastructure (generation / GPU / input length), reference data, upstream
  model owner (Laya), evaluation layer (unknown codes), monitoring only (low confidence, or a root
  cause that is not established), Component G (model-fixable, G not yet tried), Component H
  (after G was tried and rejected; blocked unless the pattern is verified and verified training data exist), G + H.
  An OOM or infrastructure pattern is never a fine-tuning candidate.
- **Component G** builds a proposal (pattern id, current prompt version, problem, evidence, modification, expected
  benefit, risks, component, validation cases, candidate version `<current>-g<n>`) and registers it as a
  **candidate** in a `VersionRegistry`; the stable production prompt is never overwritten. `evaluate_candidate` runs
  baseline and candidate on an independent, later validation set; simulated or mock runs are always `pending`.
- **Component H** accepts only verified Gold, approved Silver and verified corrections. It rejects synthetic data,
  unverified JAIS / Laya predictions, unverified Loop 1 corrections, guardrail PASS without verification, missing
  provenance, later information and held-out periods. `prepare_dataset` checks the output contract, removes
  duplicates, splits by time with every article in one split, refuses text leakage, and writes a manifest with a
  dataset version and a rejection report. Training (`fine_tuning train`) refuses to start without eligible data, a
  local base checkpoint and a named approver; it registers a candidate model version only.
- **Release** (`release.decide_release`): `pending` without genuine evaluation, a valid independent validation set
  (>= `min_validation_articles`, later than the reference cutoff, disjoint from development articles) or verified
  labels; `reject` on any regression beyond `max_regression` or no improvement; otherwise `release`. Fewer guardrail
  errors alone never release a candidate, and PASS rate is not accuracy. `VersionRegistry.promote` needs a release
  decision; `rollback` restores the previous stable version.

```bash
python -m egx_mi.nlp.evaluation_layer.fine_tuning prepare --records verified_labels.jsonl \
    --validation-start 2022-01-01 --test-start 2022-07-01 --out datasets/h_v1
# training_config.json = TrainingConfig: base_checkpoint (local JAIS SFT), dataset_dir, output_dir, base_model_version, ...
python -m egx_mi.nlp.evaluation_layer.fine_tuning train --config training_config.json --approved-by <owner> \
    [--registry model_registry.json]
```

## HTTP API (`api.py`)

Local FastAPI service over `FeedbackService` (no logic of its own). Swagger UI: `http://127.0.0.1:8000/docs`.

```bash
pip install fastapi uvicorn
# from the repository root
python -m uvicorn egx_mi.nlp.evaluation_layer.api:app --app-dir src --host 127.0.0.1 --port 8000
# (with the package installed: python -m egx_mi.nlp.evaluation_layer.api)
```

Paths come from environment variables: `EGX_FEEDBACK_REPOSITORY` (JSONL; in-memory when unset),
`EGX_CORRECTION_TICKETS`, `EGX_CORRECTION_QUEUE`, `EGX_CORRECTION_RESPONSES`, `EGX_ALIAS_REFERENCE`,
`EGX_PROMPT_REGISTRY`. The other reference
files of a batch run (`EGX_TRADING_CALENDAR`, `EGX_OFFICIAL_HOLIDAYS`, `EGX_COMPANY_MASTER`, `EGX_RESOLVER_ALIASES`,
`EGX_RESOLVER_COMPANIES`, `EGX_DECISION_CUTOFF`) give the same results as the batch run. Examples: `api/examples/`.

| Endpoint | Purpose |
|---|---|
| `GET /health` | service and configuration status |
| `POST /v1/evaluation/evaluate` | G1-G8, Schema 01 and decision for one article output |
| `GET /v1/evaluation/guardrail-results/{article_id}` | stored Schema 01 (`guardrail`, `status`) |
| `POST /v1/evaluation/analyze` | Error Analysis (B) |
| `POST /v1/evaluation/route` | branch, Evaluation Feedback (Schema 02) and the two paths, nothing stored |
| **1 Immediate Correction** | |
| `GET /v1/feedback/immediate/tickets` | tickets by status (default `PENDING`), without text |
| `GET /v1/feedback/immediate/tickets/{ticket_id}` | complete ticket (Schema 03) **with the article text** |
| `POST /v1/feedback/immediate/responses` | response of NLP Level 1; evaluates the article again (`evaluate=false`: record only) |
| `POST /v1/feedback/immediate/tickets/{ticket_id}/re-evaluate` | evaluate a recorded response |
| `GET /v1/feedback/immediate/tickets/{ticket_id}/history` | responses and their results |
| **2 Long-term Improvement** | |
| `GET /v1/feedback/long-term/records` | Schema 04 by article, guardrail, category, bucket, code, version, resolution and verification status |
| `GET /v1/feedback/long-term/patterns` | recurring problems, root causes, correction results |
| **Other** | |
| `POST /v1/feedback/packet` | v1.2 packet (deprecated) |
| `POST /v1/feedback/loop1` | record an evaluated article; REVIEW opens its ticket and long-term record |
| `GET /v1/feedback/loop1/{request_id}` | v1.2 queue status (deprecated) |
| `GET /v1/feedback/records` | repository records (`kind`, `lineage_id`, `article_id`, `limit`, `offset`) |
| `GET /v1/feedback/records/{record_id}` | one record |
| `GET /v1/feedback/units` | search evaluated units: article, company, event, error code / category / origin, guardrail, route, decision, model and prompt version, correction and verification status, finding type, article decision, Level 2 status, dates |
| `GET /v1/feedback/statistics` | frequencies, distinct articles and rates for the same filters |
| `GET /v1/feedback/articles/{article_id}/history` | original prediction, attempts, corrected predictions, outcome |
| `GET /v1/feedback/loop2/patterns` | patterns stored by earlier analyses |
| `POST /v1/feedback/loop2/analyze` | Loop 2 pattern analysis |
| `GET /v1/feedback/loop2/candidates` | patterns routed to an improvement target |
| `POST /v1/feedback/loop2/prompt-proposal` | Component G proposal (409 if the pattern is not a G target) |
| `POST /v1/feedback/loop2/training-dataset` | Component H dataset preparation and validation (never trains) |

No endpoint runs model inference or training; article text is returned by one endpoint only, the
complete ticket (elsewhere `<redacted>`). The service binds
127.0.0.1 and has no authentication: it is not for public deployment.

## Configuration

| Key | Purpose |
|---|---|
| `active_schema_profile: llm_poc_numeric` | the official Loop Direct contract (the only profile) |
| `input_provenance.rejected_model_markers` | model-id markers that are never evaluated |
| `guardrails.G1_schema.generation_completeness`, `G2_target_grounding.evidence_attribution`, `G4_independent_signals.comparable_opposite_direction` / `unexplained_disagreement` (v1.4), `decision.article_release_protection` | v1.2 rules, each can be switched off (section Conservative validation) |
| `guardrails.G1_schema.laya_required` | Laya policy switch (default `false`) |
| `guardrails.G2_target_grounding` | `require_alias_in_text`, `mention_matching` (ticker cues, window) |
| `guardrails.G3_evidence_grounding` | `pass_levels`, `approx_min_coverage` |
| `guardrails.G5_financial_logic` | disabled (deferred) |
| `guardrails.G6_confidence` | `min_confidence` (provisional), `calibration: none` |
| `guardrails.G7_temporal_and_duplicates` | `session_cutoff_local`, `market_timezone`, `date_only_policy` |
| `trading_calendar` | `source` (`none` or `csv`), `csv_path`, `official_holidays_csv`, `ranking_cutoff`, `session_hours` |
| `decision` | unrecoverable codes, `max_correction_attempts` (<= 2), Level-2 policy |
| `feedback_layer` | `enabled`, `min_pattern_occurrences` (provisional), `correction_timeout_s`, `correction_capabilities` per model |
| `feedback_layer.loop2` | pattern thresholds (provisional), `version_specific_ratio`, `release` policy, accepted training label sources |

## Integration

- **NLP team (Level 1).** Deliver articles and extraction records as above.
  - `article_id` must match across all files.
  - `published_at` must carry a UTC offset.
  - Put model provenance in the extraction envelope; it is recorded and never validated, so the layer is
    model-agnostic.
  - Never mark a simulated or transformed output as `provenance.kind: real`.
- **NLP team (Level 2).** Read events from `level2_input.jsonl` only, and `article_release.jsonl` for articles without rows.
  - Every record is PASS, released and unique by `packet_id`.
  - Use `run_id` + `packet_id` as the key, and `evaluation_id` to trace a record back to the audit log.
- **Quant team.**
  - `effective_trade_date` follows the decision cutoff.
  - Confirm the 14:30 cutoff vs the actual close (13:30 in Ramadan).
  - The 13 PoC articles concerned carry `published_after_session_close`.
- **Data team.** Supply the alias reference, the Company Master resolver and the trading calendar, plus the verified
  holiday list.
  - The v0.7 reference files and the proposed corrections are handed off outside the repository.
  - Do not replace the database alias table with the curated file; add the verified rows.

## Assumptions that need confirmation

1. **Laya required or optional** for event units (currently optional; `laya_required`). Owner: NLP lead.
2. **Decision cutoff 14:30 all year** vs the actual session close. Owner: Quant Layer.
3. **The 18 verified 2021–2022 holidays** come from press reports of EGX announcements; confirm them against EGX
   circulars before writing them to the database. Owner: Data team.
4. **G6 threshold 0.5** is provisional. Calibration needs human labels.
5. **Company Master validity windows.** Several historical names and tickers are unresolved (see the handoff).
6. **Pipeline completeness.** The JAIS pipeline does not emit it yet. Until it does, every empty output stays REVIEW and hidden event loss is known only from offline
   trace analysis (v1.0: 43 of 271 generated articles had at least one attribution-failure drop, offline-derived).
   Owner: NLP lead + JAIS owner.
9. **v1.2 policies** (evidence references, comparable-sentiment rule, holding unverified empty outputs) are conservative
   defaults, not calibrated. Owner: NLP lead.
8. **Loop 2 thresholds** (`pattern_min_distinct_articles` 3, `version_specific_ratio` 2.0) and the release policy are
   provisional. Owner: NLP lead.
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

`test_auto_correction.py` covers v1.7 with mock corrections: no human route, destinations, the two-attempt limit, answers that
are no attempt, article rejection and protection, restart. `test_unified_feedback.py` covers v1.3 with mock responses: the schemas, the three branches, tickets, responses with and
without inference, attempt limits, persistence, long-term patterns, G / H input, API and batch equality.
`test_evidence_and_article_release.py` covers the v1.2 rules (46 synthetic or shortened real cases with decisions fixed in
advance, release protection, Loop 1, Loop 2, API). `test_correction_persistence.py` covers corrections reaching Level 2, restart and replay, retrieval and API / batch equality.
`test_contextual_attribution.py` covers the v1.9 G2 context rules and market lists. `test_g4_cross_signal.py`, `test_g4_policies.py` and
`test_g4_advisory.py` cover G4. `test_external_contracts.py` covers the two external output contracts.
The other tests live in `test_evaluation_layer.py`, with one class per area:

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
| `TestErrorTaxonomy` | every emitted code catalogued, six categories, multiple root causes, unknown codes |
| `TestErrorAnalysisAndRouting` | root-cause narrowing, every route, priority rules, E6 patterns, hidden-loss metadata |
| `TestFeedbackPacket` | packet schema, constraints, no predetermined values, tamper validation |
| `TestFeedbackLoop1` | correction lifecycle, stopping conditions, regressions, same-model enforcement, budget, audit |
| `TestFeedbackRepositoryAndIsolation` | unverified records, synthetic refusal, persistence of the budget, Level 2 isolation |
| `TestGenerationFailuresAndCompleteness` | failure classes, completeness contract (failure vs legitimate vs undetermined) |
| `TestFeedbackLoop2` | patterns, denominators, thresholds, versions, trends, synthetic exclusion, improvement routing |
| `TestComponentGAndRelease` | proposals, candidate registry, simulated -> pending, validation set, release rules, rollback |
| `TestComponentH` | eligibility rejections, temporal split, leakage, dataset manifest, blocked training |
| `TestEvaluationFeedbackAPI` | every endpoint (TestClient), validation, no article text, pending-external flow |
| `TestEndToEndFeedbackIntegration` | batch run -> repository -> Loop 2, Level 2 PASS-only |

Shared builders are in `el_helpers.py` (fixtures in `conftest.py`). Inputs are built in code or in `tmp_path`; the
only file fixture is `fixtures/g2_mention_reference_TEST.csv`, a small test copy of the alias reference.

They check the rules as specified. They do not establish real-world NLP accuracy.
