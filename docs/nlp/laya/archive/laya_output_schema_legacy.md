# Proposed Laya article-level output schema

One output record represents one article, regardless of the number of linked
companies. Company associations remain separate and are not repeated as
company-specific sentiment predictions. This is a proposed file-level contract;
it does not change PostgreSQL schemas or shared integration contracts.
Each article has at most one final article-level sentiment result. Per-chunk
inference results are separate subordinate records and must not be confused
with that final result. This contract does not assume an existing database table
as the destination.

| Field | Proposed type | Description |
| --- | --- | --- |
| `article_id` | string or integer | Required source article identifier. |
| `published_at` | timestamp or null | Original publication timestamp. |
| `effective_trade_date` | date or null | Source-assigned trading date. |
| `sentiment_positive_probability` | number | Positive-class probability in `[0, 1]`. |
| `sentiment_negative_probability` | number | Negative-class probability in `[0, 1]`. |
| `sentiment_neutral_probability` | number | Neutral-class probability in `[0, 1]`. |
| `predicted_sentiment` | `positive`, `negative`, or `neutral` | Label derived from the selected article-level aggregation. |
| `model_identifier` | string | Model identifier; initial value `convaiinnovations/laya-multilingual`. |
| `model_version` | string or null | Resolved model/package revision when available. |
| `prompt_version` | string | Version of the externalized sentiment question. |
| `processing_metadata` | object | Status, timestamps, chunk counts, aggregation method, token usage, and failure/truncation details as applicable. |
| `processing_status` | enum | Explicit lifecycle state such as `pending`, `in_progress`, `completed`, `failed`, or `incomplete`. |
| `chunk_results` | array | Optional chunk-level outputs keyed by stable chunk index/ID, with token count, probabilities/label when inference succeeded, and per-chunk status/error. These are not article-level predictions. |

Validation should require the article identifier and all three finite
probabilities, check each probability is within `[0, 1]`, and check that their
sum is approximately `1`. Completed article IDs must be unique; every expected
article must have an explicit processing status, including failed and incomplete
articles. Preserve source identifiers and timestamps without deriving them from
company links.

The aggregation method and majority-vote tie policy must be recorded in
processing metadata so results from different experiments remain distinguishable.
