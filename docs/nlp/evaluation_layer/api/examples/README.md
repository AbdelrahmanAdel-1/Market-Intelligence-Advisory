# Swagger examples

Synthetic texts and hand-written outputs; no model produced them. Start the API in persistent mode
(`../../INTEGRATION.md`), open http://127.0.0.1:8000/docs, choose an endpoint, *Try it out*, and paste a file.

| File | Endpoint | Expected |
|---|---|---|
| `01_pass.json` | `POST /v1/evaluation/evaluate` | `{"PASS": 1}` |
| `02_review.json` | `POST /v1/evaluation/evaluate`, `/analyze`, `/route`, `/v1/feedback/packet` | `{"REVIEW": 1}`, route `loop1_correction` |
| `03_reject.json` | `POST /v1/evaluation/evaluate` | `{"REJECT": 1}` (`invalid_published_at`) |
| `05_held_article.json` | `POST /v1/evaluation/evaluate` | one PASS and one REVIEW unit; `article_release.level2_status: held` |
| `06_unverified_empty.json` | `POST /v1/evaluation/evaluate` | `{"REVIEW": 1}`, `generation_status_unverified` |
| `04_correction.json` | `POST /v1/feedback/loop1` | `pending_external: true`, no Level 2 record |
| `external_nlp_level1_feedback.json`, `external_nlp_level2_approved_output.json` | none | the two official external outputs (`../../EXTERNAL_OUTPUTS.md`) |

Mock correction, after `04_correction.json` was posted once:

1. Copy `04_mock_correction_response.jsonl` to the path in `EGX_CORRECTION_RESPONSES`.
2. Post `04_correction.json` again: decision PASS and one entry in `level2_records` with its `correction` source.
3. Post it a third time: `resumed: true`, nothing is recorded twice.
4. `GET /v1/feedback/articles/DEMO-CORRECTION/history` shows the original and the corrected prediction.

Ticket response (schema 1.4):

1. Post `06_unverified_empty.json` to `POST /v1/feedback/loop1`: `ticket_status: PENDING`.
2. `GET /v1/feedback/immediate/tickets/{ticket_id}` shows the complete packet.
3. Post `07_mock_nlp_response.json` to `POST /v1/feedback/immediate/responses`. Its log reference is invented (MOCK). If the
   ids differ (they depend on the configuration), copy the four ids from the ticket.
4. The result is `RESOLVED` with `attempt_count: 0`: no inference was needed. Posting it again gives `duplicate: true`.

Use a separate demo folder: these records must not enter a real feedback repository.
