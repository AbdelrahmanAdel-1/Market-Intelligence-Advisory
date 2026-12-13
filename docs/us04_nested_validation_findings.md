# US-04 Nested Chronological Validation — Findings

> **Historical experiment record:** This report records the R1-R4 development run and its state at that time. In particular, its statement that R5/R6 had not yet been accessed is a run-time historical statement, not a claim about current lockbox status. Preserve the results and limitations; use [QUANT_TRAINING_HANDOFF.md](./QUANT_TRAINING_HANDOFF.md) for current handoff guidance.

**Status:** completed development-only experiment; no model approved or frozen.
**Data boundary:** only R1–R4 outer training and validation data were used. No R5/R6 test CSV contents, predictions, or metrics were accessed.
**Conclusion:** the nested selection mechanics worked, but results are unstable and do not establish a single freeze-ready configuration. The historical exposure of R1–R4 also remains a material limitation.

## Executive summary

For each outer round, a separate seeded Optuna TPE study searched 30 configurations using three expanding chronological inner folds. Each fold used an inner-only validation set for NDCG@3 early stopping. The winning configuration was selected by the mean of the three custom inner NDCG@3 values. Its three best iterations were reduced by their median (which is always an integer for three integer values), then a fresh model was refit on the entire corresponding outer training set. Only after selection and refit was that round's outer validation CSV loaded and evaluated once.

All 120 trials completed (30 per round; no failures). The per-round selected iterations were **10, 6, 1, and 8**. Outer NDCG@3 was **0.369507, 0.271694, 0.393249, and 0.424536**; mean **0.364747**, population standard deviation **0.057159**. These results do not support a claim of generalization, are below previously observed validation-selected estimates, and show that inner-selected hyperparameters and iteration counts differ materially by outer window.

The process is methodologically better separated than the previous outer-validation tuning workflows: the new round-specific search code has no outer-validation object or path in its objective. But previous experiments already exposed all four R1–R4 outer validations, and those findings influenced the choice to pursue this procedure. Thus R1–R4 have **not regained perfect historical independence**. R5/R6 remain the only untouched final lockbox, and no approval is justified from this experiment alone.

## Predeclared protocol

The experiment plan was written before the first fit in [experiment_plan.json](../data/processed/ranking/lambdamart_artifacts/nested_validation/experiment_plan.json). The exact folds are in [inner_fold_definitions.json](../data/processed/ranking/lambdamart_artifacts/nested_validation/inner_fold_definitions.json).

- Outer splits and dates were not changed. Each outer training set was loaded separately; only its own training rows were available to its inner study.
- The latest 48 groups in each outer train were assigned to three consecutive validation blocks of 16 dates each. For each fold, the training prefix ended before the six date groups immediately preceding that validation block; those six groups were purged.
- Every date had exactly 15 rows, duplicate date/instrument rows were rejected, and the 15-instrument set was stable across each outer-training calendar. For each retained training date, the US-03 t+6 exit date was checked as the sixth subsequent actual date group and had to be strictly before that fold's validation start. The purged six groups therefore prevent target overlap.
- The folds are expanding: earlier training observations remain in later training prefixes, and validation blocks are ordered and disjoint.
- Search space: `learning_rate` 0.01–0.05 (log); `num_leaves` 7–31 subject to `num_leaves <= min(31, 2**max_depth)`; `max_depth` 3–8; `n_estimators` 100–700; `min_child_samples` 20–80; `feature_fraction` and `bagging_fraction` 0.6–1.0; `lambda_l1` and `lambda_l2` 0.001–10 (log).
- There were 30 trials per outer round (120 total), Optuna `TPESampler`, 10 startup trials, independent studies, sampler seeds 4201–4204, and LightGBM `random_state=42`. No Trial 28 or previous winner was enqueued or used as a privileged initial point.
- Each inner fit used `lambdarank`, `ndcg`, `eval_at=[3]`, 50-round early stopping and the corresponding fold's group vector. The trial score was the arithmetic mean of exactly three NDCG@3 values calculated with the shared metric implementation. The winner maximized that mean; exact ties choose the lower trial number.
- The final iteration count is the median of the three winning-fold best iterations. Since there are exactly three positive integer counts, the median is integral and no rounding is needed.
- Outer validation was excluded from Optuna, stopping, and refit. It was loaded only after that round's selection and refit were completed.

### Fold feasibility and boundaries

The available outer train group counts were 94, 114, 134, and 154, leaving at least 40 training groups in the earliest fold after the purge. All 12 fold checks passed. Dates below are existing signal-date groups; the exact six purged trading dates per fold are preserved in the JSON artifact.

