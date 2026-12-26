# Unified feedback architecture (schemas 1.4)

One structure for every guardrail result, one feedback object per REVIEW article, exactly two feedback paths. Guardrail
rules, thresholds and decisions are those of v1.2. The correction loop is that of v1.7 (README, *Automatic correction loop*). Mapping of the seven old routes: [MIGRATION_v1.3.md](MIGRATION_v1.3.md); changes of schema 1.4: [MIGRATION_v1.4.md](MIGRATION_v1.4.md).

```mermaid
flowchart TD
  N1["NLP Level 1"] --> G["Evaluation Layer G1-G8"] --> S1["Unified Guardrail Output (Schema 01)"] --> D{"Evaluation Decision"}
  D -->|PASS| L2["Level 2 (article release protection)"]
  D -->|REJECT| RJ["Block output and audit (terminal)"]
  D -->|REVIEW| T["Decision + Error Taxonomy E1-E6"] --> S2["Evaluation Feedback (Schema 02)"] --> R{"Feedback Routing"}
  R -->|Immediate Correction| S3["Immediate Correction Feedback (Schema 03)"] --> N2["NLP Level 1 resolves"] --> U["Updated prediction + metadata"] -->|"whole article again, at most 2 attempts"| G
  D -->|"still REVIEW after attempt 2"| RX["Article REJECT, findings recorded"]
  R -->|Long-term Improvement| S4["Long-term Improvement Feedback (Schema 04)"] --> FR["Feedback Repository"] --> PA["Pattern Analysis"] --> RC["Root Cause Analysis"]
  RC --> CG["Approach G: prompt optimization"] --> IV["Independent validation"]
  RC --> CH["Approach H: fine-tuning"] --> IV --> N3["Improved NLP Level 1"]
```

| Branch (article decision) | What happens |
|---|---|
| PASS | released to Level 2; Schema 01 is stored; no feedback |
| REJECT | output blocked, `reject_audit` record with reasons and evidence; terminal; never a correction ticket |
| REVIEW | Schemas 02, 03 and 04 are written; blocked until resolved **and** evaluated again |

## The schemas (`schemas/v1.4/`)

These are internal. What leaves the layer: [EXTERNAL_OUTPUTS.md](EXTERNAL_OUTPUTS.md).

| Schema | Written | One per |
|---|---|---|
| 01 Unified Guardrail Output | after G1-G8 | guardrail and evaluation unit (eight per unit) |
| 02 Evaluation Feedback | after the taxonomy, before routing | REVIEW article evaluation |
| 03 Immediate Correction Feedback (ticket) | when the article is routed | REVIEW article evaluation; updated by `revision` |
| 04 Long-term Improvement Feedback | together with the ticket, before any correction ends | REVIEW article evaluation; append-only revisions |
| NLP correction response | by NLP Level 1 | answer to a ticket |

`evaluation_id` links 01 to 02; `feedback_id` links 02, 03 and 04; `lineage_id` (article and model) carries the attempt
budget. Ids are deterministic: the same input gives the same ids in a batch, over HTTP and after a restart.

Schema 01 statuses: PASSED, FAILED, WARNING (observations or an uncertainty), SKIPPED (disabled: G5), NOT_APPLICABLE, ERROR
(a required input is missing, so the guardrail could not be evaluated). A status is not a decision; `blocking` says whether
the guardrail keeps the unit from PASS. The unit decision can be rebuilt from Schema 01 alone (tested).

Buckets are the six categories by name: E1 STRUCTURAL, E2 ENTITY, E3 SEMANTIC, E4 RELIABILITY, E5 DATA_TEMPORAL,
E6 SYSTEMATIC. An article can be in several. E6 is a property of many articles: it is added to the long-term view of an
article that belongs to a stored pattern.

## Path 1: Immediate Correction

Every REVIEW article has one ticket with the full article text. A ticket starts no inference.

| Ticket status (= resolution status) | Meaning |
|---|---|
| `PENDING` | waits for the responsible component; no time limit and no attempt counted |
| `RESOLVED` | the whole article passed G1-G8 again; released |
| `CLOSED_REJECTED` | still not resolved after two completed attempts; every open finding is kept |
| `SUPERSEDED` | a newer prediction or configuration has its own ticket |

Each finding names its `responsible_component` (`jais`, `laya`, `data_temporal_alignment`). The ticket also has
`attempt_history`: what each attempt solved, left open or broke. `PENDING_HUMAN_VERIFICATION`, `human_verification` and the
other human values stay in the schema files only so that records up to v1.6 can be read; they are never written.

How NLP Level 1 decides whether inference is needed (`action_type` of each finding):

| `action_type` | First step | Inference |
|---|---|---|
| `recover_generation_metadata` | read run logs / trace; return status, versions, `pipeline_completeness` | no; only if the run itself failed |
| `recover_lost_events` | return the dropped events from logs or saved state | only if not recoverable |
| `reprocess_failed_generation` | check the logs for a complete output | yes, same model, when there is none |
| `resolve_reference_data`, `refresh_upstream_record` | the owner fixes the reference or the record | no |
| `same_model_correction` | deterministic correction when it is enough | same model otherwise |

Company corrections use the complete PoC universe (`poc_company_universe`, the same 15 ids in every ticket, not a hint):
select from it, support every company with the article, link it to the correct event, correct or remove unsupported links,
keep the valid predictions, and return the complete output.

### Response rules

- The ids must be those of an open ticket. Declared mock responses are refused outside isolated tests.
- Recovered metadata or events need `resolution_evidence` (which log, record or owner). Metadata is never
  invented: if the run is not documented, answer `UNRESOLVED`.
- `inference_performed: true` must name the originating model, and is one of at most two attempts per article and
  model. The v1.2 queue and corrections without inference use the same counter.
- Every changed article is evaluated again completely. The same response twice is processed once; a model that
  returns the same prediction used an attempt; `FAILED` and `UNRESOLVED` use none. A correction that breaks another part of the article is not accepted.
- An empty result after a rerun still needs `pipeline_completeness`.
- After two completed attempts without PASS the article is REJECT, whatever kind of finding is open.
- A human verdict is refused (`human_review_removed`).

## Path 2: Long-term Improvement

Schema 04 is read by `GET /v1/feedback/long-term/records` and `/patterns` (`long_term.py`): recurring categories, codes,
guardrails, versions, root causes and correction results, with distinct articles counted apart from findings and responses.
Loop 2 still decides what reaches Components G and H, with unchanged rules; each pattern now carries `long_term_input`, the
Schema 04 records behind it. Only RESOLVED corrections with a verified label can become training examples
(`long_term.training_candidates`), and Component H checks them again. Nothing is trained and no prompt is changed here.

## Storage

JSON Lines. The Feedback Repository holds Schemas 01, 02, 04, the ticket without text, responses, results and releases. The
tickets with article text are in their own file (`--correction-tickets`, `EGX_CORRECTION_TICKETS`; default
`<repository>.tickets.jsonl`): keep it local and out of Git. It can be rebuilt by running the same input again, which gives
a new ticket at its first revision. One process may write at a time.
