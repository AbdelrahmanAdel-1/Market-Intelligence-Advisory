# Migration notes

## From v1.2 to v1.3

Historical. `resolve_entity_candidates` below was removed in v1.8 (next section).

Decisions do not change. `config_version` is `...-v1.3.0-...`: evaluate into a new repository, as for every version.

### Seven routes to two paths

| v1.2 route | v1.3 path | Now represented as |
|---|---|---|
| R1 `loop1_correction` | Immediate Correction | action type `same_model_correction` |
| R2 `approved_deterministic` | none (PASS units) | a processing step of Record Integration |
| R3 `upstream_component` | Immediate Correction | `recover_generation_metadata`, `recover_lost_events`, `reprocess_failed_generation`, `resolve_entity_candidates`, `resolve_reference_data`, `refresh_upstream_record` |
| R4 `loop2_pattern_record` | Long-term Improvement | the path itself (Schema 04) |
| R5 `human_verification` | Immediate Correction | removed in v1.7: the finding goes to the component that can correct it. The old values are only readable |
| R6 `terminal_reject` | none | the REJECT branch: `reject_audit`, no feedback |
| R7 `informational_log` | none | findings of type `observation` in Schema 01 |

`routing.py` still computes the old names as internal action per unit; `unified_feedback.MIGRATION` is the same table.
Every REVIEW article is in both paths.

### Interfaces

| v1.2 | v1.3 |
|---|---|
| `POST /v1/feedback/loop1` | unchanged, also opens the ticket (`ticket_id`, `ticket_status`) |
| `POST /v1/feedback/packet`, `GET /v1/feedback/loop1/{request_id}` | still work; deprecated, use the ticket endpoints |
| `--correction-queue`, `--correction-responses` | still work for same-model corrections; the ticket is updated from them. Both share one attempt budget. Answer a case in one place: after a ticket response the queue is ignored for that input |
| `POST /v1/evaluation/evaluate`, `/route` | additional fields: `evaluation_id`, `guardrail_results`; `branch`, `evaluation_feedback`, `feedback_paths` |
| run output directory | additional file `guardrail_results.jsonl` (Schema 01) |
| Feedback Repository | additional record kinds: `guardrail_result`, `evaluation_feedback`, `correction_ticket`, `nlp_response`, `long_term_feedback`, `reject_audit`, `upstream_resolution`. v1.2 files stay readable |

The NLP prediction contract and the Level 2 contract are unchanged.

## To schema 1.4 (layer v1.8)

The layer treated the `company_ids` of the source dataset as an "Entity Layer" that proposes candidate companies. That stage
does not exist. JAIS receives the article and the fixed universe of 15 companies. The rule, its owner and its schema
fields are removed. Evaluate into a new repository, as for every configuration version.

| Up to v1.7.1 | v1.8 |
|---|---|
| G2 error `company_not_in_candidates` | removed. `company_outside_poc_universe` for an id outside the 15 |
| G2 check `entity_layer_candidates` | `poc_universe` |
| component and origin `entity_layer`, Loop 2 target `entity_layer` | removed. Reference data (aliases, Company Master) belong to `data_temporal_alignment` |
| action `resolve_entity_candidates`, response action `resolved_entity_candidates` | removed |
| Schema 03 `entity_candidates` | `poc_company_universe` (complete list, same for every ticket) |
| response field `updated_entity_candidates` | removed; a response that sends it is refused |
| `schema_version` `1.3` (schemas 01-04 and response) | `1.4`; a `1.3` response is refused, its ticket belongs to the old configuration |
| feedback packet `constraints.allowed_company_candidates` | `constraints.poc_company_universe`; packet version `feedback-packet-v1.8.0` |
| prediction packet `article.candidate_company_ids` | `article.source_company_ids`, optional metadata |
| pattern `recurring_candidate_omission` | `recurring_company_outside_universe` |
| input fingerprint includes `company_ids` | it does not: changed tags are not a correction |

Unchanged: error category E2 and its bucket name `ENTITY`, Company Master, aliases and canonical ids, the NLP prediction
contract, and the Level 2 contract (22 JSONL fields, 24 CSV columns).