| Outer round | Fold | Inner training dates / groups | Six purged groups | Inner validation dates / groups | Latest retained train target exit |
|---|---:|---|---|---|---|
| R1 | 1 | 2021-08-01–2021-09-26 / 40 | 2021-09-27–2021-10-04 | 2021-10-05–2021-10-28 / 16 | 2021-10-04 |
| R1 | 2 | 2021-08-01–2021-10-19 / 56 | 2021-10-20–2021-10-28 | 2021-10-31–2021-11-21 / 16 | 2021-10-28 |
| R1 | 3 | 2021-08-01–2021-11-11 / 72 | 2021-11-14–2021-11-21 | 2021-11-22–2021-12-13 / 16 | 2021-11-21 |
| R2 | 1 | 2021-08-01–2021-10-26 / 60 | 2021-10-27–2021-11-03 | 2021-11-04–2021-11-25 / 16 | 2021-11-03 |
| R2 | 2 | 2021-08-01–2021-11-17 / 76 | 2021-11-18–2021-11-25 | 2021-11-28–2021-12-19 / 16 | 2021-11-25 |
| R2 | 3 | 2021-08-01–2021-12-09 / 92 | 2021-12-12–2021-12-19 | 2021-12-20–2022-01-11 / 16 | 2021-12-19 |
| R3 | 1 | 2021-08-01–2021-11-23 / 80 | 2021-11-24–2021-12-01 | 2021-12-02–2021-12-23 / 16 | 2021-12-01 |
| R3 | 2 | 2021-08-01–2021-12-15 / 96 | 2021-12-16–2021-12-23 | 2021-12-26–2022-01-17 / 16 | 2021-12-23 |
| R3 | 3 | 2021-08-01–2022-01-09 / 112 | 2022-01-10–2022-01-17 | 2022-01-18–2022-02-09 / 16 | 2022-01-17 |
| R4 | 1 | 2021-08-01–2021-12-21 / 100 | 2021-12-22–2021-12-29 | 2021-12-30–2022-01-23 / 16 | 2021-12-29 |
| R4 | 2 | 2021-08-01–2022-01-13 / 116 | 2022-01-16–2022-01-23 | 2022-01-24–2022-02-15 / 16 | 2022-01-23 |
| R4 | 3 | 2021-08-01–2022-02-07 / 132 | 2022-02-08–2022-02-15 | 2022-02-16–2022-03-09 / 16 | 2022-02-15 |

Each purge range above denotes six actual trading-date groups, not calendar-day arithmetic. The individual dates and 15-row group checks are in the fold-definition JSON.

## Optuna results and selected configurations

All study databases and complete trial records are in separate `outer_round_N/` subfolders under [nested_validation/](../data/processed/ranking/lambdamart_artifacts/nested_validation/). Every trial contains its sampled parameters and per-fold NDCG@3/@5/@10, best iteration, group counts, validation trace and history length. No trials failed.

| Outer round | Winner trial | Completed / failed | Best mean inner NDCG@3 | Fold best iterations | Selected iteration | Selected parameters |
|---|---:|---:|---:|---|---:|---|
| R1 | 29 | 30 / 0 | 0.541001 | 10, 17, 8 | 10 | `depth=5, leaves=12, lr=.018852, min_child=60, feature=.878407, bag=.845319, L1=.0286966, L2=.0257934, max_estimators=144` |
| R2 | 22 | 30 / 0 | 0.519313 | 6, 4, 20 | 6 | `depth=8, leaves=26, lr=.016141, min_child=47, feature=.847257, bag=.900460, L1=.0248230, L2=1.375652, max_estimators=273` |
| R3 | 20 | 30 / 0 | 0.478678 | 109, 1, 1 | 1 | `depth=7, leaves=31, lr=.036441, min_child=74, feature=.665520, bag=.850402, L1=.169429, L2=.0488845, max_estimators=609` |
| R4 | 0 | 30 / 0 | 0.477188 | 8, 6, 16 | 8 | `depth=3, leaves=8, lr=.015870, min_child=69, feature=.721587, bag=.740240, L1=6.393163, L2=.433076, max_estimators=605` |

`feature` means LightGBM column fraction; `bag` means row/bagging fraction. Every round used `subsample_freq=1`, objective `lambdarank`, metric `ndcg`, 157 authoritative features, `relevance_grade` 0–4, `trade_date` groups, and seed 42. The selected iteration is separate from the sampled maximum estimator cap.

