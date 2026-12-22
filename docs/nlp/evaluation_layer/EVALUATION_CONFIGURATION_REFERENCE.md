# Evaluation configuration reference

File: `config/nlp/evaluation_layer.yaml`, loaded and validated by `config.py::load_config`. A bad file raises
`ConfigError`, and the CLI exits with code 2. Each run records `config_version` and a 16-character SHA-256 `config_hash`.
**Any change to a value is a new `config_version`.** This follows the repo rule that "changing a prompt, checkpoint or
threshold = a new version".

| Key | Default | Provisional | Meaning |
|---|---|---|---|
| `active_schema_profile` | `qwen35_9b_pilot` | yes | Which Loop schema the extraction follows. The other profile is `llm_poc_numeric`. |
| `schema_profiles.<p>.event_types` … `relations` | per Loop | | Allowed values. `null` means the field is not part of this profile. |
| `schema_profiles.<p>.impact_subjects` | `null` | yes | `null` means codes are format-checked only (the Loop list is missing) |
| `schema_profiles.<p>.sentiment_intensity_kind` | categorical / numeric | | |
| `schema_profiles.<p>.required_event_fields`, `required_company_fields` | per Loop | | |
| `schema_profiles.<p>.empty_companies_allowed_for` | `[external_impact]` | | |
| `schema_profiles.qwen35_9b_pilot.intensity_numeric_map` | 0 / 0.33 / 0.66 / 1 | yes | Ordinal code for D2 only |
| `guardrails.<G>.enabled` | true | | A disabled guardrail reports `not_evaluated` |
| `guardrails.<G>.mandatory` | G1, G2, G3, G5, G6, G7 true | | G4 and G8 **cannot** be mandatory, and G8 cannot be disabled (validated) |
| `G1_schema.probability_sum_tolerance` | 0.02 | yes | |
| `G2_target_grounding.require_alias_in_text` | true | | Only used when aliases are supplied |
| `G3_evidence_grounding.match_mode` | `whitespace_normalized` | | or `exact` |
| `G3_evidence_grounding.min_evidence_chars` | 15 | yes | |
| `G4_independent_signals.conflict_blocks_pass` | false | | true turns an opposite direction into a blocking error |
| `G5_financial_logic.positive_cues`, `negative_cues`, `negation_cues` | small Arabic lexicon | yes | Negation is matched on whole words |
| `G6_confidence.min_confidence` | 0.5 | **yes** | No experimentally validated threshold exists yet |
| `G6_confidence.calibration` | `none` | | No calibrator is fitted |
| `G7_temporal_and_duplicates.market_timezone` / `session_cutoff_local` | Africa/Cairo / 14:30 | | Repo rule |
| `G7_temporal_and_duplicates.assume_timezone_if_missing` | Africa/Cairo | | |
| `G7_temporal_and_duplicates.require_effective_trade_date` | true | | |
| `G7_temporal_and_duplicates.flag_cross_article_duplicates` | true | | |
| `decision.max_correction_attempts` | 2 | | From the architecture (Loop 1 budget) |
| `decision.unrecoverable_error_classes` | `[E5]` | | |
| `decision.unrecoverable_error_codes` | missing_article_id, duplicate_packet, invalid_input_json | | |
| `decision.allow_review_to_level2` | false | | Figure 2's "explicit policy" switch |
| `reporting.formats` | json, csv, xlsx, md | | Excel needs `openpyxl` (not a core dependency). A failure is reported and the other formats are still written. |
| `reporting.redact_keys` | password, token, dsn, … | | Never logged |

Overrides in code: `load_config(path, overrides={...})` deep-merges a dict and validates it again. On the CLI, `--profile`
switches the schema profile. Threshold optimisation, automatic rule updates and automatic model switching are deliberately absent.
