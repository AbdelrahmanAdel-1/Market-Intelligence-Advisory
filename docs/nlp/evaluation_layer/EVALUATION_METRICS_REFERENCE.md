# Evaluation metrics reference

Implemented in `src/egx_mi/nlp/evaluation_layer/metrics.py`. Every ratio is **null when its denominator is 0**.
"Evaluated" for a guardrail means status ∈ {pass, fail, flag}.

## Label-free metrics (computed on every run)
These describe guardrail outcomes. **They are not accuracy.** A PASS means every mandatory check was met, not that the
prediction is correct. Laya–Qwen agreement is model agreement, not accuracy.

| Metric | Formula |
|---|---|
| pass_rate / review_rate / reject_rate | #decision / #packets |
| output_validity_rate | (#G1 pass + #G1 flag) / #G1 evaluated |
| article_coverage | #articles with ≥ 1 PASS packet / #input articles |
| evidence_grounding_rate | (#G3 pass + #G3 flag) / #G3 evaluated |
| financial_logic_violation_rate | #`financial_direction_contradiction` / #G5 evaluated |
| laya_qwen_direction_agreement_rate | #G4 pass / #G4 evaluated |
| laya_qwen_opposite_direction_rate | #packets flagged `laya_qwen_opposite_direction` / #G4 evaluated |
| per_guardrail.failure_rate | #fail / #evaluated (flag_rate = #flag / #evaluated) |
| level2_records | #packets with `enters_level2` |
| confidence | n, mean, median, min and max of raw extraction confidence |
| latency_seconds | n, mean, median and max of the upstream `latency_s` |
| error_codes, error_classes, flags, reject_reason_types | counts |

## Label-based metrics (only with human labels)
Labels use the `human_labels` shape (`article_id, company_id, is_relevant, label[, event_type]`). Packets are matched
on (article_id, company_id). If several labellers labelled a pair, the first row is used; inter-annotator agreement is a
separate study. Each metric is computed twice: for **all_packets** and for **pass_only** (before and after the gate).

| Metric | Formula |
|---|---|
| company_identification_precision | #matched packets with is_relevant = true / #matched packets with a boolean is_relevant |
| sentiment accuracy | #(human label = D1) / n, over relevant pairs with a valid label and D1 |
| precision_c | TP_c / (TP_c + FP_c), defined as 0 when the class is never predicted |
| recall_c | TP_c / (TP_c + FN_c), null when the class has no support |
| F1_c | 2·P·R / (P + R), defined as 0 when P + R = 0 |
| macro_F1 | mean of F1_c over classes with support > 0 |
| event_type_accuracy | #(human event_type = D3) / #pairs with a human event_type |
| confidence_ece | Σ_b (\|B_b\| / N) · \|acc(B_b) − mean_conf(B_b)\|, 10 equal-width bins, correctness = sentiment correct |

Without labels, the section reports `available: false` with the reason. **Nothing is estimated or invented.**
Hand-checked values are in `tests/nlp/evaluation_layer/test_metrics_config_reporting.py`.
For example, y_true = [pos, pos, neg, neu] and y_pred = [pos, neg, neg, pos] give accuracy 0.5 and macro-F1 (0.5 + 0.667 + 0) / 3 = 0.389.
Confidences [0.9, 0.9, 0.2, 0.2] with correctness [T, F, F, F] give ECE 0.3.

## Metrics named by the architecture that are not computed
| Metric | Why |
|---|---|
| correction_success_rate, overcorrection_rate | They need the Feedback Layer / Loop 1, which is out of scope. Reported as null. |
| cost | No cost source exists. Only latency is reported. |
| Cohen's kappa between labellers | Needs two labellers on the same pairs. Planned in `nlp/evaluation.py`, not done here. |
