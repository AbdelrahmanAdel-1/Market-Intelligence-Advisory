# Risk ranker: a target where NDCG@3 of 0.7 is reachable (exploratory)

**Question answered:** "Which 3 of the 15 companies will be the most volatile over the next 20 sessions?"

**This is a different target from US-04**, which ranks risk-adjusted return. Going from 0.39 to 0.72 is a change of question, not an improvement of the same model. Always report the two separately.

## Why not 0.7 on the current target?

In a simulation with 15 companies and the same grades, NDCG@3 depends on the correlation between predicted and actual values:

| Correlation | 0 | 0.05 | 0.10 | 0.30 | 0.50 | 0.70 | 0.80 |
|---|---|---|---|---|---|---|---|
| NDCG@3 | 0.35 | 0.37 | 0.39 | 0.49 | 0.60 | 0.72 | 0.79 |

Our best return models have a RankIC of about 0.07. Qlib's published LightGBM/Alpha158 benchmark has about 0.05. A score of 0.7 on this target would point to leaked future data. Longer return horizons (10 and 20 sessions) were tried and stayed at 0.29 to 0.40.

## Result

Ridge regression on 11 past-risk features ranked within each day. 99 test dates, 2021-10-27 to 2022-03-16, walk-forward, with training targets ending before each test block. R5/R6 were not used.

| Method | NDCG@3 | 95% interval | RankIC | Flagged 3: fell over 10% from a peak | Safest 3: same |
|---|---|---|---|---|---|
| Random | 0.347 | | 0 | 30.2% | 30.2% |
| Past 20-day volatility | 0.601 | 0.561 to 0.654 | 0.603 | 46.1% | 13.5% |
| Volatility over all history | 0.711 | 0.587 to 0.816 | 0.631 | 53.5% | 10.1% |
| **Risk ranker** | **0.719** | 0.622 to 0.793 | 0.634 | 50.2% | 12.1% |

The score barely changes with the regularisation setting (0.716 to 0.720). With horizons of 10, 15, 20, 25 and 30 sessions it is 0.666, 0.695, 0.719, 0.732 and 0.732.

## Final test on unseen dates

Run once, with the model, dates and pass rule frozen beforehand (`docs/risk_ranker_final_test.md`). 42 dates, 2022-04-17 to 2022-06-22, with prices up to 2022-07-31.

| Method | NDCG@3 | 95% interval | RankIC | Flagged 3: fell over 10% from a peak | Safest 3: same |
|---|---|---|---|---|---|
| Random | 0.347 | | 0 | 68.6% | 68.6% |
| Past 20-day volatility | 0.589 | 0.446 to 0.725 | 0.547 | 80.2% | 51.6% |
| Volatility over all history | 0.519 | 0.457 to 0.581 | 0.568 | 93.7% | 38.9% |
| **Risk ranker** | **0.743** | 0.649 to 0.836 | 0.699 | 81.7% | 46.8% |

Both planned conditions were met: better than random, and at least 0.70. Checks made afterwards:

- The ranker beat the all-history rule by 0.224 and the 20-day rule by 0.154. Both intervals exclude zero.
- **It still makes a constant mistake:** it flagged EGAL on every date, but EGAL was in the actual top 3 on 2% of them. It missed ISPH (57%) and PHDC (55%).
- **For large falls, the all-history rule was better** at both ends (93.7% and 38.9%). The ranker is trained on volatility, not on falls.
- 42 dates are only about two separate 20-session periods, so the intervals are probably too narrow.
- No missing sessions or split-sized price jumps were found. The largest daily move was -15.4%.

These dates are now used. Later changes, including news features, cannot be confirmed on them as unseen data.

## Weaknesses in the development period

- **It mostly learns which companies are usually volatile.** SUGR and EGAL are flagged on every test date. The one-line all-history rule scores almost the same (0.711), so the model adds little beyond it.
- **It failed in March 2022:** 0.35, the random level, against 0.70 to 0.81 in earlier months. The second half scores 0.641 against 0.799 in the first.
- **Very little independent evidence.** 99 dates with 20-session targets are only about five separate periods. Depending on the start date, non-overlapping samples score from 0.59 to 0.84.
- **The target was chosen after comparing 17 target versions** on these dates, so 0.72 is probably optimistic.
- High risk does not mean a falling price. It says how much a price may move, not the direction.

## Run it

```powershell
$env:PYTHONPATH = "src"
python -m egx_mi.models.risk_ranker --output-dir <new-folder>
```

Needs the same environment and inputs as `docs/volatility_experiment.md`.
