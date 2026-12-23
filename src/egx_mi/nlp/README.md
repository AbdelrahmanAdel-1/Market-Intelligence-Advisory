# NLP layer

```
news_articles ──► entity_linking.py ──► article_companies
                                              │
                    sentiment/ (transformer or LLM) ◄──┘
                               │
                          guardrails.py ──── failed ──► review_queue ──► review.py ──► human_labels
                               │                                                          │
                               ▼                                                          ▼
                      article_sentiment ──► v_daily_sentiment ──► Model B        evaluation.py
```

| File | Does | Writes to | State |
|---|---|---|---|
| `entity_linking.py` | which companies an article mentions (ticker / Arabic + English names) | `article_companies` | baseline works |
| `sentiment/base.py` | common interface + result validation | | done |
| `sentiment/transformer_model.py` | Arabic transformer classifier | | stub |
| `sentiment/llm_model.py` | LLM prompt (e.g. Qwen) returning JSON | | stub, draft prompt |
| `run_sentiment.py` | scores unscored pairs, runs guardrails, saves | `article_sentiment`, `review_queue` | done (needs a model) |
| `guardrails.py` | trust checks with recorded reasons | `passed_guardrails`, `guardrail_reasons` | first checks, thresholds TODO |
| `review.py` | terminal labelling tool | `human_labels` | done |
| `evaluation.py` | quality vs labels, without labels, and vs market returns | report in `docs/thesis/` | plan + SQL |
| `evaluation_layer/` | Evaluation & Guardrail Layer for Direct Financial News after NLP Level 1 (Record Integration, G1–G8, PASS/REVIEW/REJECT, reports + audit; G5 deferred/disabled; Indirect News outside the PoC). See `docs/nlp/evaluation_layer/README.md` | files (`level2_input.jsonl`, reports, audit, run manifest) | v0.7 Direct-only PoC, provisional thresholds |

Every model version gets a row in `nlp_models`. Exactly one is `is_active = true`; that one
feeds Model B. Changing a prompt, checkpoint or threshold = a new version. Old results are kept.
