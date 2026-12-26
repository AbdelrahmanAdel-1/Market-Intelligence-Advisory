# External output contracts (v1.0)

The layer has two official outputs. Every batch run writes both, always through the serializers below.

| | NLP Level 1: feedback | NLP Level 2: approved output |
|---|---|---|
| Contains | one packet per open REVIEW article | one record per released event-company unit |
| Files | `nlp_level1_correction_feedback.json` (JSON array), `nlp_level1_correction_config.json` (shared configuration) | `level2_approved_articles.jsonl` (22 fields), `level2_approved_articles.csv` (24 columns) |
| Schema | `schemas/external/v1.0/nlp_level1_feedback.schema.json` | `schemas/external/v1.0/nlp_level2_approved_output.schema.json` |
| Serializer | `feedback_export.py` | `level2_export.py` |
| Example (synthetic) | `api/examples/external_nlp_level1_feedback.json` | `api/examples/external_nlp_level2_approved_output.json` |

The schemas are defined once, in `external_schemas.py`; write the documents again after a change with
`python -m egx_mi.nlp.evaluation_layer.external_schemas <dir>`. Tests: `tests/nlp/evaluation_layer/test_external_contracts.py`.

Three things stay apart:

- **Internal records**: Schemas 01-04, tickets and the repository. They keep ids, attempts, versions and timestamps, and are
  unchanged by these contracts.
- **External feedback** for NLP Level 1.
- **External approved output** for NLP Level 2.

An output that would break its contract is not written: `run_manifest.json` > `external_outputs` gives the status and the
reason, and the run itself is still delivered. The feedback file needs the Feedback Layer (`--feedback-repository`).

## NLP Level 1 feedback

Seven main fields:

| Field | Meaning |
|---|---|
| `article_id`, `article_text` | the article, complete |
| `article_context` | `published_at`, `effective_trade_date`, `source`, `url` |
| `prediction_to_correct` | the complete current prediction |
| `error_categories` | category names of this article: STRUCTURAL, ENTITY, SEMANTIC, RELIABILITY, DATA_TEMPORAL, SYSTEMATIC |
| `feedback` | every finding, one entry per finding, event and company |
| `responsible_component` | who corrects (below) |

Ten fields of a `feedback` entry: `error_category`, `guardrail`, `error_code`, `event_index` (position in
`prediction_to_correct.events`, from 0), `company_id`, `company_name`, `affected_fields`, `problem`, `evidence`,
`required_action`.

- **Names differ from the internal schemas on purpose.** External `error_categories` / `error_category` hold the category
  *names*, that is the internal `feedback_buckets` / `feedback_bucket`. The internal `error_categories` hold the codes E1-E6.
- `company_name` is the official name in `config/nlp/poc_company_reference.csv` (export of the Company Master; the English
  name, or the Arabic one when there is no English name). It is null when `company_id` is null or not one of the 15 companies.
- `event_index`, `company_id` and `company_name` are null when the finding does not belong to one event-company unit, for
  example `generation_status_unverified`.
- The internal ticket merges one problem that several units share. The packet lists it once per unit, so its number of
  findings can be higher than in the ticket.
- `responsible_component` is a name (`jais`, `laya`, `data_temporal_alignment`, `evaluation_layer`) when one component owns
  every finding. Otherwise it maps each component to the positions of its findings in `feedback`, for example
  `{"jais": [0], "data_temporal_alignment": [1]}`. Every finding has exactly one owner. A packet or finding of
  `data_temporal_alignment` is not for JAIS.
- The packet contains no internal id, attempt, version, status or timestamp of the layer.

`nlp_level1_correction_config.json` holds what is the same for every packet: `poc_company_universe` (15 companies),
`allowed_prediction_schema`, `correction_constraints`, `component_constraints`, `max_correction_attempts`.

Over HTTP: `GET /v1/feedback/immediate/packets` and `GET /v1/feedback/immediate/correction-config`.

### Open point: answering a packet

`POST /v1/feedback/immediate/responses` still needs `ticket_id`, `feedback_id`, `lineage_id` and finding ids, which the packet
deliberately does not contain. Until the response contract is agreed again, whoever submits the answer takes them from
`GET /v1/feedback/immediate/tickets?article_id=...` (one open ticket per article and model).

## NLP Level 2 approved output

`article_id`, `article_text`, `source`, `published_at`, `effective_trade_date`, `company_id`, `company_name`, `ticker`,
`event_id`, `event_type`, `event_status`, `time_horizon`, `impact_scope`, `event_sentiment`, `event_intensity`,
`event_confidence`, `evidence`, `article_sentiment`, `article_sentiment_probabilities`, `disagreement_flag`,
`disagreement_type`, `evaluation_decision`.

- The CSV has the same fields with `article_sentiment_probabilities` as three columns: `article_positive_probability`,
  `article_negative_probability`, `article_neutral_probability`.
- Rows are ordered by `article_id`. `event_intensity` is unsigned; the direction is `event_sentiment`. `event_confidence` is the
  article-level score of the extraction model.
- An article that was verified to have no event has no company and therefore no row. An article without a row is not neutral:
  see `article_release.jsonl`.
- `level2_input.jsonl` is still written. It is the internal record of the release, with run ids and versions.
