# Evaluation Layer: implementation summary

**Branch** `evaluation-layer`, based on `main` at `f984c51`, in a separate clean clone. It is a local commit only and was not pushed.

## What was built
- **Package `src/egx_mi/nlp/evaluation_layer/`:**
  - `contracts.py`: Prediction Packet, Guardrail Result, Guardrail Evaluation Report, PASS/REVIEW/REJECT, error taxonomy E1–E6.
  - `adapters.py`: builds packets from Entity Layer articles, Qwen/LLM event JSON and Laya records.
  - `guardrails.py`: G1–G8.
  - `decision.py`: deterministic decision engine.
  - `pipeline.py`: duplicate detection, guardrails, decision, report and audit.
  - `metrics.py`: label-free and label-based metrics with exact formulas.
  - `reporting.py`: JSON, CSV, Excel and Markdown, generated from each run.
  - `audit.py`: G8 JSONL audit with redaction.
  - `run.py`: the CLI.
- **`config/nlp/evaluation_layer.yaml`:** versioned and hashed, with provisional values listed.
- **Tests:** 57 tests in `tests/nlp/evaluation_layer/`.
- **End-to-end harness:** `scripts/nlp/run_evaluation_layer_smoke.py`, with its labelled prompt in `prompts/nlp/evaluation_layer/`.
- **Docs:** README, architecture mapping, contracts, metrics, guardrails, configuration, test report, this summary, JSON Schemas and illustrative examples.

## Followed from the architecture
- The layer is a quality gate between Level 1 and Level 2.
- Eight guardrails in four sections: G4 only flags, and G8 is logging, not a test.
- Exactly one decision per prediction. Only PASS enters Level 2.
- The REJECT reason distinguishes invalid data from an unresolved prediction.
- High confidence never overrides a failed mandatory guardrail.
- No cross-model correction.
- The look-ahead rule uses 14:30 Cairo, the decision cutoff and future dates.
- At most two correction attempts are counted.

## Not built (excluded by the task)
- Feedback Layer, Loop 1, Loop 2.
- Automatic prompt, threshold or rule optimisation; retraining; model selection or switching.
- Database writes.
- Full-corpus inference.
- New research or prompt optimisation.

REVIEW is terminal.

## Open items for the team
See [the mapping document](EVALUATION_LAYER_ARCHITECTURE_MAPPING.md#decisions-and-conflicts-the-team-should-confirm). The main ones:
1. Which of the three Loop schemas is final.
2. The list of 18 impact-subject codes.
3. Experimentally validated G6 thresholds and a calibrator, which need human labels.
4. Merging Laya (branch `feat/laya-sentiment-pipeline`).
5. A production Qwen extraction module in git. Its output limit truncated 15 of 50 answers in the test.
6. The relevance/scope research (P7, H3) does not fit the 9D contract, and H3 conflicts with "no cross-model correction".
7. Whether the old `nlp/guardrails.py` should be merged into this layer.
