# Evaluation Layer: architecture mapping

Sources read before coding:
- *EGX Insight Architectural Diagrams*, 30 Nov 2026, status "Proposed design", Figures 1–3 (pages 5, 7–8, 10–12).
- Microsoft Loop workspace "GB Market Intelligence", read only, 22 Dec 2026. Pages: "Expected Output from the LLM", "Expected Output from Qwen2.5-1.5B-Instruct", "Expected Qwen Output" and "Falcon 7B pilot | Four call structures and selection".
- Repository `main` at `f984c51`: `src/egx_mi/nlp/` (README, guardrails.py, evaluation.py, review.py, entity_linking.py, sentiment/base.py), migration `V4__news_and_nlp.sql`, `docs/architecture/README.md` and CONTRIBUTING.md.
- Branch `origin/feat/laya-sentiment-pipeline` (b9f1a28, not merged): `docs/nlp/laya/output_schema.md`, `config/nlp/laya.yaml` and `src/egx_mi/nlp/laya/loader.py`.

The owner chose the contract on 22 Dec 2026: **the layer evaluates the 9D Prediction Packet of Figure 3**. It does not evaluate the relevance-score/scope outputs of the earlier Phase 2–4 research.

## Components

| Architecture element | Responsibility | Input | Output | Dependencies | Location | Tests | Integration point |
|---|---|---|---|---|---|---|---|
| Prediction Packet | Carries the 9D vector plus evidence, IDs, timestamps, versions and attempt counter | Upstream records | `PredictionPacket` | none | `contracts.py` | all | Built by adapters |
| Record Integration (Fig. 2) | Joins Laya and Qwen by article_id and company_id. Keeps both values and resolves nothing. | Articles, Qwen JSON, Laya JSONL | Packets | `entity_linking.normalize` (via run.py) | `adapters.py` | `test_integration_cli.py` | Reads Level 1 files |
| A: G1 Schema & output | JSON validity, required fields, types, labels, ranges and probabilities | Packet | `GuardrailResult` | config profile | `guardrails.py::g1_schema` | 20+ cases | |
| A: G2 Target grounding | Company in the Entity Layer candidates, in the company master and named in the text | Packet + ctx | Result | aliases, master (optional) | `g2_target_grounding` | yes | `article_companies` candidates |
| A: G7 Timestamps & duplicates | Valid and non-future timestamps, decision cutoff, 14:30 Cairo session rule, duplicate packets, same story at another article | Packet + ctx | Result | `zoneinfo` | `g7_temporal_and_duplicates`, `pipeline.find_duplicates` | yes | Same rule as the repo ("news after 14:30 Cairo counts for the next trading day") |
| B: G3 Evidence grounding | Evidence is a verbatim passage of the article and long enough | Packet | Result | | `g3_evidence_grounding` | yes | |
| B: G4 Independent signals | Compares Laya and Qwen direction and only flags differences | Packet | Result (flag) | | `g4_independent_signals` | yes | No cross-model correction |
| B: G5 Financial logic | Profit/loss direction against polarity, negation, mixed signals, numbers in the description | Packet | Result | cue lexicon (config) | `g5_financial_logic` | yes | |
| C: G6 Confidence | Threshold on the extraction confidence (provisional), uncalibrated | Packet | Result | config | `g6_confidence` | yes | |
| D: G8 Monitoring | Logs every prediction, result, error, attempt, decision and version | All | JSONL audit | | `audit.py`, `pipeline.py` | yes | `audit_log.jsonl` |
| Guardrail Evaluation Report | Per-packet results, errors, severity, fields, evidence, confidence, correctable flag, attempts and status | Results | `GuardrailEvaluationReport` | | `contracts.py`, `pipeline.py` | yes | `evaluation_reports.json` |
| Decision (PASS/REVIEW/REJECT) | Deterministic rules | Results + attempts | Decision + reason type | config `decision` | `decision.py` | yes | `level2_input.jsonl` = Level 2 input |
| Human-annotated evaluation (Fig. 2, offline) | Precision, F1, macro-F1, event and company accuracy, calibration | Reports + human labels | metrics | `human_labels` shape | `metrics.py::label_based_metrics` | hand-calculated | `human_labels` table columns |
| Independent-validation metrics (Fig. 3) | Output validity, coverage, financial-logic violations, latency, calibration | Reports | metrics | | `metrics.py` | yes | |
| Reporting | JSON, CSV, Excel, Markdown | Reports + metrics | files | pandas and openpyxl (Excel only) | `reporting.py` | yes | |
| CLI | File-to-file run | Paths | Exit code and files | | `run.py` | yes | `python -m egx_mi.nlp.evaluation_layer.run` |
| Feedback Layer, Loop 1, Loop 2 | Correction, retraining and prompt optimisation | | | | **not implemented (excluded)** | | REVIEW is terminal |

