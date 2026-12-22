# Evaluation Layer run report

- Run id: `3ce1a0847961`
- Config: `evaluation-layer-config-v0.1.0-provisional` (hash `00a8dda8a6512521`), schema profile `qwen35_9b_pilot`
- Input articles: 3; packets evaluated: 3

Label-free results describe guardrail outcomes. They are not verified accuracy.

| Decision | Count | Share |
|---|---:|---:|
| PASS | 1 | 0.333 |
| REVIEW | 1 | 0.333 |
| REJECT | 1 | 0.333 |

| Metric | Value |
|---|---:|
| output_validity_rate | 1.000 |
| article_coverage | 0.333 |
| evidence_grounding_rate | 1.000 |
| financial_logic_violation_rate | 0.000 |
| laya_qwen_direction_agreement_rate | 1.000 |
| laya_qwen_opposite_direction_rate | 0.000 |
| level2_records | 1 |

## Guardrails

| Guardrail | Evaluated | Failure rate | Statuses |
|---|---:|---:|---|
| G1 | 3 | 0.000 | pass=3 |
| G2 | 3 | 0.000 | pass=3 |
| G3 | 3 | 0.000 | pass=3 |
| G4 | 3 | 0.000 | pass=3 |
| G5 | 3 | 0.000 | pass=3 |
| G6 | 3 | 0.333 | fail=1, pass=2 |
| G7 | 3 | 0.333 | fail=1, flag=1, pass=1 |
| G8 | 0 | n/a | logged=3 |

## Most common errors

- `effective_date_lookahead`: 1
- `low_confidence`: 1

## Label-based metrics

Not computed: no human labels supplied; nothing is computed or estimated.

Correction success and overcorrection rates: not applicable (Feedback Layer (Loop 1/Loop 2) is out of scope: no corrections are made).
