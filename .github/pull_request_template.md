<!--
Title: <type>(<scope>): <summary>   e.g. feat(us04): add LambdaMART quant training pipeline
Branch: <type>/<short-description>  e.g. feat/generate-ranking-results-performance-report
See CONTRIBUTING.md > Branches and pull requests. Write "n/a" instead of deleting a section.
-->

## Summary
<!-- What changes and why, in 2-3 sentences. -->

## User story / acceptance criteria
<!-- Story ID or title, then one checkbox per acceptance criterion this PR meets. -->
- [ ]

## Changes
<!-- Main files or modules, grouped by purpose. -->

## How to test
<!-- Keep the commands for each environment your change touches; see CONTRIBUTING.md > Pull request descriptions. -->
```powershell
# core: Python 3.10, requirements.txt
python -m pytest -q --ignore=tests/models
# quant: Python 3.13, requirements-quant-training.txt (modelling / evaluation changes)
python -m pytest -q tests/models tests/evaluation
```

## Results / evidence
<!-- Aggregated metrics or test output only. No raw data, predictions, or lockbox results without disclosure approval. -->

## Which part of the project?
- [ ] data / database   - [ ] news scraping   - [ ] NLP / guardrails   - [ ] modelling   - [ ] dashboard   - [ ] docs

## Checklist
- [ ] Branch and PR title follow CONTRIBUTING.md
- [ ] Runs locally; the tests for each environment the change touches pass
- [ ] No secrets, no new files from `data/`
- [ ] Schema changed? new migration in `database/migrations/` **and** `docs/data_dictionary.md` updated
- [ ] Data fixed by hand? Added to `db/queries/corrections.sql` with an evidence link
- [ ] Quant: freeze-bound files, feature list and split config unchanged, and no lockbox data opened (or a new approved decision is linked)
- [ ] Related requirement / issue: FR-__ / #__

## Limitations
<!-- Known gaps, caveats, follow-ups. -->
