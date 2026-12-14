# Generate Ranking Results & Performance Report

This story turns the frozen US-04 LambdaMART models into daily ranked lists of the 15 POC companies. It then measures how well those rankings match the companies' actual future risk-adjusted performance, round by round. It does not train, tune or change the US-04 models.

## What it produces

| Requirement | Where |
|---|---|
| Predictions for every eligible company-date in the validation/test windows | `round_N/ranked_lists.csv` (`predicted_score`) |
| All 15 companies ranked per complete date, ordered by predicted score | `rank` 1–15 per `trade_date`; ties go to instrument ascending, and `score_tie_size` shows how many companies share each score |
| Identifiers, dates, scores and actual grades preserved | `instrument`, `company_id`, `trade_date`, `predicted_score`, `relevance_grade`, plus the actual target values |
| NDCG@3 (primary), NDCG@5, NDCG@10 | `daily_metrics.csv`, `round_report.json`, `summary.csv` |
| IC and RankIC against actual outcomes | same files (`ic`, `rank_ic`, `ic_return`, `rank_ic_return`) |
| Top-3 minus bottom-3 spread | same files (`spread_target`, `spread_return`, plus tie-aware versions) |
| A report per walk-forward round | `round_N/round_report.json` |
| Consolidated, reproducible report | `summary.csv`, `summary.json`, `report.md`, `reproducibility.json` |
| Development kept separate from lockbox | separate `development/` and `lockbox/` output trees, never pooled |

## Metric definitions

Each trade date is one ranking group of 15 companies. Metrics are computed per date and then averaged with equal weight per date to give a round value. The development stage also reports an equal-weight mean across R1–R4, matching the US-04 nested summary.

- **NDCG@k**: uses the shared `egx_mi.evaluation.ranking_metrics.ndcg_at_k` (gain `2^grade − 1`, relevance grades 0–4 from the dataset builder). NDCG@3 is the primary metric.
- **IC**: Pearson correlation between the predicted score and the actual `risk_adjusted_return` (the target the grades are built from).
- **RankIC**: Spearman correlation on the same pair (Pearson on average-tie ranks).
- `ic_return` / `rank_ic_return` repeat IC and RankIC against the raw `forward_return_5d`.
- The summaries give each correlation's mean, standard deviation, IR (mean / std), t-statistic and share of positive days. A date where either side is constant has an undefined correlation. It is counted in `*_undefined_dates`, not silently dropped.
- **Top-3 minus bottom-3 spread**: on each date, the mean actual outcome of the three highest-ranked companies minus that of the three lowest-ranked. `spread_target` uses `risk_adjusted_return`; `spread_return` uses `forward_return_5d`.
- **Tied scores**: small models give many tied scores (the R3 refit is a single tree), so the instrument tie-break can decide who is in the top or bottom three. Each date reports `n_distinct_scores` and whether a tie crosses the top-3 or bottom-3 boundary. `spread_*_tie_aware` gives the tied companies an equal share of the boundary slots, which is the expected spread if ties were ordered at random. It equals the ordinary spread when no tie crosses a boundary. NDCG keeps the instrument tie-break so it matches the frozen shared metric.

## How to run

The commands need the quant environment (see `docs/QUANT_TRAINING_HANDOFF.md`) and the team's authorized local inputs. Split CSVs and US-04 artifacts are not in git.

```powershell
# R1-R4 development (outer validation) report
python -m egx_mi.models.ranking_report development `
  --nested-dir data/processed/ranking/lambdamart_artifacts/nested_validation `
  --output-dir data/processed/ranking/ranking_evaluation/development
```

This reads `outer_round_N/refit_model.txt`, `outer_validation_metrics.json` and `outer_validation_predictions.csv`, plus `splits/round_N/validation.csv`.

```powershell
# R5-R6 final lockbox report: only with the owner's explicit go-ahead
python -m egx_mi.models.ranking_report lockbox `
  --manifest <approved-manifest-path> `
  --approved-freeze-decision-sha256 <reviewer-supplied-trusted-hash> `
  --output-dir data/processed/ranking/ranking_evaluation/lockbox
