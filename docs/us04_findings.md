# US-04 LambdaMART training workflow

> **Historical record:** This report documents the original baseline-era US-04 workflow and its state when written. Its proposed iteration count, freeze status, lockbox instructions, and environment narrative are not the current frozen nested methodology. Use [QUANT_TRAINING_HANDOFF.md](./QUANT_TRAINING_HANDOFF.md) for current guidance; retain this file as historical evidence.

## Status

The development implementation and its audit corrections are complete. The proposed freeze manifest remains **unapproved** (`approved: false`). No lockbox workflow was run, and this document makes no lockbox performance claim.

## Architecture and data

- Development uses only `data/processed/ranking/splits/round_{1..4}/{train,validation}.csv`; rounds 5–6 remain lockbox inputs.
- `data/processed/ranking/ranking_features.txt` is the authoritative ordered 157-feature whitelist. The loader selects exactly those columns, ignores other columns, rejects known ID/target names in the whitelist, and passes feature NaNs through to LightGBM.
- `relevance_grade` is an integer label in `[0,4]`; `trade_date` defines a ranking group. Rows are sorted by normalized date and instrument, duplicate instrument/date and company/date observations are rejected, and every date must contain exactly 15 rows.
- `src/egx_mi/models/train_ranker.py` implements loading/validation, independent development training, a history-only recovery command, artifact generation, freeze validation, and a guarded lockbox workflow. `src/egx_mi/evaluation/ranking_metrics.py` implements mean daily NDCG@k with gain `2^grade-1`.
- US-03 split files, implementation, and methodology are unchanged.

## Model specification and development methodology

The model is `lightgbm.LGBMRanker` with LightGBM 4.7.0, objective `lambdarank`, metric `ndcg`, and validation cutoff `eval_at=[3]`. The configured hyperparameters are learning rate 0.03, 7 leaves, minimum child samples 50, column sampling 0.8, row sampling 0.8 with frequency 1, L2 regularization 1.0, maximum 500 estimators, and random state 42. Seven leaves is the conservative low end of the requested range, fixed before lockbox access.

Each of rounds 1–4 trains independently. Only its validation segment is supplied for early stopping (patience 50); group sizes are provided for training and validation. The development report records the best iteration and NDCG@3 for every round, their arithmetic mean, population standard deviation, and median best iteration. The proposed fixed count remains the required median, **5**. No lockbox data informs selection.

## Development results

The original development report is preserved at `data/processed/ranking/lambdamart_artifacts/development_report.json`. Its measured results are:

| Round | Best iteration | Reported validation NDCG@3 |
|---:|---:|---:|
| 1 | 1 | 0.39315449366618194 |
| 2 | 2 | 0.3706014410665298 |
| 3 | 8 | 0.5281444824467447 |
| 4 | 57 | 0.5608934394981037 |

Mean is 0.46319846416939003; population standard deviation is 0.08252675321664843; median best iteration and proposed fixed count are both 5.

### Per-iteration validation traces

The original saved best-iteration models did not contain validation metrics from every preceding boosting round. Recovering the requested histories therefore required a **development-only re-fit**. It used only rounds 1–4 train/validation data and wrote a separate file, leaving the existing models, predictions, per-round metrics, development report, and proposed iteration count untouched. The history run retained the same best iterations; its best scores differ from the original report only in final floating-point digits.

`data/processed/ranking/lambdamart_artifacts/development_history_audit/validation_history.csv` contains, for every boosting iteration, round number, iteration, training iteration, validation NDCG@3, best iteration, and best validation score.

| Round | Recorded iterations | Best iteration | Best score from trace |
|---:|---:|---:|---:|
| 1 | 51 | 1 | 0.3931544936661818 |
| 2 | 52 | 2 | 0.37060144106652976 |
| 3 | 58 | 8 | 0.5281444824467448 |
| 4 | 107 | 57 | 0.5608934394981037 |

The variation remains material. The train windows expand from 94 to 154 date groups, while each validation segment is a different period with 16 groups. The current results cannot isolate training-window growth from time-period effects. The trace shows the selected score and subsequent validation values; it does not establish that median 5 is a stable common optimum. The median policy remains unchanged as requested.

## Audit findings and corrections

