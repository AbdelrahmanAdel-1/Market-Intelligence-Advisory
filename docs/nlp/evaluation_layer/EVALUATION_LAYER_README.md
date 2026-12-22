# Evaluation & Guardrail Layer

The quality gate between **NLP Level 1** (Laya sentiment + Qwen event extraction) and **NLP Level 2** (company-date
features), as in Figure 3 of the EGX Insight architecture. Every Prediction Packet goes through guardrails G1–G8, gets a
Guardrail Evaluation Report and exactly one decision: **PASS** (goes to Level 2), **REVIEW** (recoverable; kept for
people) or **REJECT** (invalid or temporally ineligible data, duplicates, or errors left after the correction budget).

```
articles (+ Entity Layer candidates) ─┐
Qwen event JSON ─────────────────────┼─► adapters ─► Prediction Packets ─► G1…G8 ─► decision ─► reports
Laya article probabilities ──────────┘                                         │            ├─► level2_input.jsonl (PASS)
                                                                                └─► audit_log.jsonl (G8)
```

Not included: the Feedback Layer, Loop 1 (corrections) and Loop 2 (prompt optimisation, fine-tuning, release).
REVIEW is therefore terminal. The layer never changes a prediction and never lets one model correct another.

## Run
```bash
python -m egx_mi.nlp.evaluation_layer.run --articles articles.jsonl --extractions qwen_events.jsonl \
    --laya final_article_sentiment.jsonl --aliases aliases.csv --out data/interim/evaluation_layer/run1
# optional: --labels human_labels.csv  --company-master companies.csv  --decision-cutoff 2026-12-01T14:30:00+02:00
#           --config other.yaml  --profile llm_poc_numeric
```
Exit codes: 0 = done, 1 = a report format failed, 2 = bad config or input.
Small examples are in [`examples/`](examples/).

In Python:
```python
from egx_mi.nlp.evaluation_layer import load_config, evaluate_packets
from egx_mi.nlp.evaluation_layer.adapters import build_packets
cfg = load_config()
reports = evaluate_packets(build_packets(article, qwen_output, laya_record, versions), cfg)
```

## Tests
```bash
python -m pytest -q tests/nlp/evaluation_layer
python -m pytest -q --ignore=tests/models          # core suite, as in CONTRIBUTING
```

## Real end-to-end check (at most 70 articles)
```bash
python scripts/nlp/run_evaluation_layer_smoke.py --news <news.json> --companies <egx_companies.csv> \
    --n 50 --seed 42 --out data/interim/evaluation_layer_e2e
```
This needs a local Ollama server with `qwen3.5:9b-q4_K_M`. Output goes to `data/` (git-ignored).

## Files
| Path | |
|---|---|
| `src/egx_mi/nlp/evaluation_layer/` | contracts, config, adapters, guardrails, decision, pipeline, metrics, reporting, audit, run (CLI) |
| `config/nlp/evaluation_layer.yaml` | thresholds, profiles and decision policy (provisional values marked) |
| `tests/nlp/evaluation_layer/` | unit and integration tests |
| `scripts/nlp/run_evaluation_layer_smoke.py`, `prompts/nlp/evaluation_layer/` | end-to-end harness and its smoke-test prompt |
| `docs/nlp/evaluation_layer/` | this file, mapping, contracts, metrics, guardrails, configuration, test report, summary, schemas, examples |

Open decisions for the team are listed in [EVALUATION_LAYER_ARCHITECTURE_MAPPING.md](EVALUATION_LAYER_ARCHITECTURE_MAPPING.md#decisions-and-conflicts-the-team-should-confirm).
