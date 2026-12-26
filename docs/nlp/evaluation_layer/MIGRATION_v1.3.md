# Migration from v1.2 to v1.3

Historical. `resolve_entity_candidates` below was removed in v1.8 ([MIGRATION_v1.4.md](MIGRATION_v1.4.md)).

Decisions do not change. `config_version` is `...-v1.3.0-...`: evaluate into a new repository, as for every version.

## Seven routes to two paths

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

## Interfaces

| v1.2 | v1.3 |
|---|---|
| `POST /v1/feedback/loop1` | unchanged, also opens the ticket (`ticket_id`, `ticket_status`) |
| `POST /v1/feedback/packet`, `GET /v1/feedback/loop1/{request_id}` | still work; deprecated, use the ticket endpoints |
| `--correction-queue`, `--correction-responses` | still work for same-model corrections; the ticket is updated from them. Both share one attempt budget. Answer a case in one place: after a ticket response the queue is ignored for that input |
| `POST /v1/evaluation/evaluate`, `/route` | additional fields: `evaluation_id`, `guardrail_results`; `branch`, `evaluation_feedback`, `feedback_paths` |
| run output directory | additional file `guardrail_results.jsonl` (Schema 01) |
| Feedback Repository | additional record kinds: `guardrail_result`, `evaluation_feedback`, `correction_ticket`, `nlp_response`, `long_term_feedback`, `reject_audit`, `upstream_resolution`. v1.2 files stay readable |

The NLP prediction contract and the Level 2 contract are unchanged.
