# Laya sentiment pipeline

This pipeline performs article-level multilingual sentiment inference with
`convaiinnovations/laya-multilingual` for the EGX Insight news dataset. It is
independent of the Qwen event-extraction pipeline.

## Execute

Run from the repository root in PowerShell:

```powershell
python scripts/nlp/run_laya.py --resume
```

The canonical final output is:

```text
data/processed/nlp/laya/final_article_sentiment.jsonl
```

The input is `data/exports/direct_poc_news_complete.json`. The pipeline uses
the configured prompt at `prompts/nlp/laya/sentiment.txt`, preserves the
existing sentence-aware 700/760-token chunking, and aggregates probabilities
with token-count weighting.

Use `--resume` to reuse validated preprocessing and completed chunk
predictions. Use `--full-rebuild` only when a deliberate rebuild is required;
it backs up existing pipeline artifacts and may require expensive inference.

Reports and intermediate outputs are stored under
`data/processed/nlp/laya/`. Checkpoints, failures, logs, and backups are under
`data/interim/nlp/laya_raw/`.
