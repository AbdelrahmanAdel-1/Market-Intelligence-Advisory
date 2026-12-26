# Laya methodology

## Input and preprocessing

The pipeline reads `data/exports/direct_poc_news_complete.json`, preserves
article metadata and company associations, and uses `effective_trade_date` for
temporal eligibility. Text is NFC-normalized, bidirectional control characters
are removed, and whitespace is normalized. Financial figures, punctuation,
currency symbols, tables, and the original content are preserved. No
translation, stemming, summarization, or stop-word removal is performed.

## Chunking

The actual Laya tokenizer is used with a 700-token target, 760-token maximum,
zero overlap, and a 100-token short-fragment preference threshold. Chunking is
sentence-aware and lossless. The title appears only in the first chunk;
oversized sentences are split at whitespace boundaries.

## Inference

The approved model is `convaiinnovations/laya-multilingual` and the approved
prompt is `laya-sentiment-v1` from `prompts/nlp/laya/sentiment.txt`. The model
is loaded once per run. Chunks are processed sequentially through
`agent.predict()`, with checkpoint/resume, retries, probability validation, and
truncation failure handling. Article metadata is never passed to the model.

## Aggregation and downstream use

For each article and class, the selected probability is:

`sum(chunk_token_count * chunk_probability) / sum(chunk_token_count)`

The class with the highest aggregated probability is the article prediction.
Equal-weighted mean and majority vote remain available for historical analysis,
but token-count-weighted mean is the production default. The downstream LTR
feature input contains only the three article sentiment probabilities.

`predict_long()` was rejected because it scored below token-weighted chunk
aggregation on the diagnostic validation sample (42% vs. 47% agreement).
