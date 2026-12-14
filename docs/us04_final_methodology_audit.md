# US-04 Final Methodology Audit — LightGBM LambdaMART

> **Historical audit snapshot:** This read-only audit predates adoption of the nested methodology. Its conclusions, candidate recommendations, and statements about then-current manifest/lockbox status describe that review point only. It is preserved as evidence, not current operating instruction. See [QUANT_TRAINING_HANDOFF.md](./QUANT_TRAINING_HANDOFF.md) for current guidance.

**Audit type:** read-only evidence and methodology review
**Evidence boundary:** development rounds R1–R4 only; no R5/R6 test CSV contents, predictions, or metrics were read.
**Verdict:** **PASS WITH CONCERNS — NOT READY FOR FREEZE APPROVAL**

## 1. Executive verdict

The core ranking-data handling, chronological split construction, NDCG@3 alignment, and guarded training flow are broadly coherent from code and saved artifacts. The proposed baseline is reproducible enough to inspect from saved config, reports, feature and split hashes, and per-round artifacts. The Optuna and grid-search experiments are also traceable, and the later sensitivity and internal-refit reports appropriately distinguish their training procedures.

However, the evidence does **not** justify selecting a final model/iteration policy with confidence. There are only four development validation periods, and Trial 28 was selected after 50 adaptive trials on those same periods. Its best objective is 0.081645 above the median trial objective; this is a measure of selection separation, **not** a valid estimate of the amount of optimism. There is no independent development holdout to estimate that optimism. Iteration results are also highly period-dependent: baseline best iterations are 1, 2, 8, and 57; the grid winner's are 5, 40, 59, and 41; Trial 28's are 1, 4, 1, and 54; and internal selection chose 41, 1, 2, and 53.

**Recommendation:** do not designate Trial 28 or any fixed count as the final configuration yet. If a candidate procedure must be carried forward for review, chronological internal validation followed by full-outer-training refit is methodologically preferable to using the outer validation set for early stopping. But it is not empirically established as stable, its round-specific counts vary substantially, and its R1/R2 refit results are weak. Keep the current baseline configuration and median count 5 as a *proposal only*, not as an evidence-proven winner. The current manifest is explicitly unapproved.

R5/R6 should remain sealed until the team chooses and documents one complete procedure, independently reviews the decision, binds it to the exact configuration/features/code/environment, and supplies the trusted approval digest required by the guarded workflow. No lockbox result should be used to tune or change that decision.

## 2. Evidence reviewed

The review read the complete project findings and experiment reports, plus the configuration, selected saved artifacts, and relevant implementation/test code:

- [docs/us04_findings.md](./us04_findings.md) and [docs/us03_findings.md](./us03_findings.md).
- [config/lambdamart.yaml](../config/lambdamart.yaml), [config/walk_forward_splits.json](../config/walk_forward_splits.json), [development_report.json](../data/processed/ranking/lambdamart_artifacts/development_report.json), and [freeze_manifest.json](../data/processed/ranking/lambdamart_artifacts/freeze_manifest.json).
- Baseline R1–R4 `metrics.json` files and the full saved baseline/grid/Optuna comparison at [three_way_comparison.md](../data/processed/ranking/lambdamart_artifacts/optuna_search/three_way_comparison.md).
- Full [grid-search findings](../data/processed/ranking/lambdamart_artifacts/hyperparameter_search/findings_report.md), [Optuna findings](../data/processed/ranking/lambdamart_artifacts/optuna_search/findings_report.md), [fixed-iteration sensitivity findings](../data/processed/ranking/lambdamart_artifacts/optuna_iteration_sensitivity/findings_report.md), and [internal-validation/refit findings](../data/processed/ranking/lambdamart_artifacts/internal_validation_experiment/findings_report.md).
- [train_ranker.py](../src/egx_mi/models/train_ranker.py), [hyperparameter_search.py](../src/egx_mi/models/hyperparameter_search.py), [optuna_tuning.py](../src/egx_mi/models/optuna_tuning.py), [ranking_metrics.py](../src/egx_mi/evaluation/ranking_metrics.py), [walk_forward_splits.py](../src/egx_mi/evaluation/walk_forward_splits.py), and associated model/evaluation tests.
- Optuna `trials.csv`, `search_space.json`, best-trial and comparison artifacts; grid winner/results; fixed-iteration metrics/comparison; internal split/history/metrics/reproducibility artifacts.

