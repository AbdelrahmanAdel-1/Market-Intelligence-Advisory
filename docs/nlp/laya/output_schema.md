# Laya output schema

## Canonical output

`data/processed/nlp/laya/final_article_sentiment.jsonl` contains one record per
article. Existing records retain these fields:

| Field | Type | Meaning |
|---|---|---|
| `article_id` | string/integer | Source article identifier; unique in the output |
| `company_ids` | array | Associated companies |
| `source`, `url` | string | Source metadata |
| `published_at` | string/null | Original publication timestamp |
| `effective_trade_date` | string/null | Trading-date eligibility field |
| `sentiment_positive_probability` | number | Aggregated positive probability |
| `sentiment_negative_probability` | number | Aggregated negative probability |
| `sentiment_neutral_probability` | number | Aggregated neutral probability |
| `predicted_sentiment` | enum | `positive`, `negative`, or `neutral` |
| `aggregation_method` | string | Production method: `token_count_weighted_mean` |
| `chunk_count` | integer | Number of article chunks |
| `model_id`, `model_version` | string | Model identity and version |
| `prompt_version` | string | Prompt version, currently `laya-sentiment-v1` |
| `processing_status` | string | Processing state; successful records use `success` |

The existing output also contains aggregation diagnostics for reproducibility.
Those diagnostics are not LTR features.

## Intermediate files

- `laya_processed_articles.jsonl`: normalized article records
- `laya_chunks.jsonl`: lossless sentence-aware chunks
- `chunk_predictions.jsonl`: validated chunk-level predictions
- `failed_chunks.jsonl`: retry/failure records
- `laya_processing_report.json`, `inference_report.json`, and
  `aggregation_report.json`: execution reports

All three probabilities must be finite, lie in `[0, 1]`, and sum to
approximately one. Successful article IDs must be unique and have a valid
classification. LTR receives only the three selected probability fields.
