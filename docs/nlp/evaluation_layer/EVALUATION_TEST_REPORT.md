# Evaluation Layer: test report (22 Dec 2026)

Environment: Windows 11, Python 3.12 (pytest 9.2.0, PyYAML 6.0.4, pandas, openpyxl 3.1.5), RTX 4060 8 GB, Ollama.

## Automated tests
| Command | Result |
|---|---|
| `python -m pytest -q tests/nlp/evaluation_layer` | **57 passed** |
| `python -m pytest -q --ignore=tests/models` (core suite, as CI runs it) | **110 passed, 8 skipped**. The skips already existed and are unrelated. |
| `ruff check src tests --select E9,F63,F7,F82` (CI lint) | All checks passed |

No test was deleted, skipped or weakened.

Coverage of the required edge cases (`test_guardrails_and_decisions.py`, `test_metrics_config_reporting.py`, `test_integration_cli.py`):

| Case | Expected | Test |
|---|---|---|
| confidence −1, 6, 2.5, `True`, NaN, +Inf, `"0.7"` | G1 `invalid_range`, G6 not evaluated, REVIEW, D6 = null | `test_invalid_confidence_is_schema_failure` (7 cases) |
| Invalid category (time_horizon, impact_scope, event_type) | `invalid_category`, REVIEW | `test_invalid_category` |
| Invalid model JSON | `invalid_model_json`, REVIEW | `test_invalid_model_json_is_recoverable`, integration |
| Malformed input JSONL, corrupted YAML config | CLI exit 2 / `ConfigError` | `test_cli_exit_codes`, `test_corrupted_config`, 7 invalid overrides |
| Duplicates (same packet twice, same company twice in an event) | first kept, repeat REJECT | `test_duplicate_packet_rejected_first_kept`, `test_same_company_twice_in_event` |
| Empty data | no reports; ratios null | `test_empty_input`, `test_label_free_metrics_empty` |
| Zero denominators | null, never a division error | `test_ratio_zero_denominator` |
| Contradictions: polarity/intensity, Laya label vs probabilities, gain cue vs negative polarity | correct error codes | three tests |
| Laya–Qwen opposite direction | flag only, PASS, prediction unchanged | `test_laya_qwen_conflict_is_flag_not_rejection` |
| Missing article_id; look-ahead; future date; after cutoff; unparseable date | REJECT `invalid_data` | `test_missing_article_id…`, `test_temporal_rules` |
| Correction budget used up | REJECT `unresolved_prediction` | `test_budget_exhausted_becomes_unresolved_reject` |
| High confidence does not rescue a failed check | REVIEW | `test_low_confidence_never_overridden…` |
| Missing mandatory input | REVIEW `incomplete_evaluation` (not PASS) | `test_missing_mandatory_input_is_not_a_pass` |
| Report format failure | only Excel fails; JSON/CSV/MD written | `test_report_failure_is_isolated` |
| Secrets and article text in logs | redacted / omitted | `test_audit_redacts_secrets_and_article_text` |
| Metric formulas | hand-calculated values (macro-F1 0.389, ECE 0.3, …) | `test_classification_report_by_hand`, `test_ece_by_hand`, `test_label_free_metrics_by_hand`, `test_label_based_metrics` |

Example reports (`examples/output/evaluation_reports.json`) validate against
`schemas/guardrail_evaluation_report.schema.json` with 0 errors. This was a one-off check with `jsonschema`, which is not a project dependency.

