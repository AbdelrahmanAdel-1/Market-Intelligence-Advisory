# Integration contracts and storage (v1.8)

Field names are the implemented ones. No field is needed to run the layer, but since v1.2 an **empty** output passes only
with the completeness metadata of section B. "Operational" = implemented and tested
locally; "external" = needs work or access outside this layer.

| Interface | State |
|---|---|
| A. Article record -> Evaluation | operational on files |
| B. NLP Level 1 -> Evaluation | operational on files and over HTTP; `generation_status` and `pipeline_completeness` are **external** (not emitted yet) |
| C. Evaluation -> NLP Level 2 | operational (`level2_input.jsonl`); the Level 2 consumer is **external** |
| D. Evaluation <-> NLP Level 1 (tickets) | ticket, response and re-evaluation operational; NLP Level 1's own processing is **external** |
| E. Repository -> Loop 2 | operational on JSON Lines; PostgreSQL is a **proposal** (below) |

## A. Article record and company universe -> Evaluation

| Field | Required | Meaning |
|---|---|---|
| `article_id` | yes | same value in every file; string or integer (compared as a string) |
| `company_ids` | no | historical tags of the source dataset. Metadata only: no check, route or decision reads them |

The valid companies are the 15 of `G2_target_grounding.poc_company_universe`, the same for every article. NLP Level 1 must
give the model all of them. Handled as follows (the layer never maps, adds or corrects a company):

| Case | Result |
|---|---|
| company of the universe that `company_ids` does not list | no finding; only the article text counts |
| company outside the universe | REVIEW `company_outside_poc_universe`, back to JAIS |
| company not named in the article | REVIEW `company_not_mentioned`: an error when no form of its name appears, an uncertainty when only an ambiguous, excluded or outdated form does |
| the evidence names the company, uses a name the article defines, or says "the company" where headline or previous sentence make clear which one | supported |
| contract or transaction: "the company" and a counterparty, both named in the headline | supported for both |
| evidence names only another company; headline does not name the assigned one | REVIEW `evidence_names_other_company` (error) |
| evidence names only another company; headline does name the assigned one | REVIEW `evidence_target_unverified` (uncertainty) |
| evidence about a subsidiary, or an undefined short name | REVIEW `company_reference_ambiguous` (uncertainty) |
| ticker or name instead of the id | REVIEW `company_id_not_canonical` |
| id unknown to the Company Master | REVIEW `unknown_company_id` (needs `--company-master`) |
| historical name or ticker | valid only inside its validity window (needs `--resolver-aliases`) |

```json
{"article_id": "21624", "company_ids": ["EGXCO_EGS38191C010", "EGXCO_EGS48031C016"]}
```

## B. NLP Level 1 -> Evaluation

One extraction record per article: `article_id` and `output` (`{"events": [...], "confidence": 0-1}`) are used;
`model_name`, `model_version`, `prompt_version` are strongly recommended: without `model_name` no correction can be
requested, and Loop 2 groups patterns by all three. On a failed generation send `output: null` and `run_error`.

**Required for every record of the production pipeline (v1.2 contract for the JAIS owner):**

| Field | Values | Why |
|---|---|---|
| `generation_status` | `success`, `failed`, `unknown` | a failure must never look like an article without events |
| `run_error` | text, null on success | failure class (memory, input length, other) |
| `model_version`, `prompt_version` | non-empty strings | provenance, Loop 2 grouping |
| `pipeline_completeness.status` | `complete`, `partial`, `events_dropped` | completeness |
| `pipeline_completeness.candidate_events`, `emitted_events` | counts; `emitted_events` = length of `events` | extracted and accepted events |
| `pipeline_completeness.dropped[]` | one `{stage, reason, event_ref}` per dropped event | dropped count, reason and stage |

What the layer does with it (`article_release.generation_state`):

