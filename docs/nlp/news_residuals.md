# Does Laya sentiment explain the risk ranker's errors?

Diagnostic (research question F), not a new ranking model.
Code: `src/egx_mi/evaluation/news_residuals.py`. Design and tests fixed in its docstring.
Run: `python -m egx_mi.evaluation.news_residuals --output-dir data/processed/nlp/news_residuals_v2`.

## Method
- Quant reference: the frozen price-only risk ranker, using its out-of-sample walk-forward scores exactly as the dashboard serves them. 183 scored days, 2021-10-27 to 2022-07-31.
- Residual per company-day: `e = predicted rank - actual rank`, where rank 1 is the most volatile of the 15. `e > 0` means the company turned out riskier than Quant said; `e = +1` is one place.
- Horizons:
  - 20 sessions: the ranker's own target.
  - 5 and 1 sessions: future high-low range.
- News: Laya's six daily features, plus a tone class (negative / positive / mixed-neutral, with a cut-off of 0.25 on net sentiment).
- Statistics:
  - 95% intervals from a circular block bootstrap of dates.
  - 9 primary tests, Holm-corrected together.

## Correction made after the first run
Rank residuals are bounded: Quant's riskiest pick can only turn out calmer. News companies are more often ranked risky. So the first run (v1) showed large, "significant" effects; for example, news days ended 0.77 places calmer at h = 20. These effects mostly came from where Quant had ranked those companies.

All group tests are therefore compared **at the same predicted rank**. The f(Laya) model is scored **against a rank-only baseline** (the training mean residual at each predicted rank). v1 is kept unchanged for transparency.

## Results (v2, controlled)

| Test | h = 20 | h = 5 | h = 1 |
|---|---|---|---|
| News day minus no-news day (places) | -0.27 [-0.86, +0.25] | -0.02 [-0.28, +0.25] | **+0.29 [+0.01, +0.58]** |
| Negative news minus other news | +0.34 [-0.14, +0.77] | -0.21 [-0.78, +0.32] | +0.02 [-0.58, +0.63] |
| Out-of-sample R² of f(Laya) beyond the rank baseline | -0.017 | -0.009 | -0.011 |

- After Holm correction, **no primary test passes**. The smallest corrected p-value is 0.35, for news presence at h = 1.
- **Laya's tone adds nothing.** Negative news is not followed by more unexpected risk than other news at any horizon.
- The out-of-sample f(Laya) model does **worse** than the rank baseline at every horizon, so its fitted weights don't generalise.
- **One consistent but weak signal: news presence and next-day risk.** At the same predicted rank, companies with news are 0.29 places riskier the next session than Quant said. The direction holds:
  - in both halves of the period (+0.40, +0.23);
  - on development and final-test dates (+0.36, +0.36);
  - with any one company left out (+0.20 to +0.38).

  It is stronger for companies Quant ranked in its calm half: +0.54 [+0.06, +1.05]. This matches the earlier event study, where keyword-flagged event days had higher next-day risk than Quant expected. It is not significant after correction.
- **Side result about Quant itself:** the rank-only baseline explains 13–25% of residual variance out of sample. Part of that is the bounded-rank effect, but it also shows that Quant's extreme ranks lean too far, which is worth knowing when ranks are read on the dashboard.

## What this means
- On 15 companies over one year, **Laya sentiment does not explain the price-only ranker's errors**. This agrees with the ablation, where adding sentiment did not change the rankings.
- **What remains is news activity itself:** a weak, stable hint that a news day marks next-day risk Quant's 20-session ordering misses, mostly for companies Quant considers calm. The likely next source is *what kind* of news it is, which is what the LLM event output provides (event type, status, horizon). The same residual analysis can be rerun with LLM features once that output is available.
- Explaining residuals would show complementary information, not better investment results or unpriced news. Here even that bar is not met for tone.

## Outputs (`data/processed/nlp/news_residuals_v2/`, not committed)
- `summary.json`: all tests, stability checks, coefficients.
- `company_day_residuals.csv`: one row per company-day with predicted and actual ranks, residuals, Laya features and the out-of-sample forecast. Reusable for the dashboard.
- `per_company.csv`: residuals on news versus no-news days, per company.