```

Both commands refuse to overwrite an existing output directory. Use a new path for every run.

## Safeguards

- **No refit or tuning.** Each round's saved US-04 model is loaded as is. Re-generated predictions must match the saved US-04 predictions (absolute difference ≤ 1e-9), and NDCG@3/5/10 must match the recorded US-04 values, or the run stops. This proves the reported model is the US-04 model.
- **Development** reads only R1–R4 `validation.csv`; it never touches R5/R6 paths.
- **Lockbox** checks run, for both R5 and R6, before either test file is read:
  1. `train_ranker.validate_freeze` must pass (approved manifest plus trusted hash).
  2. The frozen `run_lockbox` must have finished both rounds. Its artifacts are read only from where it writes them (`<output_dir>/nested_lockbox_execution` in the frozen config); the location cannot be overridden.
  3. Each round's records must verify:
     - the records mark test data as unused for selection or refit
     - the configuration and feature-list hashes match the current frozen files
     - the selected-configuration hash matches its content
     - the objective, metric, cutoffs, sampler seed and trial budget are the frozen ones
     - the iteration counts agree
     - the metrics record repeats the selection record
     - the refit model loads with the right iteration and feature counts

  The test CSVs are then read only through the guarded `train_ranker.load_ranking_data`, which re-validates the approval. Their size must match the recorded lockbox run. This is a post-lockbox reporting stage. It uses the loader's lockbox access token, so it needs the project owner's sign-off before it is run on real data. `run_lockbox` does not record which manifest approved it, so the artifacts are tied to the frozen config and feature list, not to one specific approval record.
- **No freeze-bound changes.** The freeze-bound files (`train_ranker.py`, `nested_validation.py`, `ranking_metrics.py`, `walk_forward_splits.py`), `config/*` and `ranking_features.txt` are unchanged.
- **Reproducibility.** CSV and summary outputs carry no timestamps and always use LF line endings, so a rerun on the same inputs is byte-identical. `reproducibility.json` records the git commit and dirty flag, Python, platform and package versions, and SHA-256 hashes of the config, feature list, split config and every input file.

## Load into PostgreSQL and serve to the dashboard

The dashboard (`dashboard/`) reads these results from PostgreSQL through a read-only API. No metric is
recomputed on the way: the loader copies the report files, and the API serves them. The only derived
fields are each ranked row's top-3 / bottom-3 flags, which the API takes from the rank; the loader has
already checked that they equal the report's own flags.

```powershell
# 1. Database with migration V24 (docker compose up -d runs Flyway)
docker compose up -d

# 2. Copy a report stage into model_runs, predictions, prediction_outcomes,
#    ranking_daily_metrics and ranking_evaluation_stages (one transaction)
python -m egx_mi.evaluation.load_ranking_results data/processed/ranking/ranking_evaluation/development

# 3. Serve it (pip install -e ".[api]" once); the dashboard calls this from its server
uvicorn --factory egx_mi.api.main:create_app --port 8000
```

- **Checks before anything is written:**
  - every file has report version `ranking-report-v1`
  - the stage has exactly its rounds from `config/walk_forward_splits.json`, and every ranking date lies
    inside its round's validation (development) or test (lockbox) window there
  - numbers are finite (a missing value is an empty cell, never `nan` or `inf` text)
  - each date has 15 rows ranked 1–15
  - the daily-metric dates equal the ranked-list dates
  - the counts in `round_report.json` match the files
  - every `company_id` exists in `companies`
- **Missing target dates are fine.** The real split files have no `target_entry_date` / `target_exit_date`; those columns are optional and stored as NULL.
- **Reloads:**
  - identical files change nothing
  - different files are refused unless `--replace` is given, which replaces the whole stage in one transaction
- **Lockbox:**
  - The loader refuses a lockbox stage unless `--allow-lockbox` is given. Rows in a shared database are visible to everyone with access, so get the project owner's disclosure approval first.
  - The API hides the lockbox stage (404) unless it is started with `EGX_API_INCLUDE_LOCKBOX=1`.
- **Endpoints**, all `{data, provenance}` with camelCase fields:
  - `GET /v1/ranking-results`: stages, rounds, and the stored R1–R4 mean row. Counts and t-statistics are blank on the mean row, as in `report.md`.
  - `GET /v1/ranking-results/{stage}/rounds/{round}`: round summary, daily metrics and dates.
  - `GET /v1/ranking-results/{stage}/rounds/{round}/ranked-lists/{date}`: the 15 ranked companies, with names from `companies`.
  - `GET /health`.
  - A database that is down, slow (10 s statement timeout) or missing the V24 tables gives 503.

## Limitations

- Six-session forward targets overlap across consecutive dates, so daily metrics are autocorrelated and t-statistics are only indicative.
- Spreads are gross and equal-weight, with no costs or liquidity limits. They are not portfolio returns, and nothing here shows profitability or outperformance of EGX30.
- Earlier US-04 experiments already examined R1–R4. There are only four development periods, each with its own selected hyperparameters.
- Lockbox results are reported once and must not be used to revise the frozen methodology. Publishing them needs the project owner's disclosure approval.
