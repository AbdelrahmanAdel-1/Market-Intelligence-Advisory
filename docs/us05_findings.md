# US-05 — Trading Activity, Volume, and Liquidity Features

## Scope and status

This report evaluates the US-05 requirements against the existing Modified Alpha158EGX feature configuration and its saved POC output. It does not change the approved 157-feature whitelist, target/label definitions, walk-forward splits, or model-training methodology. Source inputs are the local POC Qlib CSVs (`data/processed/qlib_csv_poc/`); generated comparison output is `data/processed/poc_features/poc_features_all.csv`. The POC snapshot covers 15 companies and 243 evaluation dates, with 75 earlier trading dates retained as warm-up history.

The independent validation recomputed the configured volume expressions in memory from the saved OHLCV CSVs and compared them to the existing saved feature output. It did not run a feature generator or write/replace any dataset. Numerical comparison used `rtol=1e-5`, `atol=2e-5` to accommodate the existing float32 Qlib input/binned representation and six-significant-digit CSV serialization; NaN masks and `(instrument, date)` joins were checked exactly.

## Acceptance-criteria status

| # | Requirement | Status | Evidence / limitation |
|---|---|---|---|
| 1 | Generate approved trading-activity/volume features in the 157-feature configuration | **PASS** | The feature configuration and whitelist contain all 40 configured volume features (eight families × five windows); all are present in the saved output and independently matched. |
| 2 | Apply approved rolling windows consistently | **PASS** | Dictionary and expressions specify 5, 10, 20, 30, and 60 trading observations. Qlib rolling windows include the current row and use `min_periods=1`; the same windows are used for every instrument. |
| 3 | Consistent calculations across all 15 selected companies | **PASS** | The same configured expressions are applied per instrument. Independent recomputation matched all 40 feature columns over all 3,645 instrument/date rows; every date has 15 rows and each instrument has 243 evaluation rows. |
| 4 | Generate liquidity proxies only when configuration and inputs support them | **PASS, bounded scope** | Relative volume, volume dispersion, signed volume-change fractions, and price/volume correlations are configured. These are volume-based proxies, not monetary liquidity measures. No unsupported value/turnover feature was added. |
| 5 | Document unavailable traded value, monetary turnover, and actual VWAP; do not approximate from OHLCV | **PASS** | The available POC input is OHLCV (plus adjustment factor); no security-level traded-value field is available. VWAP0 is intentionally excluded from Alpha158EGX. None of these quantities is inferred from OHLCV. |
| 6 | Handle missing, zero, and insufficient-volume observations under documented quality/missing policy | **PASS for configured volume ratios** | `VMA` and `VSTD` return NaN whenever current-session volume is exactly zero; the original epsilon-based calculation is retained for nonzero volume. Missing volume and undefined rolling statistics remain NaN. No zero/non-finite volume occurred in the audited POC snapshot, so synthetic tests cover the zero-volume branch. |
| 7 | Associate features with the correct company and trading date | **PASS** | Independent comparison uses a one-to-one outer join on `(instrument, date)`. There are no duplicate keys, missing/extra rows, or group-size deviations in the evaluation output. |
| 8 | Do not use future observations | **PASS for end-of-day signals** | The expressions use current-session OHLCV and trailing/current rolling windows, with positive-offset `Ref(..., 1)` for prior observations; no negative/future `Ref` occurs. This is point-in-time valid for a signal formed after that session closes. It is not an intraday signal definition. |

**Overall US-05 status: In Progress.** The previously identified zero-volume ratio gap is corrected for `VMA` and `VSTD`. The repository still does not contain a standalone US-05 story/acceptance-criteria document; this report maps to the eight criteria supplied in the task. The POC feature CSV was intentionally not regenerated, so it remains a historical output; it contains no zero-volume cases and therefore is unchanged by the new rule for its present rows.

## Feature inventory and formulas

There are **40**, not 35, volume-related features in the approved configuration: eight families × windows `{5, 10, 20, 30, 60}`. A “window” is a number of trading observations, not calendar days. In the formulas below, `V_t` is current adjusted volume, `C_t` current adjusted close, `r_t=C_t/C_(t-1)`, and `ΔV_t=V_t−V_(t-1)`. `μ_N` and `σ_N` denote trailing rolling mean and standard deviation over the window ending at `t`. Qlib uses `min_periods=1`; standard deviation is undefined until sufficient observations exist. The tiny epsilon is the configured denominator guard, not a bound on output magnitude.

| Feature family (N = 5, 10, 20, 30, 60) | Configured calculation | Inputs / interpretation |
|---|---|---|
| `VMA_N` | `If(V_t = 0, NaN, Mean(V, N) / (V_t + 1e-12))` | Adjusted volume; mean trailing volume relative to current volume. Current session is included; undefined when current volume is zero. |
| `VSTD_N` | `If(V_t = 0, NaN, Std(V, N) / (V_t + 1e-12))` | Adjusted volume; rolling volume dispersion relative to current volume. Current session is included; undefined when current volume is zero. |
| `WVMA_N` | `Std(|r−1| × V, N) / (Mean(|r−1| × V, N) + 1e-12)` | Adjusted close and volume; dispersion of volume-weighted absolute close changes relative to their mean. |
| `VSUMP_N` | `Sum(max(ΔV, 0), N) / (Sum(|ΔV|, N) + 1e-12)` | Fraction of absolute volume-change magnitude attributable to increases. It sums magnitudes, not session counts. |
| `VSUMN_N` | `Sum(max(−ΔV, 0), N) / (Sum(|ΔV|, N) + 1e-12)` | Fraction of absolute volume-change magnitude attributable to decreases. It sums magnitudes, not session counts. |
| `VSUMD_N` | `(Sum(max(ΔV, 0), N) − Sum(max(−ΔV, 0), N)) / (Sum(|ΔV|, N) + 1e-12)` | Signed balance of volume-change magnitude. |
| `CORR_N` | Rolling correlation of `C` and `log(V+1)` | Adjusted close and adjusted volume. Undefined when either rolling input is effectively constant under Qlib’s correlation guard. |
| `CORD_N` | Rolling correlation of `r` and `log(V_t/V_(t−1)+1)` | Close ratio and volume ratio; undefined when either rolling input is effectively constant. |

