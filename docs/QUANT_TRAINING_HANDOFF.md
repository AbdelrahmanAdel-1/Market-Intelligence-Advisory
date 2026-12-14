# EGX Insight Quantitative LambdaMART Handoff

This is the current, standalone guide to the quantitative US-04 ranking workflow. It is intended for a developer or coding agent starting without the project's prior chat or Microsoft Loop context. Historical reports are retained as evidence, but older statements about the then-proposed freeze or lockbox status are not current operational instructions.

## Purpose and architecture

The graduation project explores whether information can improve EGX stock selection. This handoff covers **only** the quantitative LambdaMART ranker; it does not establish that the model is profitable, beats EGX30, or is ready for deployment.

The relevant flow is:

1. Market prices are obtained through the team's approved data process and loaded into the project's PostgreSQL-backed data layer.
2. Alpha158EGX features and US-01 forward targets feed the ranking dataset builder.
3. US-03 validates and emits chronological round CSVs.
4. US-04 loads the feature whitelist, trains LightGBM LambdaMART, selects parameters with nested chronological validation, refits, and calculates grouped NDCG.
5. Freeze approval gates the R5/R6 lockbox test-file access in the model workflow.

Relevant repository areas: `src/egx_mi/features/` prepares/export features and ranking data; `src/egx_mi/evaluation/` contains target, ranking-metric, and walk-forward logic; `src/egx_mi/models/` contains baseline, historical searches, nested selection, and guarded lockbox code; `config/` contains the US-03 split schedule and US-04 ranker settings; `tests/` contains unit/regression safeguards; `docs/` records methodology and provenance.

## Environment and dependencies

The successful nested-development environment recorded in `data/processed/ranking/lambdamart_artifacts/nested_validation/reproducibility.json` was Windows 11 x64, **CPython 3.13.5**, Optuna 5.1.0, LightGBM 4.7.0, pandas 3.1.2, NumPy 2.5.5, PyYAML 6.0.4, and scikit-learn 1.10.0. The earlier broad project metadata still says `requires-python >=3.9`; this does not certify the quantitative workflow across all those versions or platforms. The project has not established cross-machine bitwise or metric-identical reproduction.

`pyproject.toml` declares quantitative dependencies in the `model` extra and Qlib feature generation separately in the `qlib` extra. The recorded versions for Optuna, LightGBM, pandas, NumPy, PyYAML, and scikit-learn match their pins in `requirements-quant-training.txt`. Other inherited project pins (including Qlib, psycopg, pytest, and python-dotenv) are not all attested by the nested run's package metadata. The broader `requirements.txt` retains Qlib for the full project; Qlib 0.9.7 is unavailable to pip for Python 3.13.5. The ranker itself consumes prepared ranking CSVs and does not call Qlib. Neither requirements file is a complete transitive lockfile. A fresh resolver, operating system, CPU, or dependency wheel can still affect installation or numerical behavior.

### Clean Windows PowerShell setup

From the repository root, with Python 3.13.5 installed and available as `py -3.13`:

```powershell
py -3.13 -m venv .venv-quant
.\.venv-quant\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-quant-training.txt
python -m pytest
```

The existing `scripts/setup.ps1` and the general README quickstart use whichever `python` is on PATH and also start Docker; they do not guarantee Python 3.13.5. Use the explicit `py -3.13` commands above for the documented quant environment. Qlib is needed to regenerate Alpha158EGX features, but Qlib 0.9.7 is not available to pip for Python 3.13.5; feature generation and its Qlib-dependent tests require a separate compatible Python/Qlib environment. Do not silently remove dependencies or substitute versions and call the environment equivalent. Record the platform and resolved package versions. No database is required merely to train/evaluate on already materialized split CSVs; a database and source data are needed to rebuild the upstream ranking dataset and splits.

## Input data, provenance, and access

Raw price files are team-provided; `docs/team_data_setup.md` describes the expected 22-file layout. PostgreSQL is the project's source of truth for loaded prices and target fields. The ranking dataset and walk-forward split CSVs are derived data. The repository's `.gitignore` intentionally ignores all `data/**` except `data/README.md`, in part because data can be large or subject to source terms.

