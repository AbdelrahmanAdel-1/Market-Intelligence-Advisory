## What does this PR do?

## Which part of the project?
- [ ] data / database   - [ ] news scraping   - [ ] NLP / guardrails   - [ ] modelling   - [ ] dashboard   - [ ] docs

## Checklist
- [ ] Runs locally; `pytest` passes
- [ ] No secrets, no files from `data/`
- [ ] Schema changed? New `db/migration/V<next>__*.sql` (views: `R__views.sql`), no applied migration edited, `db/schema_snapshot.sql` regenerated, `docs/data_dictionary.md` updated
- [ ] Data fixed by hand? Added to `db/queries/corrections.sql` with an evidence link
- [ ] Related requirement / issue: FR-__ / #__