- The lockbox gate verifies the current YAML and authoritative feature-list hashes against the proposal, plus a canonical decision hash and consistency of decision fields against the config and development outcomes.
- Approval requires `approved: true`, `status: "approved"`, and an externally supplied `--approved-freeze-decision-sha256` command-line value that equals the canonical digest of `freeze_decision`. The approved digest is not read from the manifest, `.env`, or another repository file. Recalculating the ordinary manifest digest after changing the decision does not change the trusted command-line approval value and therefore fails the gate.
- **Human approval procedure:** review the configuration, feature list, development report, validation histories, and complete `freeze_decision`; independently compute/verify its canonical SHA-256; record that exact digest through the team's trusted approval channel; then, only after approval, set the manifest's `approved` and `status` fields and supply the approved digest to the lockbox command. Do not derive approval by blindly copying a potentially modified ordinary manifest digest.
- **Trust boundary:** the SHA-256 digest is public and is not a signature. The mechanism assumes only an authorized reviewer/operator can supply the trusted command-line hash to the lockbox process. Anyone able to launch the process and supply arbitrary arguments can simulate approval; use access-controlled release tooling or a detached signature if signer identity and non-repudiation are required. This is application-level protection, not an operating-system barrier against arbitrary direct file reads.
- `load_ranking_data` detects `round_5/test.csv` and `round_6/test.csv` paths and validates the same external approval before calling `pd.read_csv`. `run_lockbox` validates first and passes the trusted digest through to the loader. The US-03 splitter validates generated test segments in memory before writing them and no longer rereads its test outputs. Other non-model uses of general file-reading APIs remain outside this workflow gate.
- Feature importance is now calculated with `iteration=best_iteration_`, matching the best-iteration model saved to disk.
- Tests now assert configured model parameters, objective/metric/cutoff/group wiring, pre-access freeze rejection for protected changes, exact hand-calculated NDCG, history formatting, and best-iteration importance behavior.

## Freeze and lockbox procedure

The normal development workflow regenerates a proposed manifest with `approved: false`. Review the development report and traces before approval. Approval is a separate human action: set the manifest approval fields and provide the independently approved decision digest through the lockbox command-line argument. Any change to configuration, features, iteration, objective, labels, procedure metadata, or model-selection decision requires a new review and a newly supplied trusted hash.

After the independent review and approval, run `python -m egx_mi.models.train_ranker lockbox --approved-freeze-decision-sha256 <reviewer-approved-hash>`. The workflow validates the complete freeze decision before opening either lockbox segment. It then trains separate models on the respective round training files at the one frozen iteration count, without a validation set or early stopping. Round 6 historical training rows remain governed by the existing US-03 split. Lockbox must not tune or change the approved decision.

## Environment and Windows reproduction

### Interpreter and dependencies

The successful training and history-only run used **Python 3.13.5** in a separate temporary virtual environment. The earlier Python 3.11.9 project environment was not usable because its base interpreter path was unavailable; it was not the successful training environment. For reproducing these results, use Python 3.13 (the tested patch was 3.13.5). `pyproject.toml` currently declares a broader `requires-python >=3.9`; that metadata is not a certification of identical results on every supported Python version.

The successful environment had pandas 3.1.2, NumPy 2.5.5, PyYAML 6.0.4, python-dotenv 1.2.4, LightGBM 4.7.0, scikit-learn 1.10.0, and pytest 9.2.0 (with supporting dependencies including SciPy 1.18.1). The model optional dependencies now explicitly include scikit-learn for the `LGBMRanker` sklearn API. The workflow itself does not use Qlib, although the project's `model` extra retains the existing Qlib dependency.

### Clean Windows setup

From the repository root in PowerShell, with the Python 3.13 launcher available:

```powershell
py -3.13 -m venv .venv-us04
.\.venv-us04\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
python -m pip install "lightgbm==4.7.0" scikit-learn pytest
python -m pytest
python -m egx_mi.models.train_ranker development
```

The project model extra can also be installed with `python -m pip install -e ".[model,dev]"`; it includes Qlib, which this particular LTR pipeline does not call. For strict repeatability, pin the full resolved environment (including the Python patch version), since most core dependency ranges are intentionally not pinned in the project metadata.

The history-only recovery command is `python -m egx_mi.models.train_ranker development-history`. It re-fits development rounds 1–4 to recover their evaluation trace and writes only the separate history artifact; it does not overwrite the original development report or model artifacts.

## Artifacts

- `config/lambdamart.yaml`: model and workflow configuration.
- `data/processed/ranking/lambdamart_artifacts/development_report.json`: original aggregate development results and hashes.
- `data/processed/ranking/lambdamart_artifacts/freeze_manifest.json`: proposed, unapproved manifest with canonical decision and decision hash.
- `data/processed/ranking/lambdamart_artifacts/round_N/`: original best-iteration LightGBM models, validation predictions, feature importance, and round metrics.
- `data/processed/ranking/lambdamart_artifacts/development_history_audit/validation_history.csv`: full histories recovered in the development-only audit rerun.

## Remaining limitations

- The 16-group validation windows are small and period-specific; iteration stability is not established by four rounds.
- The SHA-256 mechanism detects edits that are not accompanied by a recomputed digest, but does not provide signer identity or cryptographic authorization.
- Exact environment reproduction requires a pinned resolved environment beyond the broad dependency ranges currently declared.
- No round 5/6 test data has been opened or evaluated; no freeze approval has been made.