**Do not add raw prices, database dumps, split CSVs, predictions, study databases, or lockbox artifacts to a public branch.** Obtain data only from the team's authorized, access-controlled storage and confirm the recipient is entitled to use it. Do not send credentials in chat, source files, issue comments, or the handoff. Each teammate should obtain their own authorized local copy and configure their own environment; there is no public download URL in this guide.

The processed ranking input is expected under `data/processed/ranking/`, with `ranking_dataset.csv`, `ranking_features.txt`, and generated splits under `splits/round_N/`. The exact R1-R4 and R5-R6 CSVs used for historical results are not published here.

## Features, target, and labels

`data/processed/ranking/ranking_features.txt` is the authoritative model-feature whitelist. It contains **157 unique, nonblank feature names**, no duplicate names, and no observation rows or credentials. Its SHA-256 at inspection was `c23878cb31c2084adc0dce0b002ecf76ec08c8966e2aef95d1c9679b29b3e297`, matching the saved R1-R4 development reproducibility record. The names identify Alpha158EGX technical factors; they are not stock price records. The project owner approved sharing this file. Include `data/processed/ranking/ranking_features.txt` in the handoff branch and preserve its contents and hash exactly; do not edit, regenerate, or reorder it without a reviewed methodology change because its exact hash is bound into the freeze decision. The file is under the project-wide ignored data tree, so branch preparation must deliberately account for that ignore rule.

The model uses exactly those 157 columns. Identifiers (`company_id`, `instrument`), dates (`trade_date`), target metadata/target values, and `LABEL0` are not model features. NaN feature values are retained. Each date is one ranking group with 15 companies.

US-01 computes the six-session forward return per instrument as `adjusted_close[t+6] / adjusted_close[t+1] - 1`; entry is the next eligible session and target maturity is the close of the sixth subsequent actual trading session. The ranking dataset orders stocks by `risk_adjusted_return` descending, breaking ties by instrument ascending, then assigns three companies per grade: ranks 1-3 get grade 4, 4-6 grade 3, 7-9 grade 2, 10-12 grade 1, and 13-15 grade 0. The label is `relevance_grade` (integer 0-4), with LightGBM gains `[0, 1, 3, 7, 15]` as specified by the dataset builder. Do not recalculate targets, grades, or ties in the training workflow.

## Walk-forward and maturity rules

`config/walk_forward_splits.json` is the authoritative outer schedule. It defines expanding chronological windows starting in 2021 and four development rounds (R1-R4), followed by two final lockbox rounds (R5-R6). Preserve it unchanged unless a separately reviewed US-03 methodology change is authorized.

US-01 target labels mature at t+6. The split builder derives entry/exit dates from each company's actual adjusted-close calendar and applies the six-session maturity purge; a training target must mature before the relevant validation/test boundary. Development validation labels also must mature before the first lockbox test date. Each complete daily group must contain 15 distinct companies; duplicate date/instrument observations are rejected. R5 and R6 are distinct held-out test windows, and R6 training may include only the historical rows explicitly deemed eligible by the unchanged US-03 rules.

The split generator validates its generated in-memory segments before it writes CSVs and is covered by regression tests against rereading tests and partial writes. Do not manually edit generated splits. Regeneration requires the authorized raw/database inputs and a review of the resulting split report and hashes.

## LambdaMART and nested selection

The current methodology is defined by `src/egx_mi/models/nested_validation.py`, `src/egx_mi/models/train_ranker.py`, `src/egx_mi/evaluation/ranking_metrics.py`, shared settings in `config/lambdamart.yaml`, and the frozen decision. The YAML also retains baseline-era hyperparameter values; the nested search bounds, trial policy, seeds, and selection rules are explicit in `nested_validation.py` and the versioned decision, not inferred from those baseline values. The ranker is LightGBM `LGBMRanker`, objective `lambdarank`, metric NDCG, primary cutoff NDCG@3, label `relevance_grade`, grouped by `trade_date`, on the 157 whitelisted features. The shared metric computes mean NDCG over daily ranking groups using gain `2**grade - 1`; metric cutoffs used for reporting include 3, 5, and 10.