| Output | Metadata | State | Result |
|---|---|---|---|
| events | complete | `success_with_events` | evaluated |
| events | none | `success_with_events_completeness_unknown` | evaluated; gap recorded, not blocking |
| events | loss reported | `partial_event_loss` | decisions kept, article **held** |
| events | counts or status contradict the output | `inconsistent_metadata` | article **held** |
| empty | complete, all candidates accounted for | `success_empty` | may PASS |
| empty | loss reported | `complete_event_loss` | REVIEW, R3 |
| empty | `failed` or `run_error` | `failed_generation` | REVIEW, R3 |
| empty | none, invalid, or rebuilt offline | `empty_unverified` | REVIEW, R3 |
| missing or not JSON | - | `missing_prediction` | REVIEW |

**Hidden event loss (request to the JAIS pipeline owner).** An empty `events` list has several possible causes, and the
layer cannot tell them apart from the output. Please emit this optional object on the extraction record
(`schemas/pipeline_completeness.schema.json`):

```json
{"pipeline_completeness": {"status": "partial", "candidate_events": 2, "emitted_events": 1, "source": "production",
  "dropped": [{"stage": "s8_attribution", "reason": "attribution_validation_failed", "event_ref": 1}]}}
```

| Situation | What to send | Recorded as |
|---|---|---|
| article has no event | `complete`, 0 candidates | no loss |
| filtered on purpose | reason `not_linked`, `reconciliation_drop`, `duplicate_merged`, `out_of_scope`, `no_company_evidence` | legitimate drop |
| extraction failed | reason `generation_error`, `parse_error`, `timeout`, `truncated`, `stage_error` | hidden event loss |
| attribution validation failed | reason `attribution_validation_failed` | hidden event loss |
| some events lost | `partial` with the dropped items | hidden event loss (partial) |
| cause not known | any other reason | `undetermined` |
| nothing sent, or invalid object | - | `available: false`, loss `null` (unknown) |

It is never inferred. The 43 saved articles found by offline trace analysis
(41 + 2) are candidates for investigation, not confirmed model errors.

## C. Evaluation -> NLP Level 2

Official external output: `level2_approved_articles.jsonl` / `.csv` ([EXTERNAL_OUTPUTS.md](EXTERNAL_OUTPUTS.md)). The rest of this
section describes the internal release record.

Read `level2_input.jsonl`. Released PASS units only, one row per unit; the key is `packet_id` without its `|a<n>` suffix.

- Fields: `run_id`, `packet_id`, `article_id`, `record_kind` (`event_company` or `article_sentiment`), `company_id`,
  `canonical_company_id`, `event`, `decision`, `vector_9d`, `confidence_scope`, `intensity_convention` (`unsigned`: the
  direction is D1 only), `evidence`, `versions`.
- `correction` exists **only** on an accepted Loop 1 correction: `lineage_id`, `request_id`, `attempt`,
  `evaluation_id`, `original_evaluation_id`. The row then holds the corrected prediction; the original is in the
  repository. Consumers that do not need it can ignore the field.
- `generation_state` (v1.2, additive) and, on units released after another unit of the article was corrected,
  `released_after_article_resolution` (`lineage_id`, `request_id`); they carry the original prediction.
- **An article without a row is not a neutral article.** Look it up in `article_release.jsonl` (one row per article):

| Situation | Where | Level 2 must |
|---|---|---|
| valid neutral event | `event_company` row, D1 `neutral`, D2 0 | use it as an event |
| article verified to have no event | `article_sentiment` row, `generation_state: success_empty`, `event: null`, Laya values only | use it as "no event", never as a neutral event |
| unverified empty, failed or missing output | no row; `level2_status: none`, `generation_state` says which | treat as **unknown**, not as zero events |
| partial loss, or another unit unresolved | no row; `level2_status: held`, reasons listed | wait |

- Integration proposal for the Level 2 owner: read both files, keep "unknown" apart from "no event" in the features, and
  never take events from `evaluation_reports` or the repository, which also contain held units.
