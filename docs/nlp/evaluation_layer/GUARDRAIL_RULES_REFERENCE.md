# Guardrail rules reference

A failure in a **mandatory** guardrail blocks PASS. `not_evaluated` means needed input was missing.
It is never counted as a pass: a mandatory guardrail left `not_evaluated` leads to REVIEW (`incomplete_evaluation`).
Error classes follow the architecture taxonomy: E1 structural, E2 entity/target, E3 semantic/financial,
E4 reliability, E5 data/temporal, E6 systematic (E6 is reserved for Loop 2 pattern analysis and is not produced here).

## A — Structural & Data
### G1 Schema & output (mandatory)
| Code | Class | Correctable | Rule |
|---|---|---|---|
| `invalid_model_json`, `model_output_not_object`, `missing_events`, `events_not_list`, `missing_model_output`, `event_not_object`, `company_not_object` | E1 | yes | The model output cannot be read as the schema |
| `missing_required_field` | E1 | yes | A profile `required_event_fields` / `required_company_fields` entry is absent or null |
| `invalid_category` | E1 | yes | Value not in the profile list (event_type, event_status, time_horizon, impact_scope, news_type, relation, polarity, intensity, impact_subject when a list is configured) |
| `invalid_type` | E1 | yes | Empty or non-string evidence/description, non-string company_id, impact_subject not a list of snake_case codes |
| `invalid_range` | E1 | yes | Confidence or numeric intensity is not a finite number in [0, 1]. bool, NaN, ±Inf and numeric strings are rejected. |
| `duplicate_values` | E1 | yes (minor) | Repeated impact_subject code |
| `duplicate_company_in_event` | E1 | yes | The same company_id listed twice in one event |
| `missing_affected_companies` | E1 | yes | No affected company, unless the event type is in `empty_companies_allowed_for` |
| `polarity_intensity_mismatch` | E1 | yes | Categorical: neutral ⇔ `not_applicable`. Numeric: neutral ⇒ 0.0; positive/negative ⇒ > 0.0 |
| `missing_probability`, `invalid_probability` | E1 | yes | Laya probability absent, or not finite in [0, 1] |
| `probabilities_do_not_sum_to_one` | E1 | yes | \|p⁺ + p⁻ + p⁰ − 1\| > `probability_sum_tolerance` |
| `label_probability_mismatch`, `invalid_label` | E1 | yes | `predicted_sentiment` ≠ argmax of the probabilities, or not an allowed label |
| `laya_not_successful` | E1 | yes | `processing_status` ≠ `success` |
| `missing_article_id`, `invalid_input_json`, `article_id_mismatch` | E5 | **no** | Invalid input data, giving REJECT |

### G2 Target grounding (mandatory)
| Code | Class | Rule |
|---|---|---|
| `company_not_in_candidates` | E2 | company_id is not among the Entity Layer candidates for the article |
| `unknown_company_id` | E2 | Not in the company master (only checked when one is supplied) |
| `company_not_mentioned` | E2 | None of the company's aliases (normalised with `entity_linking.normalize`) appears in the article |

All three are recoverable (REVIEW), following Figure 3 ("repairable company attribution").
If no candidates, master or aliases are supplied, G2 is `not_evaluated`.

### G7 Timestamps & duplicates (mandatory)
| Code | Class | Correctable | Rule |
|---|---|---|---|
| `invalid_published_at` | E5 | no | Missing or not ISO-8601 |
| `published_in_future` | E5 | no | published_at > run time |
| `after_decision_cutoff` | E5 | no | published_at > decision cutoff (temporally ineligible) |
| `missing_effective_trade_date` / `invalid_effective_trade_date` | E5 | no | |
| `effective_date_lookahead` | E5 | no | effective_trade_date is earlier than the earliest eligible session: the Cairo-local publication date, plus one day if the local time is after 14:30. Only this lower bound is checked, because the trading calendar is not available. |
| `duplicate_packet` | E5 | no | Same packet_id seen earlier in the run (the first occurrence is kept) |
| flag `same_story_other_article` | | | Same evidence + company + event type, or the same content_hash, at another article_id |
| flag `available_before_published` | | | collected_at < published_at |

## B — Semantic & Financial
### G3 Evidence grounding (mandatory)
`missing_evidence`, `evidence_not_in_article` (E3, correctable) apply when the evidence is not a verbatim passage of
the article under `match_mode` (`exact` or `whitespace_normalized`). `evidence_too_short` (minor) applies below
`min_evidence_chars`. If no article text is supplied, G3 is `not_evaluated`.

### G4 Independent evaluation signals (never mandatory)
Compares the Laya article-level label (argmax) with the Qwen company-level polarity. The result is a flag
`laya_qwen_opposite_direction` (positive vs negative) or `laya_qwen_neutral_vs_directional`. **Neither value is changed.**
Without Laya, G4 is `not_evaluated`. The flag becomes a blocking E3 error only if `conflict_blocks_pass: true`.

### G5 Financial logic (mandatory)
On the normalised evidence:
- Gain cue only, no negation word, polarity negative ⇒ `financial_direction_contradiction` (E3, correctable).
- Loss/decline cue only, no negation, polarity positive ⇒ the same error.
- Both kinds of cue ⇒ flag `mixed_signals`. A cue plus a negation word (whole-word match) ⇒ flag `negation_present`.
- A number of two or more digits in `event_description` that is not in the article ⇒ flag `description_numbers_not_in_article`.

The cue lists are provisional and in the config.

## C — Reliability
### G6 Confidence (mandatory)
`low_confidence` (E4, correctable) applies when confidence < `min_confidence` (0.5, **provisional**). Calibration is `none`, so
calibrated = raw, reported with `confidence_is_calibrated = false`. High confidence never overrides another failure,
because the decision engine looks at every mandatory guardrail. Laya-only packets: `not_applicable`.

## D — Monitoring
### G8 (never mandatory, always on)
Status `logged`. Writes an audit record for every packet (statuses, error codes, flags, decision, reason, versions,
attempt count). Article text and secret-looking keys are not logged.

## Decision rules
See `decision.py`. In order:
1. Unrecoverable blocking error ⇒ REJECT `invalid_data`.
2. Recoverable errors, and `attempt_count ≥ max_correction_attempts` (2) ⇒ REJECT `unresolved_prediction`.
3. Recoverable errors ⇒ REVIEW `recoverable_error`.
4. A mandatory guardrail not evaluated ⇒ REVIEW `incomplete_evaluation`.
5. Otherwise ⇒ PASS.

REVIEW is terminal, because the Feedback Layer is not implemented. Only PASS enters Level 2 (`allow_review_to_level2: false`).