For each outer round, nested selection uses that round's outer training data only. It creates three expanding chronological inner folds; each validation block has 16 date groups, with six preceding groups purged from the training prefix to prevent target maturity overlap. An independent Optuna TPE study runs 30 trials per round with the predeclared search space and round-specific seeds. Each trial's objective is the arithmetic mean of exactly three inner-validation NDCG@3 values. The winning configuration is selected by that mean; exact ties use the lower trial number. For its three fold best iterations, the final count is their integer median. A fresh model is then refit on the complete outer training window using that count. The corresponding outer validation is only evaluated after this selection and refit; it is not used for the inner choice.

The fixed methodology is not a global hyperparameter set or global iteration count: rounds have independent selections. R5/R6 likewise use the frozen selection procedure with their separately frozen seeds and own eligible training windows. â€œSame configuration/procedureâ€ means identical frozen procedure and search rules, not necessarily identical sampled winners or iteration counts.

## Freeze and lockbox safeguards

The nested freeze decision is schema-versioned and binds the methodology, feature/config/split hashes, implementation integrity records, and R1-R4 development decisions. The canonical decision hash is checked against a separately trusted, reviewer-supplied hash. An editable digest in the manifest is not sufficient approval. The manifest must explicitly be approved; missing or mismatched approval and integrity information fails closed.

`run_lockbox()` validates the freeze before reading test data. The guarded workflow performs each round's nested selection and full-training refit before opening either R5 or R6 test CSV; both models must be ready before test evaluation begins. Direct generic loader access to recognized lockbox paths is also gated. This is an application-level control, not an OS barrier against a user who directly reads a CSV outside the program. Never bypass it with `pandas.read_csv` or an alternate entry point.

Do not edit or approve a freeze manifest as part of routine handoff. Only an authorized human reviewer can approve the exact externally attested decision. After a later approved freeze, the documented invocation shape is:

```powershell
python -m egx_mi.models.train_ranker lockbox `
  --manifest <approved-manifest-path> `
  --approved-freeze-decision-sha256 <reviewer-supplied-trusted-hash>
```

This command must not be run unless that review and external approval have actually occurred. Never put a real approval hash or private approval record in a public handoff.

## Results and interpretation

Results below are descriptive for the saved historical experiments, not profitability evidence or independent future-performance estimates. Four development periods are a small and historically reused validation sample; prior baseline/grid/Optuna experiments examined these same R1-R4 outer validation windows. Nested selection is better separated procedurally but cannot erase that prior exposure.

The nested R1-R4 experiment reported selected iterations R1=10, R2=6, R3=1, R4=8, with outer NDCG@3 values 0.369507, 0.271694, 0.393249, and 0.424536 (mean 0.364747; population SD 0.057159). Mean NDCG@5 was 0.412970 and mean NDCG@10 was 0.562557. See `docs/us04_nested_validation_findings.md` for fold-level records and comparisons.

Earlier, procedurally different experiments include the original baseline, a 16-point grid, a 50-trial global Optuna study, Trial 28 fixed-iteration sensitivity, and Trial 28 internal-validation/refit. The nested findings report these for historical comparison. They are not directly interchangeable because they selected iterations/configurations differently, and Trial 28/grid choices reused the same R1-R4 validation periods. The earlier `docs/us04_findings.md` and `docs/us04_final_methodology_audit.md` are explicitly historical snapshots, not current freeze instructions.

The following R5/R6 values were supplied directly in the handoff request and are transcribed here; no lockbox CSV, prediction, metric artifact, or approval record was opened to verify them. They are final reported lockbox results, not tuning inputs. Do not use them to revise the frozen methodology.

| Round | Evaluation period | NDCG@3 | NDCG@5 | NDCG@10 |
|---|---|---:|---:|---:|
| R5 | Final lockbox | 0.299000 | 0.370461 | 0.584960 |
| R6 | Final lockbox | 0.478248 | 0.436141 | 0.566342 |

These supplied numbers do not make the excluded lockbox artifacts suitable for public distribution. Any broader publication of lockbox results still requires the project owner's disclosure approval.

## Reproducing pipeline vs historical results

**Pipeline reproduction** means running the checked-in code with the same methodology on authorized local inputs. It requires the code/configuration, feature whitelist, exact split inputs (or approved source data/database to regenerate them), and a compatible Python environment. It does not require committing saved models or predictions to Git.