- REVIEW, REJECT, held and pending units are never in the file. A correction that arrives later appears in the file of the
  **next** run over the same inputs and repository; files of finished runs are not rewritten. Level 2 should therefore
  upsert by the unit key.

## D. Evaluation <-> NLP Level 1 (v1.3 tickets)

Official external output: `nlp_level1_correction_feedback.json` or `GET /v1/feedback/immediate/packets`
([EXTERNAL_OUTPUTS.md](EXTERNAL_OUTPUTS.md)). The ticket below is the internal record; an answer still needs its ids.

1. `GET /v1/feedback/immediate/tickets` lists open tickets; `GET .../tickets/{ticket_id}` returns the complete one
   (`schemas/v1.4/03_immediate_correction_feedback.schema.json`). Files: `--correction-tickets`.
2. NLP Level 1 resolves it with the method each finding needs (table in UNIFIED_FEEDBACK.md).
3. `POST /v1/feedback/immediate/responses` (`schemas/v1.4/nlp_correction_response.schema.json`, example
   `api/examples/07_mock_nlp_response.json`). The article is evaluated again; the next batch run on the same repository
   delivers what was released to Level 2.

### Same-model correction queue (v1.2, compatible)

1. A run with `--correction-queue` writes one line per request: `request_id`, `lineage_id`, `article_id`, `model_name`,
   `model_version`, `prompt_version`, `attempt_number`, `feedback_packet`, `original_output`, article text.
2. The model owner runs the **same** model and appends one line per request to the responses file:

```json
{"request_id": "req-...", "status": "ok", "output": {"events": [], "confidence": 0.8}, "model_name": "jais3-7b-sft", "model_version": "...", "latency_s": 21.4}
```

   `status`: `ok`, `failed` or `timeout`; every other value is treated as a failure. `failed` and `timeout` are no
   attempt: the request stays pending, and a later `ok` line with the same `request_id` is used. Another model, article or later information is refused.
3. Run again with the same repository, queue and `--correction-responses`. The response is evaluated by G1-G8 once;
   repeating the run changes nothing. A response is only valid for the prediction it was requested for.

At most 2 completed attempts per article and model, shared with the ticket path. A correction can remove an unsupported event; it cannot release an article
whose events were lost upstream, and an article that is still not resolved after the second attempt is REJECT.

## E. Repository -> Loop 2

`GET /v1/feedback/units`, `/statistics`, `/articles/{id}/history` or `retrieval.py` / `loop2.analyze_patterns(records)`.
They read stored records and never evaluate again. Records are `unverified` and never training data by themselves.

## Storage

| Data | Location | Survives a restart |
|---|---|---|
| Run outputs, audit log | `--out` directory | yes |
| Feedback Repository: evaluations, analyses, routes, packets, attempts, re-evaluations, outcomes, releases, patterns | JSON Lines, `--feedback-repository` / `EGX_FEEDBACK_REPOSITORY` | yes; **in memory only when unset** |
| Tickets with article text (Schema 03) | JSON Lines, `--correction-tickets` / `EGX_CORRECTION_TICKETS`; default `<repository>.tickets.jsonl` | yes |
| Correction queue, responses | JSON Lines, `--correction-queue`, `--correction-responses` / `EGX_CORRECTION_QUEUE`, `EGX_CORRECTION_RESPONSES` | yes |
| Prompt and model version registry (validation results, releases) | JSON, `EGX_PROMPT_REGISTRY`, `--registry` | yes when set |
| Training dataset manifest | the `prepare --out` directory | yes |
| PostgreSQL | **not used**: the layer writes no table | - |

Repository record: `record_id`, `kind`, `ts`, `lineage_id` (article x model), `article_id`, `synthetic`,
`verification_status`, `training_label_eligible`, `payload` (with `input_fingerprint`). Append-only; article text and
secrets are never stored in it. The ticket file and the correction queue do hold article text: keep them local.

