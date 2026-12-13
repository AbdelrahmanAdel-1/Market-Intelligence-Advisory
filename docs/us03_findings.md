# US-03 Option B findings and decisions

Reviewed the previous generator, schedule, source ranking data, US-01 implementation and migrations, actual adjusted-close records, existing model workflow, and prior split files before changing the methodology.

## Source and target availability

US-02 exports 3,555 valid rows across 15 companies and 237 complete daily ranking groups. Its columns include `company_id`, `instrument`, `trade_date`, US-01 target metadata, `relevance_grade`, and 157 features in `ranking_features.txt`. The target table (`public.poc_target_calculations`, migration V16) stores `company_id`, `trade_date`, target values, version, and calculation time; neither it nor the ranking export stores target entry/exit dates.

US-01 (`src/egx_mi/evaluation/calculate_LR_targets.py`) calculates `adjusted_close.shift(-6) / adjusted_close.shift(-1) - 1` per ticker. The split module therefore derives each instrument's entry and exit from its own sorted adjusted-close calendar: entry at t+1 and target availability at the close of t+6. It queries `public.poc_stock_prices_daily`, validates non-missing positive adjusted closes, unique company/date rows, and matching per-ticker calendars, then verifies those dates against the local raw price files and Alpha158EGX feature dates. The inspected data has 3,645 adjusted-close rows, 243 sessions per ticker, and no missing adjusted closes.

## Option B mapping and chronology

The old round 1 test dates (2022-01-26–2022-02-17) become round 2 validation only; old round 2 test dates become round 3 validation only; old round 3 test dates become round 4 validation only. The generator removes the old round 1–4 `test.csv` files and emits no separate tests in those rounds.

The old round 4 test interval (2022-04-21–2022-05-23) is no longer an evaluation segment. Its rows may enter round 6 training only if their individual US-01 target exits are on or before 2022-05-23. The generator reports how many eligible rows are reused, explicitly verifies no 2022-05-30–2022-06-20 round 5 test signal enters round 6 training, and checks maturity for every round 6 training row.

Development validation labels are considered for model selection only after all four validation rounds are complete. Their maturity cutoff is the first lockbox test start, 2022-05-30, exclusive: every included validation row must have `target_exit_date < 2022-05-30`. This allows the final development validation labels to mature before the model freeze while preserving all approved validation signal dates. The inspected data passes this rule. This is the relevant Option B boundary; rounds 1–4 have no testing segments.

On the actual dataset, each development validation has 16 complete dates (240 observations) and no immature labels to purge; the latest development validation target exits on 2022-04-26. Round 5 test has 16 dates (240 observations), and round 6 test has 11 dates (165 observations). Of the former round 4 test window's 240 source observations, 150 have target exits mature by the round 6 cutoff and enter round 6 training; 90 observations are excluded because their exits occur after 2022-05-23.

The approved actual trading-session counts remain below the approximate 20-session expectation in some blocks. Exact boundaries are retained. The generated JSON report lists every session and each deviation.

## Lockbox policy and workflow limit

Rounds 5 and 6 have only `train.csv` and `test.csv`; no validation datasets are emitted. The split generator checks that neither lockbox test observation appears in any training or validation data, that the two test periods are distinct and chronological, and that both test labels have complete source targets and actual t+6 exit dates.

Only rounds 1–4 validation may inform feature selection, hyperparameters, objective, label settings, preprocessing, early stopping, or model selection. Those decisions and the training procedure must be frozen before either lockbox result is accessed and remain identical for rounds 5 and 6; round 6 may add only eligible mature training observations. The current repository has no implemented LTR model-training/evaluation workflow (`src/egx_mi/models/run_experiment.py` is a stub) and no finalized LTR configuration/hash to attest. Therefore split code can prove data isolation and record the required policy, but cannot prove later human decisions. Future workflow code must require and record the frozen model-configuration SHA-256 before making either test result available.

## Output migration

The generator removes only obsolete generated segment files (`round_1`–`round_4` `test.csv`, and `round_5`–`round_6` `validation.csv`). It preserves unrelated files and fails the structural audit if any unexpected CSV remains. The Option B output has six train files, four validation files, and two test files, plus the summary and JSON reports.