## Decisions and conflicts the team should confirm

1. **Contract choice.** The task prompt described the NLP output as `relevance_score` 0–5 plus `scope` from the frozen Phase 4 candidates (Qwen sequential + P7, Qwen independent + P7, H3 Qwen + Gemma review + P7). That contract is in neither the architecture nor the repository. The owner chose the 9D packet. As a result, **P7 and the three frozen candidates are not used by this layer.** P7 is a relevance/scope rule, and the 9D packet has no relevance or scope field, so it is neither applied nor turned into a rejection rule.
2. **H3 versus the architecture.** Figure 3 states "no cross-model correction, no correction adapter and no additional fallback model". H3, where Gemma reviews Qwen's scope, would break that rule if it were placed in Level 1. G4 here only compares signals.
3. **Five validations against eight guardrails.** Figure 2 lists five validations (structural, semantic, entity, temporal, consistency/dedup). Figure 3 lists G1–G8. They map as follows: structural→G1, semantic→G3+G5, entity→G2, temporal→G7, consistency/dedup→G7 duplicates + G4 Laya–Qwen comparison.
4. **Outcome names.** Figure 2 says validated/flagged/rejected and Figure 3 says PASS/REVIEW/REJECT. This code uses PASS/REVIEW/REJECT. Figure 2's "flagged proceed only if an explicit policy allows it" is the config switch `decision.allow_review_to_level2` (default false).
5. **Three Loop schemas disagree:**
   - "Expected Qwen Output" (Qwen3.5-9B pilot): 14 event types, categorical intensity, `relation`, `impact_subject`, horizon includes `unclear`.
   - "Expected Output from the LLM": 13 different event types, `event_status`, numeric intensity 0–1, firm-level only.
   - "Qwen2.5-1.5B" page: an older variant with `short_summary`.

   Both current ones are config profiles (`qwen35_9b_pilot` default, `llm_poc_numeric`). The team must name the final one.
6. **Impact-subject codes.** Loop says "18 impact subjects below", but the list is not on the page. D4 is checked for format only until the list is supplied.
7. **G6 thresholds.** The architecture requires experimentally validated thresholds and none exist. `min_confidence: 0.5` is provisional, and no calibrator is fitted (`calibrated_confidence` equals the raw value and is flagged uncalibrated).
8. **Laya.** Laya exists only on the unmerged branch `feat/laya-sentiment-pipeline`. The adapter follows that branch's `output_schema.md`. It is not merged here.
9. **Qwen event extraction is not in the repository.** Loop refers to a Colab notebook (`FINAIRA_Qwen35_Colab_V1_vs_V4.ipynb`) that is not in git. The end-to-end harness therefore uses a clearly labelled smoke-test prompt.
10. **Laya is article-level and Qwen is company-level.** Loop says Laya's article-level sentiment "must not be overwritten" by Qwen's. G4 compares them only as a signal, with that difference recorded in `details.levels`.
11. **Branch name.** CONTRIBUTING asks for `<type>/<desc>`. The branch is named `evaluation-layer` as the task required.
12. **Existing `src/egx_mi/nlp/guardrails.py`.** This older sentiment-model guardrail file is used by `run_sentiment.py` and is left unchanged. The new layer sits beside it in `src/egx_mi/nlp/evaluation_layer/`. Merging the two is a team decision.