Integrity: identical inputs are recorded once and resumed; malformed lines are skipped and listed (`GET /health`,
`feedback_summary.json`); a write failure is an error (HTTP 503; exit code 1 in a batch run, whose Level 2 file still
holds the original PASS units). Threads are safe and readers see new lines at once, but only **one process may write** at
a time: do not run a batch while the API is writing to the same file. A repository written by v1.0 stays readable; its
records have no fingerprint, so the first v1.1 run over the same articles records them once more. v1.2 has another
configuration: evaluate into a new repository, so that v1.1 and v1.2 decisions of one article are not mixed.

### Persistent local mode (PowerShell, from the repository root)

```powershell
$d = "C:\egx_feedback"; New-Item -ItemType Directory -Force $d | Out-Null
$env:EGX_FEEDBACK_REPOSITORY  = "$d\feedback.jsonl"
$env:EGX_CORRECTION_TICKETS   = "$d\tickets.jsonl"
$env:EGX_CORRECTION_QUEUE     = "$d\queue.jsonl"
$env:EGX_CORRECTION_RESPONSES = "$d\responses.jsonl"
$env:EGX_PROMPT_REGISTRY      = "$d\prompt_registry.json"
$env:EGX_ALIAS_REFERENCE      = "tests\nlp\evaluation_layer\fixtures\g2_mention_reference_TEST.csv"   # demo only
python -m uvicorn egx_mi.nlp.evaluation_layer.api:app --app-dir src --host 127.0.0.1 --port 8000
```

`GET /health` must show `"mode": "persistent_jsonl"`. For the batch run's decisions and canonical ids give the service the
same reference files: `EGX_TRADING_CALENDAR`, `EGX_OFFICIAL_HOLIDAYS`, `EGX_COMPANY_MASTER`, `EGX_RESOLVER_ALIASES`,
`EGX_RESOLVER_COMPANIES`, `EGX_DECISION_CUTOFF`.

### PostgreSQL proposal (not implemented, not executed)

Checked in the migrations only. `article_sentiment` (`passed_guardrails`, `guardrail_reasons`), `review_queue` and
`human_labels` (V4) exist but cannot hold this history: they are keyed by article x company x model, have no event, no
attempt and no original / corrected pair, and `score` is not the 9D vector. They stay useful as the *published result*
and for human labels. Proposed: a separate schema owned by the Evaluation Layer.

```sql
-- DRAFT for the database owner. Not a migration; do not run as is.
CREATE SCHEMA evaluation;
CREATE TABLE evaluation.feedback_records (          -- 1:1 with the JSON Lines record, append-only
    record_id           TEXT PRIMARY KEY,           -- idempotent import: ON CONFLICT DO NOTHING
    kind                TEXT NOT NULL,
    ts                  TIMESTAMPTZ NOT NULL,
    lineage_id          TEXT,
    article_id          BIGINT REFERENCES public.news_articles (article_id),
    input_fingerprint   TEXT,
    synthetic           BOOLEAN NOT NULL DEFAULT FALSE CHECK (NOT synthetic),
    verification_status TEXT NOT NULL DEFAULT 'unverified',
    payload             JSONB NOT NULL
);
CREATE INDEX ON evaluation.feedback_records (lineage_id, ts);
CREATE INDEX ON evaluation.feedback_records (article_id);
CREATE INDEX ON evaluation.feedback_records (kind, ts);
CREATE UNIQUE INDEX ON evaluation.feedback_records ((payload->>'request_id'))   -- one consumed attempt per request
    WHERE kind = 'correction_attempt' AND payload->>'attempt_consumed' = 'true';
-- evaluation.units: a view or table with the columns of retrieval.unit_rows, if SQL users need the filters.
```

The code side is one class with the methods of `FeedbackRepository` (`append`, `records`, `attempts_used`); nothing else
changes. Needed from the team: approval of the schema, a migration number, a role with INSERT / SELECT on `evaluation`
only, and a decision on articles that are not in `news_articles`.
