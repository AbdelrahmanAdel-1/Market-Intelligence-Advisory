# Evaluation Layer: input and output contracts

Machine-readable schemas: [`schemas/prediction_packet.schema.json`](schemas/prediction_packet.schema.json) and
[`schemas/guardrail_evaluation_report.schema.json`](schemas/guardrail_evaluation_report.schema.json).
Contract version: `evaluation-layer-contract-v0.1.0`.

## Upstream inputs (files, JSON array or JSON Lines)

### 1. Article records (preprocessing + Entity Layer)
These match Figure 2's input metadata, plus the Entity Layer candidates (`article_companies`).

| Field | Required | Notes |
|---|---|---|
| `article_id` | yes | A missing value is invalid data and gives REJECT |
| `article_text`, or `title` + `body` (`clean_title`/`clean_body`, `headline` accepted) | yes for G2/G3 | |
| `published_at` | yes | ISO-8601. Naive values are read as Africa/Cairo. |
| `effective_trade_date` | yes (configurable) | Must not be earlier than the 14:30 Cairo rule allows |
| `collected_at` / `scraped_at` | no | Used as `available_at` |
| `company_ids` / `candidate_company_ids` | yes for G2 | Candidates from the Entity Layer |
| `source`, `url`, `content_hash` | no | `content_hash` feeds the same-story check |

### 2. Event extractions (Qwen/LLM, NLP Level 1 Component 2)
One line per article: `article_id`, `output` (the raw model string or the parsed object), `model_name`, `model_version`,
`prompt_version`, `codebook_version`, `attempt_count` (default 0), `latency_s`.
`output` follows the active schema profile, as defined in Loop "Expected Qwen Output":

```json
{"article_id": "17407", "news_type": "direct",
 "events": [{"event_type": "dividend", "event_description": "...", "impact_subject": [],
             "impact_scope": "firm_level", "time_horizon": "unclear", "confidence": 0.99,
             "evidence_text": "<verbatim Arabic>",
             "affected_companies": [{"company_id": "EGXCO_EGS38191C010", "relation": "direct",
                                     "sentiment_polarity": "positive", "sentiment_intensity": "moderate"}]}]}
```

Both the raw form `{"events": [...]}` and the normalized form are accepted. If the normalized `article_id`
differs from the article's, the packet is rejected as invalid data.

### 3. Laya records (NLP Level 1 Component 1)
These are `final_article_sentiment.jsonl` records from branch `feat/laya-sentiment-pipeline`:
`sentiment_positive_probability`, `sentiment_negative_probability`, `sentiment_neutral_probability`,
`predicted_sentiment`, `model_id`, `model_version`, `prompt_version`, `processing_status`.

### 4. Optional
- Human labels, shaped like the `human_labels` table: `article_id, company_id, is_relevant, label[, event_type]`.
- Company master: a CSV with a `company_id` column.
- Aliases: a CSV with `company_id, alias` columns.
- A decision cutoff, given as an ISO-8601 timestamp.

## Packet construction
- There is one packet per (article, event, affected company). `packet_id` = `<article_id>|e<i>|<company_id>|a<attempt>`.
- An event with no affected companies gives one packet with `company_id = null`. G1 allows this only for `external_impact`.
- `events: []` with a Laya record gives one `article_sentiment` packet. `events: []` without Laya gives no packet, counted as `articles_without_packets`.
- Laya values are attached to every packet of the article. Nothing is corrected or merged across models.

## Output: Guardrail Evaluation Report (one per packet)
These are the fields Figure 3 lists, plus traceability:
- `results[8]`: for each guardrail G1–G8, a `status` (`pass | fail | flag | not_applicable | not_evaluated | logged`), whether it is `mandatory`, plus `errors`, `flags` and `details`.
- `errors[]`: each has `code`, `error_class` (E1–E6), `field`, `message`, `severity` (minor/major/critical), `correctable`, `evidence` and `guardrail`.
- `severity`, `affected_fields`, `evidence`, `raw_confidence`, `calibrated_confidence`, `confidence_is_calibrated`, `correctable` and `attempt_count`.
- `recommended_status`, `decision` (PASS/REVIEW/REJECT), `decision_reason`, `reason_type` (`invalid_data | unresolved_prediction | recoverable_error | incomplete_evaluation`) and `enters_level2`.
- `vector_9d`: D1–D9 as received. An invalid value becomes `null` and is never repaired. D2 for categorical intensity is an ordinal code (0, 0.33, 0.66, 1), not a calibrated magnitude.
- `versions`, `config_version`, `config_hash`, `schema_version` and `evaluated_at`.

## Run outputs (folder `--out`)
| File | Content |
|---|---|
| `evaluation_reports.json` | Run metadata, metrics and every report |
| `evaluation_reports.csv` / `.xlsx` | One row per packet (the Excel file also has summary and error sheets) |
| `evaluation_metrics.json` | Label-free and label-based metrics |
| `evaluation_report.md` | Human-readable summary, generated from the metrics |
| `level2_input.jsonl` | Packets with `enters_level2 = true` (PASS, plus REVIEW only if the policy allows it) |
| `audit_log.jsonl` | G8 log: `run_start`, `packet_evaluated` per packet, `run_end`, `reports_written` |

Nothing is written to the database.
