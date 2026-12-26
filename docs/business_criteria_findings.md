# Which business question can our model answer? (exploratory)

**Finding:** in the POC data, the models do not reliably pick the best companies. Past volatility does reliably flag the companies most likely to lose heavily.

**Proposed business problem:** *"Which of these companies carry a high risk of a large loss over the next six sessions, and which of the remaining ones look best?"*

This is a proposal. The frozen US-04 model, its target and its features are unchanged.

## How it was tested

- POC snapshot only, 15 companies. Predictions cover 116 dates, 2021-10-27 to 2022-04-14. R5/R6 were not used.
- Walk-forward: train on the past, predict the next 8 dates, retrain. The 7 dates before each test block are dropped so that no training target overlaps it.
- Fixed settings (100 trees, 5 seeds), no tuning. Scores are not comparable with the official US-04 results.
- A "large loss" is a fall of more than 5% over the 6-session target.

## Picking winners: weak

| Method | NDCG@3 (random 0.347) | 95% interval | RankIC | Large losses among top 3 |
|---|---|---|---|---|
| Current 157 features | 0.388 | 0.337 to 0.442 | +0.035 | 12.1% |
| Small set of 12 | 0.381 | 0.323 to 0.439 | +0.047 | 11.5% |
| Low-volatility rule | 0.436 | 0.392 to 0.475 | +0.085 | 3.7% |

The intervals for both models include the random score. The rule's lead over the current model (+0.048, -0.011 to +0.107) is not conclusive.

## Model A v2 candidate

The current 157 features plus six past-volatility features, with one added rule: a higher 20-day volatility can never raise a company's score. Everything else is the same as the current model in this test.

| Measure (116 dates) | Current | v2 | Low-volatility rule |
|---|---|---|---|
| NDCG@3 (random 0.347) | 0.388 | 0.410 (0.359 to 0.462) | 0.436 |
| RankIC | +0.035 (-0.031 to +0.106) | +0.069 (+0.001 to +0.134) | +0.085 |
| Top 3 minus average, 6 sessions | +0.34% | +0.52% (+0.04% to +1.02%) | +0.77% |
| Large losses among top 3 | 12.1% | 8.9% | 3.7% |

- **Consistent:** v2 beat the current model in all five configurations run (50, 100 and 200 trees, and two other sets of seeds at 100 trees), by 0.019 to 0.036 NDCG@3.
- **Not proven:** the main gain is +0.022 (-0.009 to +0.055), and four of the five intervals include zero.
- **Still behind the simple rule**, which must be reported beside it.
- **Chosen from seven candidates** on these same dates, so its scores are probably a little optimistic. The others were: the same constraint on the 12-feature set, a 50/50 blend with the rule, removing high-risk companies before ranking, that filter plus the blend, ranking by a predicted chance of loss, and choosing among candidates from past results only (0.411). Most scored 0.40 to 0.41. Ranking by predicted loss scored 0.439, but it is nearly the low-volatility rule itself.

If adopted, v2 needs a new approved freeze decision, and Model B should be v2 plus news features.

## Flagging risk: strong

Each day, the 15 companies are split into three groups of five by past 20-day volatility.

| Risk group | Chance of a large loss | Average 6-session return | Worst 6-session return of the group |
|---|---|---|---|
| Low | 6.4% | +0.5% | -6.0% |
| Medium | 17.4% | -0.3% | -9.1% |
| High | 22.2% | -0.2% | -11.1% |

High minus low is 15.9 percentage points (95% interval 7.2 to 25.0). It is 16.9 in the first half and 14.8 in the second, and stays between 14.8 and 16.8 when any one company is left out.

## Proposed criteria

| Level | Question | Measure |
|---|---|---|
| Primary | Does the high-risk group lose heavily more often than the low-risk group? | Large-loss rate by group |
| Secondary | Are the top 3 better than average? | Top-3 return minus the 15-company average |
| Technical | Is the ranking good? | NDCG@3 and RankIC, always shown beside random and the low-volatility rule |

For the thesis question (does news improve on price data?), Model A and Model B should be compared on all three levels. News may help with risk as well as with picking winners; that has not been tested.

## Limits

- One market period and 15 companies. Low volatility may not do well in other periods.
- The risk groups are fairly stable: PHAR is in the low group on 92% of days. Part of the result is "some companies are usually safer".
- These dates were used in earlier work, and several methods and targets were explored before choosing this question. It needs confirmation on new data.
- Targets overlap, and intervals may be too narrow. Returns exclude trading costs.

## Run it

```powershell
$env:PYTHONPATH = "src"
python -m egx_mi.models.business_criteria_experiment --output-dir <new-folder>
```

Needs the same environment and inputs as `docs/volatility_experiment.md`.