**Historical-result reproduction** additionally requires the exact historical train/validation CSV bytes, feature list and split/config hashes, source revision, resolved package versions, random seeds, and saved Optuna trial/study records. These generated artifacts are ignored and are not included in the handoff branch. A fresh run on changed data, code, package builds, or platform is a new experiment; do not label it an exact reproduction without verifying those inputs and hashes.

## Commands and artifact locations

From repository root, with authorized inputs in place:

```powershell
# Regression suite
python -m pytest

# R1-R4 nested development experiment; use a new output path to avoid overwrite
python -m egx_mi.models.nested_validation --output-dir data/processed/ranking/lambdamart_artifacts/nested_validation_reproduction

```

The nested runner refuses an existing output directory, so use a new, empty path. Do not run the legacy `development` workflow as a substitute: it writes into the baseline artifact directory and can replace baseline-era outputs. Historical search modules `hyperparameter_search.py` and `optuna_tuning.py` are comparison experiments, not the current frozen selection protocol.

Generated outputs belong under `data/processed/ranking/lambdamart_artifacts/`, which is intentionally ignored. Nested outputs typically include per-round Optuna SQLite studies, trial/fold records, winning configurations, histories, refit models, feature importance, outer predictions/metrics, and reproducibility metadata. Do not overwrite an existing experiment directory; use a new path and retain its plan/configuration and hashes. Freeze manifests, approval records, lockbox models/predictions/metrics, and all raw/processed data stay out of public Git unless a separate disclosure decision authorizes otherwise.

## Ranked lists and performance report

`python -m egx_mi.models.ranking_report development|lockbox` turns the saved US-04 refit models into daily ranked lists and per-round NDCG@3/5/10, IC/RankIC and top-3 minus bottom-3 spread reports. Development and lockbox results go to separate output trees, and nothing is refit. See `docs/ranking_results_performance_report.md`.

## Historical report reconciliation

- `docs/us04_findings.md`: original baseline-era implementation/results; not the current nested freeze specification.
- `docs/us04_final_methodology_audit.md`: read-only audit snapshot before the nested methodology was frozen; its then-current approval/lockbox statements are historical.
- `docs/us04_nested_validation_findings.md`: R1-R4 nested development evidence and limitations from that experiment run. It records that R5/R6 had not yet been accessed at that time; do not treat that sentence as a current status assertion.
- `docs/us04_nested_freeze_implementation.md`: implementation/proposal-stage description; statements that the manifest was proposed or lockbox not yet run describe that stage only.
- This document: current handoff-oriented explanation of the nested methodology and procedural safeguards. The R5/R6 table above transcribes values supplied directly for the handoff; no lockbox artifacts were opened to independently verify those values.

## Instructions for future AI agents

1. Read this file, `docs/us03_findings.md`, `config/walk_forward_splits.json`, `config/lambdamart.yaml`, and the nested implementation/tests before proposing code changes.
2. Preserve the 157-feature list, target formula and grade construction, six-session maturity/purge, outer split dates, group size 15, NDCG@3 selection criterion, three-fold/16-date inner-fold design, Optuna TPE budget/search space/seeds, winner tie-break, median-iteration rule, and full-outer-training refit.
3. Do not tune against outer validation or lockbox scores; do not use R5/R6 outputs to revise the frozen procedure. Any methodological change requires explicit human approval and a new versioned decision/hash.
4. Do not open lockbox CSVs, bypass the guarded loader, approve a manifest, or expose trusted hashes unless the user explicitly authorizes the corresponding stage.
5. Do not overwrite saved experiments. New trials and outputs need a separate directory, predeclared plan, source/environment/data hashes, and tests.
6. Protect team data and credentials: never commit `data/**`, `.env`, database URLs, private predictions, study databases, or approval records. When data is missing, direct the teammate to the authorized team storage owner rather than attaching or redistributing it.
7. Report known limitations honestly: previous R1-R4 reuse, only four outer periods, round-specific winners, environmental variation, and no claim of profitability or EGX30 outperformance.

## Proposed handoff inventory

