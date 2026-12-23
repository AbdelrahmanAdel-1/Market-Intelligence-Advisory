# Volatility Features Experiment (exploratory)

**Question:** does giving the ranker past volatility as an input improve its rankings? The idea comes from a paper on predicting EGX30 volatility ("Towards a Machine Learning-Based Approach to Predicting Stock Price Volatility and Its Associated Risk in Egypt", ICMLSC 2025).

**Answer:** not convincingly. Adding volatility to the current 157 features gave a small gain that is not clearly larger than chance. Cutting the 157 features to 12 gave a larger gain. No model beat simply ranking companies by lowest volatility.

This does not change the frozen US-04 model, its feature list or its target.

## Setup

- **Data:** POC snapshot only, 15 companies, rounds R1-R4 (64 validation dates). R5/R6 were not used.
- **Target:** unchanged. Companies are graded 0-4 by `risk_adjusted_return`, the 6-session forward return scaled by past 20-day volatility.
- **Model:** LambdaMART with the settings in `config/lambdamart.yaml`, averaged over 10 seeds. Trees are fixed at 100 (50 and 200 as checks), with no tuning or early stopping. These scores are therefore not the tuned US-04 results.
- **Volatility features (6):** 20-day volatility and its rank that day, 5- and 10-day volatility, 5-day volatility five sessions earlier, and the 5-to-20-day ratio. All use returns up to the prediction date only.
- **Small set (12):** KMID, KLEN, ROC5, ROC20, ROC60, STD20, RSV20, RSQR20, CORR20, VMA20, VSTD20, WVMA20.

## Results (100 trees)

| Inputs | NDCG@3 | 95% interval | R1 | R2 | R3 | R4 | RankIC |
|---|---|---|---|---|---|---|---|
| Random order | 0.347 | | | | | | |
| Current 157 | 0.372 | 0.340 to 0.403 | 0.280 | 0.268 | 0.448 | 0.491 | -0.033 |
| Current 157 + volatility | 0.393 | 0.351 to 0.436 | 0.355 | 0.285 | 0.483 | 0.449 | -0.006 |
| Small set | 0.423 | 0.382 to 0.463 | 0.479 | 0.338 | 0.490 | 0.385 | +0.035 |
| Small set + volatility | 0.389 | 0.345 to 0.433 | 0.479 | 0.310 | 0.456 | 0.312 | +0.051 |
| Low-volatility rule (no model) | 0.437 | 0.386 to 0.489 | 0.479 | 0.381 | 0.421 | 0.468 | +0.036 |

| Comparison | Difference at 100 trees | 95% interval | At 50 / 200 trees |
|---|---|---|---|
| Current + volatility vs current | +0.021 | -0.010 to +0.052 | +0.036 / +0.027 |
| Small + volatility vs small | -0.034 | -0.061 to -0.006 | -0.033 / -0.025 |
| Small vs current (added after seeing results) | +0.051 | +0.011 to +0.092 | +0.044 / +0.062 |
| Small vs low-volatility rule (added after seeing results) | -0.014 | -0.058 to +0.029 | -0.018 / -0.014 |
| Current vs low-volatility rule | -0.065 | -0.106 to -0.026 | -0.063 / -0.076 |

## Limits

- The evidence is weak: 64 dates, overlapping 6-session targets and one market period. The intervals resample 8-day blocks within rounds, so they do not cover differences between market periods and are probably too narrow.
- R1-R4 have been used in earlier experiments, and an informal check on them showed that volatility looked promising before this design was fixed. These results can suggest ideas but cannot confirm them.
- Several comparisons were made, so one interval that excludes zero is not proof.
- Low volatility may have done well only in this period.
- Four sessions (20-23 March 2022, 60 rows) are in no R1-R4 split. Their returns come from the local Qlib prices. Rebuilt 20-day volatility differs from the stored value by at most 0.0023 after that gap, and matches before it.

## Recommendation

1. Report the low-volatility rule as a standard baseline.
2. These 64 dates alone do not justify adding the volatility features. A longer test with one added rule is more encouraging: see Model A v2 in `docs/business_criteria_findings.md`.
3. Do not switch to the small feature set. Its advantage here disappeared in a longer walk-forward test (116 dates: 0.381 against 0.388 for the current 157). See `docs/business_criteria_findings.md`.

## Run it

Needs the Python 3.13 quant environment (see `docs/QUANT_TRAINING_HANDOFF.md`), the R1-R4 split files and `data/qlib/egx_poc`. It takes about a minute.

```powershell
$env:PYTHONPATH = "src"
python -m egx_mi.models.volatility_experiment --output-dir <new-folder>
```

Design choices are in `config/volatility_experiment.yaml`. Results (`summary.json`, `daily_metrics.csv`) stay out of Git, and existing folders are never overwritten.