## Real end-to-end run
Command:
```
python scripts/nlp/run_evaluation_layer_smoke.py --news <demo>/data/raw/post_feb_2022_all_news_with_bodies.json \
    --companies <demo>/data/raw/egx_companies.csv --n 50 --seed 42 --out data/interim/evaluation_layer_e2e
```
Flow: Al Mal article file → **Entity Layer** (the repository's alias-exact rule, `entity_linking.normalize`) →
**NLP Level 1** (qwen3.5:9b-q4_K_M via Ollama: temperature 0, top_k 1, seed 42, `think` off, JSON-schema output,
first 700 words, num_predict 900) → **Evaluation Layer**.

- **Smoke run:** the first 6 sampled articles, which also form part of the 50. Result: 5 packets, PASS 4 and REVIEW 1 (truncated JSON). 3 articles had no events.
- **Main run:** **50 unique real articles** in total (cap 70, never exceeded; the harness refuses more). 26,664 full-text articles were shuffled with seed 42. The harness scanned 1,200 of them in that order to find 50 with a linked company.
- **Article IDs (seed 42):** 1190158, 1265814, 1266246, 1271868, 1198797, 1314764, 1235583, 1277390, 1272343, 1287987, 1194376, 1214862, 1272734, 1250076, 1196471, 1297145, 1247137, 1197712, 1300723, 1292491, 1194038, 1287608, 1232516, 1262950, 1259785, 1285329, 1294050, 1250434, 1240984, 1292165, 1304351, 1203632, 1297132, 1313690, 1218483, 1263572, 1203242, 1269955, 1265931, 1220793, 1201701, 1317737, 1271158, 1298338, 1317708, 1307539, 1271879, 1248795, 1271140, 1247047.

Results (label-free, **not accuracy**; no human labels were used):

| Measure | Value |
|---|---|
| Qwen calls / call errors | 50 / 0; mean 11.2 s, median 8.6 s, max 28.2 s; 562 s in total |
| Articles with no extracted event | 20. Laya was not run, so these give no packet. |
| Packets evaluated | 50, from 30 articles |
| PASS / REVIEW / REJECT | **26 / 24 / 0** (0.52 / 0.48 / 0.00) |
| Records sent to Level 2 | 26 (article coverage 12/50 = 0.24) |
| Output validity (G1) | 31/50 = 0.62 |
| Evidence grounding (G3) | 29/35 = 0.83 |
| Financial-logic violations (G5) | 0/31; 2 `description_numbers_not_in_article` flags |
| G6 low confidence | 0. Confidence mean 0.93, min 0.65 |
| G7 temporal | 50/50 pass |
| G4 Laya–Qwen | not evaluated (no Laya output) |
| Errors | `invalid_model_json` 15, `evidence_not_in_article` 6, `missing_affected_companies` 4 |

What the run showed:
1. **15 of 50 Qwen answers were cut off** at the 900-token output limit (about 3,000 characters, unterminated JSON). G1 caught every one, and they went to REVIEW. This is an upstream setting, not an evaluation problem. The task excluded tuning, so it was left as is.
2. **6 evidence passages were not verbatim** and 4 events had no affected company. These are recoverable, so REVIEW.
3. **Confidence is high and narrow** (0.65–0.99). With no calibration, the provisional 0.5 threshold never triggered. This supports the open G6 item.
4. **Harness defect found and fixed during the run.** Some `publication_date` values carry a full timestamp. The first evaluation pass turned them into invalid strings, and G7 correctly rejected 15 packets for a missing effective_trade_date. After the harness fix, the layer was re-run on the same cached Qwen outputs, so no extra model calls were made. The numbers above are from the corrected run. The first harness attempt also crashed on that date; it now passes unreadable values through to G7 instead of inventing one.

Limits of this run:
- Laya was not run, because its model is not on this machine and downloading models was out of scope. D7–D9 are therefore null and G4 was not evaluated.
- Company IDs are tickers, because no `EGXCO_` master is available offline. The Entity Layer rule ran on a CSV instead of PostgreSQL, since the database was not running.
- The Qwen prompt is a labelled smoke-test prompt, not the team's production extraction prompt, which lives in a notebook outside git.
- effective_trade_date was derived by the 14:30 rule without a trading calendar.

Outputs are in `data/interim/evaluation_layer_e2e/` (git-ignored): `sample_ids.json`, `articles.jsonl`, `extractions.jsonl`,
`reports/{evaluation_reports.json,csv,xlsx, evaluation_metrics.json, evaluation_report.md, level2_input.jsonl, audit_log.jsonl}`.