| Classification | Files / paths | Reason |
|---|---|---|
| INCLUDE | `README.md`; `.gitignore`; `config/lambdamart.yaml`; `config/walk_forward_splits.json`; `config/settings.yaml`; `.env.example`; `docker-compose.yml` (base file, without unrelated local whitespace change); `src/egx_mi/__init__.py`; `src/egx_mi/config.py`; `src/egx_mi/db.py`; `src/egx_mi/evaluation/__init__.py`; `src/egx_mi/evaluation/calculate_LR_targets.py`; `src/egx_mi/evaluation/ranking_metrics.py`; `src/egx_mi/evaluation/walk_forward_splits.py`; `src/egx_mi/features/__init__.py`; `src/egx_mi/features/handlers.py`; `src/egx_mi/features/poc_feature_report.py`; `src/egx_mi/features/prepare_ranking_dataset.py`; `src/egx_mi/features/qlib_export.py`; `src/egx_mi/ingestion/__init__.py`; `src/egx_mi/ingestion/quant/__init__.py`; `src/egx_mi/ingestion/quant/load_quant_data.py`; `src/egx_mi/models/__init__.py`; `src/egx_mi/models/train_ranker.py`; `src/egx_mi/models/nested_validation.py`; historical `src/egx_mi/models/hyperparameter_search.py` and `src/egx_mi/models/optuna_tuning.py`; `tests/evaluation/test_ranking_metrics.py`; `tests/evaluation/test_walk_forward_splits.py`; `tests/models/test_train_ranker.py`; `tests/models/test_nested_validation.py`; `tests/models/test_hyperparameter_search.py`; `tests/models/test_optuna_tuning.py`; `docs/QUANT_TRAINING_HANDOFF.md`; `docs/us03_findings.md`; `docs/us04_findings.md`; `docs/us04_final_methodology_audit.md`; `docs/us04_nested_validation_findings.md`; `docs/us04_nested_freeze_implementation.md`; `data/README.md`; `docs/team_data_setup.md`; `pyproject.toml`; `requirements.txt`; `requirements-quant-training.txt`; `scripts/setup.ps1`; `scripts/load_data.ps1`; `db/queries/corrections.sql`; `db/queries/data_quality.sql`;; `tools/qlib_scripts/dump_bin.py`; `database/migrations/V1__reference_and_companies.sql`; `database/migrations/V2__index_membership_calendar.sql`; `database/migrations/V3__market_prices.sql`; `database/migrations/V4__news_and_nlp.sql`; `database/migrations/V5__model_outputs.sql`; `database/migrations/V7__recover_missing_opens_from_egx0.sql`; `database/migrations/V8__create_poc_stock_prices_daily.sql`; `database/migrations/V9__add_poc_feature_warmup_prices.sql`; `database/migrations/V10__correct_poc_open_prices_2022.sql`; `database/migrations/V11__allow_null_match_method.sql`; `database/migrations/V12__add_uasg_historical_prices.sql`; `database/migrations/V13__add_and_backfill_adjusted_close.sql`; `database/migrations/V14__backfill_gbco_adjusted_close_poc.sql`; `database/migrations/V15__add_LR_target_calculation_columns.sql`; `database/migrations/V16__create_poc_target_calculations.sql`; `database/migrations/V17__remove_warmup_rows_from_poc_target_calculations.sql`; `database/migrations/R__views.sql` | Code, safeguards, split definitions, historical evidence, setup and data provenance. The full dependency chain is included for source-data regeneration; raw inputs remain external. Historical searches are not current selection commands. |
| INCLUDE | `data/processed/ranking/ranking_features.txt` (owner approved for sharing; exact 157-name whitelist) | Feature identifiers only; no observations or credentials. Preserve the existing file bytes and hash. |
| NEEDS REVIEW | Database/raw data provision; historical study/model/prediction artifacts | These require separate access and redistribution decisions. |
| EXCLUDE | `.env`, credentials, all raw/processed datasets and split CSVs, lockbox manifests/trusted approval records/hashes, R5/R6 predictions/metrics/models, local virtual environments, unrelated US-01 completion report and POC script, whitespace-only `docker-compose.yml` change | Secrets/private data, generated or environment-specific artifacts, or unrelated work. |

This list is a review plan, not a staged Git list. Branch preparation should happen only after the owner reviews the `NEEDS REVIEW` items and explicitly selects the intended commit set.