### Winning inner-fold scores

| Round | Fold 1 NDCG@3 / best iter | Fold 2 NDCG@3 / best iter | Fold 3 NDCG@3 / best iter | Arithmetic mean |
|---|---|---|---|---:|
| R1 | 0.559847 / 10 | 0.518297 / 17 | 0.544858 / 8 | 0.541001 |
| R2 | 0.513107 / 6 | 0.546789 / 4 | 0.498045 / 20 | 0.519313 |
| R3 | 0.495321 / 109 | 0.479423 / 1 | 0.461290 / 1 | 0.478678 |
| R4 | 0.437663 / 8 | 0.404003 / 6 | 0.589899 / 16 | 0.477188 |

Complete per-iteration histories for every trial/fold are stored in each round's `trials.json` and `trial_fold_results.csv`; selected fold score records are also in `winning_configuration.json`.

The inner-objective distributions indicate optimization was nontrivial: round-wise best-minus-median objective gaps were 0.058940 (R1), 0.060623 (R2), 0.069154 (R3), and 0.037798 (R4). R1's winner was the final scheduled trial (29), so 30 trials may not fully saturate the search. This is not evidence for extending the budget using outer validation; any extension must remain inner-only and predeclared.

## Full outer-training refit and outer validation

Each refit used all rows/groups in that round's original outer training split, no evaluation set, and exactly the median count selected above. The saved LightGBM current iteration and tree count match the selected count. Each outer validation set contained 240 rows in 16 complete groups of 15. Saved prediction rows were independently checked against sorted original R1–R4 validation date/instrument/label rows and aligned one-for-one.

| Round | Full outer train rows / groups | Refit iterations / trees | Outer NDCG@3 | Outer NDCG@5 | Outer NDCG@10 |
|---|---:|---:|---:|---:|---:|
| R1 | 1,410 / 94 | 10 / 10 | 0.369507 | 0.413812 | 0.539463 |
| R2 | 1,710 / 114 | 6 / 6 | 0.271694 | 0.344094 | 0.546460 |
| R3 | 2,010 / 134 | 1 / 1 | 0.393249 | 0.420656 | 0.564877 |
| R4 | 2,310 / 154 | 8 / 8 | 0.424536 | 0.473316 | 0.599429 |
| **Mean** | — | — | **0.364747** | **0.412970** | **0.562557** |
| **Population SD** | — | — | **0.057159** | — | — |

The four outer NDCG@3 results have material variation. R2 is weak; R4 is strongest. Do not mistake the population SD across four historical periods for a reliable estimate of future variability.

## Comparison with previous development evidence

The rows are not directly interchangeable. Baseline, grid, and prior Optuna report scores used each outer validation period for early stopping; grid/Optuna also selected hyperparameters from the same periods. Fixed-count experiments use Trial 28 hyperparameters with no early stopping, but Trial 28 itself was selected using the same outer periods. The previous internal-refit experiment selected iterations on internal blocks but also used Trial 28, inheriting its hyperparameter-selection exposure. The new procedure uses independently tuned, round-specific configurations on inner folds, refits on the full outer train, then reports outer validation.

| Procedure | R1/R2/R3/R4 NDCG@3 | Mean NDCG@3 | Population SD | Mean NDCG@5 | Mean NDCG@10 |
|---|---|---:|---:|---:|---:|
| Original baseline, outer-selected iterations 1/2/8/57 | .393154 / .370601 / .528144 / .560893 | .463198 | .082527 | .487153 | .604022 |
| 16-point grid winner, outer-selected 5/40/59/41 | .423557 / .344297 / .529052 / .569904 | .466702 | .088576 | .488201 | .602007 |
| Prior Optuna Trial 28, outer-selected 1/4/1/54 | .513685 / .588222 / .546043 / .572210 | .555040 | .028227 | .583749 | .667262 |
| Trial 28 fixed 3 | .281168 / .495833 / .359869 / .503191 | .410015 | .093758 | .464414 | .589797 |
| Trial 28 fixed 5 | .271484 / .552467 / .432821 / .501582 | .439589 | .105936 | .474892 | .592514 |
| Trial 28 fixed 10 | .296230 / .415967 / .343368 / .412873 | .367110 | .050172 | .432015 | .574366 |
| Trial 28 fixed 20 | .404725 / .319039 / .371254 / .476375 | .392848 | .057078 | .423268 | .579850 |
| Trial 28 fixed 40 | .330050 / .324069 / .379076 / .528796 | .390497 | .082649 | .454009 | .565346 |
| Trial 28 fixed 54 | .341479 / .322906 / .423512 / .572210 | .415027 | .098329 | .463450 | .570453 |
| Prior Trial 28 internal stopping + full-train refit, 41/1/2/53 | .326861 / .353770 / .522204 / .556753 | .439897 | .100778 | .498229 | .606944 |
| **New nested procedure** | **.369507 / .271694 / .393249 / .424536** | **.364747** | **.057159** | **.412970** | **.562557** |