The 50 saved Optuna objectives were summarized read-only: minimum 0.425803, median 0.473395, 75th percentile 0.487739, maximum 0.555040, mean 0.473246, population SD 0.024527. The maximum-minus-median gap is 0.081645. Trial outcomes are adaptive and should not be treated as independent draws for a formal statistical correction.

## 3. Methodology assessment

### 3.1 Data integrity and ranking construction — PASS, with a traceability caveat

`load_ranking_data()` in [train_ranker.py](../src/egx_mi/models/train_ranker.py#L65) loads the authoritative feature file, requires 157 unique features, rejects listed identifier/target metadata names in the whitelist, selects only the whitelist into `X`, sorts stably by normalized `trade_date` and `instrument`, rejects duplicate date/instrument and date/company observations, rejects missing/non-integer/out-of-range relevance labels, and requires exactly 15 observations per date. The frame retains metadata for alignment, but those fields are not selected into `X`. Numeric feature NaNs are not imputed.

The saved config defines `relevance_grade` 0–4 and `trade_date` grouping. [ranking_metrics.ndcg_at_k()](../src/egx_mi/evaluation/ranking_metrics.py#L7) checks contiguous group sizes cover all observations, uses gain `2^grade - 1`, computes discounted gain per group, and averages daily NDCGs. LightGBM training is configured for `lambdarank`, `ndcg`, and `eval_at=[3]`; that is aligned with a portfolio that selects three names. NDCG@5/@10 are supplementary.

The split files and reports identify the 157-feature list and preserve 15-name daily groups. Hashes make the feature/config and development CSV inputs traceable. One audit limitation is that the freeze decision does not bind to a source-code revision or fully locked dependency environment; a matching config/feature hash alone does not guarantee identical executable behavior.

### 3.2 Temporal leakage and target maturity — PASS for the reviewed development process

US-03 derives each instrument's entry at its next actual price session (t+1) and target exit at t+6 in [derive_target_dates()](../src/egx_mi/evaluation/walk_forward_splits.py#L124). `_segment_rows()` retains training rows only when target exit is at or before the round cutoff and requires development validation outcomes to mature strictly before the pre-lockbox freeze cutoff ([walk_forward_splits.py](../src/egx_mi/evaluation/walk_forward_splits.py#L160)). The checked split config defines expanding chronological development periods, with round cutoffs preceding validation starts; the four validation periods are distinct. Existing US-03 tests cover target maturity, group integrity, and boundary enforcement.

The internal experiment took the latest 16 groups from each outer training set as internal validation and purged the six preceding signal-date groups so the latest earlier training targets exited before internal validation began. Its saved boundaries and checks show 72/92/112/132 internal training groups and 16 validation groups for R1–R4. The internal validation groups were already members of each generated outer training set, so their labels were mature by the outer cutoff. This is consistent with US-03's t+6 maturity rule and preserves chronology. No R5/R6 content was consulted for this conclusion.

### 3.3 Validation and iteration selection — PASS for mechanics; CONCERN for evidence strength

The baseline/grid/Optuna development fits use each round's own training groups and validation groups. `_fit_development_model()` passes training groups and a single validation set/group vector, with NDCG@3 and early stopping ([train_ranker.py](../src/egx_mi/models/train_ranker.py#L118)). Optuna loads only R1–R4 data and independently fits one model per round in `_objective_factory()` ([optuna_tuning.py](../src/egx_mi/models/optuna_tuning.py#L125), [line 191](../src/egx_mi/models/optuna_tuning.py#L191)). Its objective is the arithmetic mean of exactly four round NDCG@3 values ([line 117](../src/egx_mi/models/optuna_tuning.py#L117)).

The internal procedure is a defensible *process* for selecting iterations without using outer validation to stop training: select using an inner chronological block, then refit at that iteration count on the full outer training data. Its saved report indicates outer validation was loaded only after selection/refit and never passed to `fit()`. It does not create an unbiased final estimate here, because the Trial 28 hyperparameters were already chosen using the same four outer validation periods. Moreover, each internal block is only 16 date groups and there is one inner holdout per round; selected iterations 41/1/2/53 show substantial instability. This experiment does not prove internal validation is stable or optimal.

### 3.4 Metric alignment — PASS

Both LightGBM early stopping and the Optuna/grid objectives use NDCG@3. The shared evaluator uses the same intended relevance gain convention and daily group averaging for NDCG@3/@5/@10. NDCG@3 matches the top-three-stock use case. Results at NDCG@5/@10 are informative secondary measures, not the model-selection objective.

### 3.5 Reproducibility and freeze integrity — PASS WITH CONCERNS

The baseline report and manifest record the current YAML hash `4eaf0f1594f0688aeb62a438bfb246fed20c9ffb36a06e31660b7d3c10ea7277` and feature-list hash `c23878cb31c2084adc0dce0b002ecf76ec08c8966e2aef95d1c9679b29b3e297`; the current split config hash is `25e3d9dfaf6e16752fbd2b9d3665c848d9d76e39323d7c148f2217e0872d4260`. Baseline, grid, Optuna, sensitivity, and internal-refit reports provide progressively more complete parameters, metrics, histories, predictions, input hashes, and package metadata. The clean Windows instructions in US-04 findings target Python 3.13 and the successful runs record Python 3.13.5 and LightGBM 4.7.0.

Important limitations:

- `pyproject.toml` dependency ranges are broad; the docs themselves say exact reproduction needs a pinned resolved environment. No single lockfile is bound into the freeze decision.
- The freeze decision contains configuration and feature hashes, the procedure version/settings, selection criteria, and development results, but it does not hash the training/evaluation source tree, the exact US-03 implementation revision, or package environment. A code change could retain the same `us04-lambdamart-v1` string and still pass the current config/feature hash checks. Before a freeze, record and independently review the source revision or source-tree digest and resolved dependency lock/environment.
- The external approved hash is not a signature. As documented in [us04_findings.md](./us04_findings.md), its security assumes an authorized reviewer/operator controls the trusted command-line value. Someone with unrestricted access to invoke the program can supply an arbitrary digest and set manifest flags. This is an application gate, not an OS-level barrier to reading files.
- In the current manifest, `approved` is false, `status` is proposed, and the proposed iteration count is 5. The proposed decision still describes the baseline YAML, not the unapproved Optuna candidate. Any model/procedure change requires an entirely new freeze decision and approval.

## 4. Comparative development results

All rows below use the same four outer validation periods, shared NDCG implementation, and daily ranking groups, but they are **not equivalent estimands**. Early-stopping rows selected iterations on the reported outer validation data; fixed rows fit a pre-set count and evaluate afterward; internal-refit selected counts on inner validation, refit full outer training, then evaluated outer validation. Population SD is across the four outer NDCG@3 scores.

| Candidate/procedure | Iterations R1/R2/R3/R4 | R1 NDCG@3 | R2 | R3 | R4 | Mean @3 | Pop. SD @3 | Mean @5 | Mean @10 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline config, outer early stopping¹ | 1 / 2 / 8 / 57 | 0.393154 | 0.370601 | 0.528144 | 0.560893 | 0.463198 | 0.082527 | 0.487153 | 0.604022 |
| Grid winner, outer early stopping¹ | 5 / 40 / 59 / 41 | 0.423557 | 0.344297 | 0.529052 | 0.569904 | 0.466702 | 0.088576 | 0.488201 | 0.602007 |
| Optuna Trial 28, outer early stopping¹ | 1 / 4 / 1 / 54 | 0.513685 | 0.588222 | 0.546043 | 0.572210 | 0.555040 | 0.028227 | 0.583749 | 0.667262 |
| Trial 28 fixed 3 | 3 / 3 / 3 / 3 | 0.281168 | 0.495833 | 0.359869 | 0.503191 | 0.410015 | 0.093758 | 0.464414 | 0.589797 |
| Trial 28 fixed 5 | 5 / 5 / 5 / 5 | 0.271484 | 0.552467 | 0.432821 | 0.501582 | 0.439589 | 0.105936 | 0.474892 | 0.592514 |
| Trial 28 fixed 10 | 10 / 10 / 10 / 10 | 0.296230 | 0.415967 | 0.343368 | 0.412873 | 0.367110 | 0.050172 | 0.432015 | 0.574366 |
| Trial 28 fixed 20 | 20 / 20 / 20 / 20 | 0.404725 | 0.319039 | 0.371254 | 0.476375 | 0.392848 | 0.057078 | 0.423268 | 0.579850 |
| Trial 28 fixed 40 | 40 / 40 / 40 / 40 | 0.330050 | 0.324069 | 0.379076 | 0.528796 | 0.390497 | 0.082649 | 0.454009 | 0.565346 |
| Trial 28 fixed 54 | 54 / 54 / 54 / 54 | 0.341479 | 0.322906 | 0.423512 | 0.572210 | 0.415027 | 0.098329 | 0.463450 | 0.570453 |
| Trial 28 internal stop + full outer-train refit | 41 / 1 / 2 / 53 | 0.326861 | 0.353770 | 0.522204 | 0.556753 | 0.439897 | 0.100778 | 0.498229 | 0.606944 |

¹ These scores select the boosting iteration on the same outer validation period being reported, and therefore are validation-selected/descriptive rather than unbiased generalization estimates. Grid/Optuna additionally select hyperparameters by aggregating those same periods. Fixed sensitivity scores remove the per-fit early-stopping choice but still use Trial 28, which was selected on these periods; choosing a count after inspecting the six sensitivity outcomes also introduces additional adaptive selection if the same table is used to choose it.

The grid winner improves the baseline mean NDCG@3 by only about 0.0035 and has higher population SD; its R2 score falls while its R1/R4 scores rise. It is not a robustly established improvement. Trial 28 has the highest displayed average and lowest displayed SD, but its adaptive search reused the same four periods 50 times. Fixed count 5 has the best fixed-count mean; fixed count 10 has the lowest fixed-count SD; neither dominates. The internal-refit mean is nearly the fixed-5 mean, but its population SD is high and its R1/R2 results are low. The small number of periods makes every mean and SD descriptive.

## 5. Hyperparameter selection bias

The Optuna objective is correctly recorded as the mean of four NDCG@3 scores, but Trial 28 was selected as the maximum among 50 TPE trials evaluated on the same R1–R4 validations. The study's objective distribution has median 0.473395 and max 0.555040. The best-vs-median gap (0.081645) and best-vs-75th-percentile gap (0.067301) show a notable winner separation. Because trials are adaptive, the score distribution is not an independent sample from which to calculate a valid optimism correction. The precise optimism cannot be quantified from these artifacts alone; it is plausibly material and the selected score should be treated as optimistic.

The grid also selected its winner using the same four validation periods, and the fixed-count sensitivity inspected six additional procedures on them. The internal experiment avoids using outer validation for iteration selection, but inherits Trial 28's hyperparameter-selection bias. None of these experiments supplies a fresh, untouched development evaluation. R5/R6 must not be used to retroactively fix this bias or choose among candidates; if used, they are a final lockbox assessment after a complete freeze.

## 6. Iteration-policy assessment

- **Baseline policy:** best counts 1/2/8/57; median 5. This follows the original documented median rule, but the spread (1–57) means the median is a convention, not evidence of a common optimum.
- **Grid winner:** 5/40/59/41; median 40.5, rounded half-up to 41. Its outer-validation early-stop scores only slightly improve average over baseline and vary by period.
- **Optuna Trial 28:** 1/4/1/54; median 2.5, proposed count 3. Three rounds stop almost immediately while R4 prefers 54. The 3-iteration sensitivity mean is 0.410015 (SD 0.093758), not an especially stable result.
- **Fixed Trial 28 sensitivity:** 5 has the highest mean NDCG@3 (0.439589); 10 has the lowest SD (0.050172); count 20 has mean 0.392848 and SD 0.057078. Performance is non-monotonic and no fixed count dominates on both mean and consistency. The sensitivity report's provisional count 20 is a trade-off, not a validated optimum.
- **Internal selection/refit:** selected 41/1/2/53 (median 21.5 if mechanically reduced to one count). This is a variable-count procedure, not a directly tested global fixed-count policy. Its outer scores are from full-train refits and should not be conflated with outer-stop or fixed-fit results. Replacing the round-specific counts with a median of 21.5 would be a new, untested method.

**Conclusion:** no iteration policy is sufficiently justified as a final frozen choice. In particular, neither proposed 3 nor baseline proposed 5 is validated as a stable common iteration count. Internal chronological early stopping plus full-training refit is the preferable *candidate procedure for future evaluation design* because it separates iteration selection from outer evaluation, but the available four folds do not establish its stability or superiority. No final configuration is recommended at this point.

## 7. Risks and limitations

1. **Major — adaptive validation reuse.** Fifty Optuna trials, a 16-way grid, and six fixed-count variants all reuse four validation windows. Report any candidate score as development-selection evidence, not an unbiased estimate.
2. **Major — only four outer periods.** Round means/SDs are unstable summaries with no credible significance conclusion; dates differ and training windows expand, so period effect and sample-size effect are confounded.
3. **Major — unstable iteration selection.** Across baseline, grid, Optuna, and internal procedures, selected counts differ sharply. The fixed sensitivity exhibits a performance/consistency trade-off, with no dominant count.
4. **Major — incomplete executable attestation.** The freeze decision binds config/features and descriptive procedure decisions, but not code revision or resolved environment. Record those before freeze review/lockbox execution.
5. **Moderate — approval trust boundary.** A reviewer-supplied SHA-256 is not a cryptographic identity/signature and depends on access control around the approval channel/CLI. The current manifest is unapproved, which correctly blocks the guarded code path.
6. **Moderate — environment pinning.** Python 3.13.5 / LightGBM 4.7.0 was successful, but project dependency ranges are broad; exact re-execution requires a fully pinned environment artifact.
7. **Moderate — validation window length.** Sixteen daily groups are feasible for NDCG@3 computation and reflect the existing split blocks, but each inner validation score is noisy and one contiguous block cannot show temporal robustness.

## 8. Freeze-readiness decision and conditions for lockbox

**Freeze approval is not justified by the current evidence.** The manifest remains `approved: false`, `status: proposed_pending_human_approval`, and proposed iteration count 5. It represents the baseline config, not a reviewed adoption of the grid or Optuna candidate. No freeze decision or approval status was changed in this audit.

Before either R5 or R6 test CSV may be accessed, all of the following should be completed without looking at any lockbox contents:

1. Select exactly one model configuration and one fully specified training/iteration-selection procedure, or explicitly decide that the current baseline remains the candidate. Document why in light of R1–R4 performance and selection bias; do not rely only on the maximum mean.
2. Document that all prior development scores were used adaptively, that no unbiased generalization claim is available, and that lockbox evaluation is final assessment only—not another tuning round.
3. Freeze the exact YAML, feature-list hash, split-definition hash, training/evaluation source revision/tree digest, procedure version, label/objective/group/metric settings, iteration rule, and a pinned environment/dependency lock. Reconcile the proposed manifest with the selected candidate; do not leave baseline and Optuna decisions mixed.
4. Independently recompute the canonical decision digest and have an authorized reviewer attest to that exact digest through a controlled trusted channel. Set approval fields only after review, and pass the trusted digest via the guarded command. The external digest must not be copied from an untrusted edited manifest without verification.
5. Confirm automated pre-read gates fail closed, `approved` is exactly true, manifest/config/feature/source/environment/decision hashes match, the decision is complete and immutable, and R5/R6 use the same approved configuration and training procedure. Round 6 may include only US-03-eligible mature historical training rows.
6. Preserve an audit log of the approved digest, reviewer, timestamp, code/environment identity, and the exact lockbox invocation. Report R5 and R6 outcomes without changing the frozen decision; any future changes require a new independent development cycle, not lockbox-guided tuning.

## 9. Audit execution and preservation

This audit did not run training, refits, hyperparameter search, tests, lockbox evaluation, or any command that reads R5/R6 test CSV contents. It did not read lockbox predictions or metrics. It did not alter configs, data, source, split definitions, artifacts, or the manifest. The only intended new file is this audit report.

The workspace already had pre-existing changes at audit start, including modified `docker-compose.yml`, `pyproject.toml`, `src/egx_mi/evaluation/walk_forward_splits.py`, and `tests/evaluation/test_walk_forward_splits.py`, plus untracked project files/artifacts. Those were preserved; they are not changes made by this audit. The current split generator's in-memory validation/write refactor is part of the pre-existing workspace state reviewed here.

**Final verdict: PASS WITH CONCERNS for implementation/data-path review; NOT READY FOR FREEZE APPROVAL.**