The exact authoritative expressions and feature names remain in [feature_dictionary.csv](./thesis/poc_features/feature_dictionary.csv), the Alpha158EGX implementation in `src/egx_mi/features/handlers.py`, and [ranking_features.txt](../data/processed/ranking/ranking_features.txt). This report does not redefine them.

## Independent formula and data checks

- Source coverage: 4,770 POC OHLCV rows (15 instruments × 318 sessions: 75 warm-up plus 243 evaluation sessions); evaluated rows: 3,645.
- The saved output has 15 distinct instruments, 243 dates, 15 observations per date, 243 observations per instrument, and no duplicate `(instrument, date)` keys.
- All 40 feature values were independently recomputed. Each feature’s missing-value mask matched the saved output exactly; all nonmissing values matched within the stated numerical tolerance.
- Across the 4,770 source rows there were zero volume values that were missing, zero, negative, or non-finite. This describes only the available POC snapshot, not future or external data.
- The full saved output has 23 missing feature cells; the volume-family missing values are concentrated in PHAR: `CORR5` has 9 and `CORD5` has 5. These are expected undefined correlations, not missing source-volume observations.
- For each PHAR `CORR5` missing observation, the five-observation rolling standard deviation of the left input (close) is zero while the volume-log input varies. For each PHAR `CORD5` missing observation, the rolling standard deviation of the close ratio is zero while the volume-log-ratio input varies. Qlib returns NaN for correlation with effectively constant input. These NaNs are preserved, not imputed.
- The prior claim that `VSUMP`/`VSUMN` count positive/negative sessions is incorrect. Inspection of the installed Qlib 0.9.7 operator implementation confirms `Greater(a, 0)` is elementwise maximum, so these features sum positive/negative magnitudes as described above.
- Warm-up evidence documents 75 trading sessions before the first evaluation date, exceeding the longest configured window of 60; existing checks establish that 60-session features are populated on the first evaluation date. For shorter histories, Qlib’s `min_periods=1` permits partial-window values; prior-reference expressions can still be NaN at the initial observation.

## Data availability, zero-volume policy, and limitations

The POC source provides adjusted OHLCV and a price-adjustment factor. It does not provide security-level traded monetary value or actual transaction-level VWAP. Therefore monetary turnover and actual VWAP are **not possible with the current source data**. They must not be estimated using close × volume, typical-price × volume, or another OHLCV approximation. The current feature configuration excludes `VWAP0` for this reason.

The existing data dictionary classifies `ZERO_VOLUME` rows as usable; the observation remains in the dataset, but `VMA` and `VSTD` are NaN for that row because their current-volume denominator is zero and the ratios are mathematically undefined. The implementation expresses this as `If($volume==0, $volume/$volume, original_ratio)`: Qlib's elementwise `If` selects NaN from `0/0` at zero volume, while preserving the original epsilon-denominator ratio for nonzero volume. This is preferable to retaining an arbitrary very large finite value created only by the epsilon. Missing volume remains NaN through the original ratio; standard missing/insufficient rolling values are not filled. This policy affects exactly `VMA5/10/20/30/60` and `VSTD5/10/20/30/60`; no other configured feature has a denominator depending on current-session volume. Tests exercise zero and missing values for all five windows and verify nonzero calculations remain unchanged. The audited POC source itself contains no zero volume, so the changed branch is validated synthetically rather than against a real zero-volume row.

The features include the current session. Thus their point-in-time interpretation assumes an end-of-day signal calculated after close and after the day’s volume is known. They are not valid for a signal sent before the close unless the feature timing is changed through an approved methodology change.

## Acceptance evidence and implementation references

- Feature construction and explicit 157-feature/window configuration: `src/egx_mi/features/handlers.py`.
- POC data export and field mapping: `src/egx_mi/features/qlib_export.py` and `database/migrations/R__views.sql` (`v_qlib_daily`).
- Feature meanings and window expressions: `docs/thesis/poc_features/feature_dictionary.csv`.
- Warm-up and missing-value evidence: `docs/thesis/poc_features/warmup_evidence.csv`, `docs/thesis/poc_features/missing_values.csv`, and `docs/thesis/poc_features/README.md`.
- Existing quality policy: `docs/data_dictionary.md` (zero-volume rows are retained/usable); database constraints permit zero but reject negative stored volume.
- Focused validation: `tests/features/test_volume_features.py`, plus the existing Alpha158EGX, warm-up, and Qlib-export tests.

No generated dataset, feature report, whitelist, database record, split, lockbox artifact, or training artifact was changed as part of this work. No lockbox data was accessed.