These comparisons show the nested procedure's outer mean below every listed prior mean, while its population SD is relatively low. Because prior procedures used outer scores for selection and all four periods were already examined historically, this does not imply the new procedure is inferior in future data; it does show there is no empirical basis to claim it improves the reported R1–R4 results. Conversely, the higher earlier scores cannot be treated as unbiased evidence.

## Historical exposure, limitations, and freeze readiness

1. **Historical validation reuse remains.** Baseline, grid search, 50-trial Optuna and fixed sensitivity already examined R1–R4 outer results. The nested procedure prevents its new hyperparameter and iteration selection from using its corresponding outer period, but cannot undo the prior exposure or decisions it influenced. No independence claim is made.
2. **Inner search has its own adaptive selection.** Thirty TPE trials maximize a three-fold mean. This is intended inner selection; outer scoring evaluates the selection procedure. One winner at the final trial suggests the predeclared budget may not exhaust the space.
3. **Fold winners are not stable across rounds.** The four hyperparameter sets differ, and R3 winner's fold best iterations (109, 1, 1) collapse to a median of 1. This signals strong period/fold dependence. There is no predeclared aggregation rule in this experiment to turn four independently selected configurations into one globally selected R5/R6 configuration.
4. **Only four outer periods.** Outer means/SDs are descriptive, with low power and confounding between time-period effects and expanding training sizes. They do not prove generalization.
5. **Historical model-selection optimism remains.** The previous winning Optuna candidate was selected from the same four outer periods. Nested selection here does not restore an untouched development benchmark.
6. **Warning behavior.** LightGBM emitted many `No further splits with positive gain` warnings on small folds; all 120 trials and four refits completed, with no failed trials. These warnings merit model-capacity review but did not stop the fits.
7. **Artifact/source identity.** The reproducibility record includes config, split, feature, training inputs, all study databases, code/tests and pre-existing artifact snapshot hashes. The external freeze mechanism still depends on the documented human-controlled approval digest and is not a code-signing system.

**Recommendation:** not ready for freeze approval. The nested design is a better-controlled development method, but the results reveal unstable round-specific winners, low R2 outer performance, incomplete search saturation evidence, historical outer-period exposure, and no global winner aggregation policy for the two lockbox rounds. Before a freeze, define and review a single final selection rule using development information only, state how four round-specific candidates produce one frozen configuration (or instead predeclare a final inner-only study on permitted mature development data), bind source/environment identity, and preserve the independent R5/R6 review. Do not use lockbox outcomes to repair these shortcomings.

## Verification, artifacts, and protection

- Fold feasibility, chronology, duplicate checks, stable 15-instrument groups, six-date purge and strict t+6 maturity assertions passed for all 12 folds.
- Every round had one independent SQLite TPE study with 30/30 completed trials; all selected trial records contain three per-fold outcomes.
- Outer validation was not an argument to the study objective or any `fit()` call. Each refit used its full corresponding outer train at the selected count. Tree counts matched selected counts.
- Outer prediction keys/labels aligned with all 240 corresponding validation rows per round.
- **Tests:** focused new tests: 11 passed. Full suite: **89 passed, 3 skipped**. Tests cover fold design/purge, invalid groups, iteration median, parameter mapping, inner-only objective inputs, preflight loading only R1–R4 training, overwrite refusal, and outer validation access ordering with a mocked refit.
- The pre-run snapshot covered 116 existing files across the prior experiments, reports, config, source/tests, baseline artifacts and freeze manifest; post-run hashes matched. The manifest still reads `approved: false`, selected iteration count 5. No previous study or report was changed.
- R5/R6 test CSV contents, predictions and metrics were never accessed. No lockbox evaluation or approval was performed.

Detailed artifacts are in [lambdamart_artifacts/nested_validation/](../data/processed/ranking/lambdamart_artifacts/nested_validation/): experiment plan, fold definitions, four independent SQLite DBs, trial JSON/CSV with per-fold histories, winning configs, refit models, feature importance, predictions, per-round/aggregate metrics and reproducibility hashes.
