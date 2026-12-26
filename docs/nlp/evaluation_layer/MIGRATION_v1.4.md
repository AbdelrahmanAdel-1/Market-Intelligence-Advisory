# Migration to schema 1.4 (layer v1.8)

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
