# Risk ranker: final test plan

Written and frozen before the test was run. The project owner approved one run.

- **Model:** the risk ranker in `docs/risk_ranker_findings.md`, unchanged: ridge regression (alpha 10), 11 past-risk features, 20-session target, retrained every 8 dates on targets that have already ended.
- **Test dates:** from 2022-04-17 until the last date whose 20-session target ends by 2022-07-31. No price after 2022-04-14 was used to design the model.
- **Prices:** the local Qlib snapshot. The R5/R6 split files are not opened.
- **Main measure:** NDCG@3. Random is 0.347. The development score was 0.719.
- **Better than random** if the lower end of the 95% interval is above random.
- **Target reached** if NDCG@3 is at least 0.70.
- **Shown beside it:** past 20-day volatility and all-history volatility.
- **Run once.** The result is reported whatever it is, and the model is not changed because of it.
- **Known limit:** there are only about 50 test dates, or two to three separate 20-session periods.
