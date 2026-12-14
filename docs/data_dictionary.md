# Data dictionary

Full definitions: `database/migrations/`. This page explains what each table is for.

## Quantitative data

| Table | One row = | Key columns | Notes |
|---|---|---|---|
| `companies` | a company | `company_id` (e.g. `EGXCO_EGS38191C010`), `isin`, `name_en`, `name_ar`, `sector` | ISIN is taken from the canonical id. `sector` still to fill. |
| `company_aliases` | one name/ticker of a company | `alias_type`, `alias`, `valid_from`, `valid_to` | Handles ticker changes (EIUD→GPIM, QNBA→QNBE). Also used to link news to companies. |
| `index_periods` | one EGX100 snapshot window | `period_name`, `start_date`, `end_date` | 11 periods, Aug 2021 – Nov 2026 |
| `index_constituents` | company × period | `period_id`, `company_id` | Who was in EGX100 when. Basis of the survivorship-free universe. |
| `trading_calendar` | a trading day | `trade_date` | EGX trades Sunday–Thursday. Starts 2021-04-01 after V9 (warm-up days); 2021-08-01 before. |
| `stock_prices_daily` | company × day | OHLCV, `price_basis`, `quality_flag`, `is_usable` | Raw prices as received. Only `is_usable` rows go to models. |
| `corporate_actions` | split / bonus / dividend | `ex_date`, `ratio` | Filled by hand from EGX disclosures; builds the adjustment factor. |
| `index_prices_daily` | index × day | `index_code` = `EGX30`, OHLC, volume | Benchmark |

### Quality flags (`stock_prices_daily.quality_flag`, several joined by `|`)

| Flag | Meaning | Effect |
|---|---|---|
| `OK` | passed all checks | used |
| `MISSING_OPEN` | source had no open price | used, open = NULL |
| `ZERO_VOLUME` | no trading that day | used |
| `INVALID_OHLC_RANGE` | e.g. high below close | used; check before candle features |
| `SERIES_RESTART` | first day back in EGX100 after a gap > 10 days | used; starts a new Qlib symbol (`TICKER_S1`) |
| `PRICE_JUMP_REVIEW` | > 35 % move between consecutive days | used until reviewed; see `docs/data_quality/` |
| `PENDING_BASIS` | supplemental rows with unverified price basis | **not used** (`is_usable = false`) |
| `OPEN_CORRECTED` | POC companies, 2022-02-01 – 2022-07-31 (V10): stored open was the source's uncorrected `open_raw` (usually the previous close); replaced by the mirror's true open | used |
| `WARMUP_ONLY` | 2021-04-01 – 2021-07-29 prices for the 15 POC companies (V9), from the same mirror as the stored series | look-back only: feeds 60-day rolling features; every train/valid/test segment must start on or after 2021-08-01 |

### Known limitations (POC data, audited 2026-12-09)

- **ASCM high, 2022-06-19 – 2022-07-20 (19 trading days):** the source feed's high is frozen at 6.34 while the close moves between 5.52 and 6.34; EGX0 (same feed) shows the same freeze in its open, high and close. No source has the true high, so the rows are kept unchanged and unflagged. High-based features (k-bar, `HIGH0`, `MAX`, `RSV`, `IMAX`, …) for ASCM on these days are unreliable.
- **MASR 2022-01-24:** open exceeds high by 0.00001 (rounding); flagged `INVALID_OHLC_RANGE`, kept.
- **Unverified large moves** (same in every available source): HRHO −20 % (2022-04-14), ISPH −15 % (2022-07-04), ABUK +20 % (2021-12-09); GBCO −17 % (2022-03-27) and MASR −12 % (2021-05-04) have no second source.

## News and NLP

| Table | One row = | Notes |
|---|---|---|
| `news_sources` | a website | Amwal Al Ghad, Al Mal, ... |
| `news_articles` | an article | `url` unique; `published_at` stored with timezone |
| `article_companies` | article × company it mentions | `match_method`: alias_exact / ner / llm / manual |
| `nlp_models` | a sentiment model version | exactly one `is_active` |
| `article_sentiment` | article × company × model | `score` in [-1, 1], `passed_guardrails` |

## Model outputs

| Table | One row = |
|---|---|
| `model_runs` | one training/backtest run (A or B), with config and metrics. Ranking evaluations (V24) also fill `stage` (`development` / `lockbox`), `walk_forward_round` and `source_sha256` and use `model_label = 'A_quant_only_evaluation'`, never the live `A_quant_only`; at most one per model, stage and round. Readers of live model runs filter `stage IS NULL` |
| `predictions` | run × stock × day: score and rank. Evaluation rows (V24) are kept apart only through their run: join `model_runs` and filter `stage IS NULL` for live predictions |
| `prediction_outcomes` | one `predictions` row's realized outcome: `instrument`, `relevance_grade` (0-4), `risk_adjusted_return`, `forward_return_5d`, `score_tie_size`; `target_entry_date` / `target_exit_date` are NULL when the split files lack them. Known only after the target exit |
| `ranking_daily_metrics` | evaluated run × ranking date: NDCG@3/5/10, IC / RankIC vs the target and vs the return (NULL = undefined, e.g. constant scores), top-3 / bottom-3 means, plain and tie-aware spreads, distinct-score count and boundary-tie flags |
| `ranking_evaluation_stages` | model × stage: the ranking report's `summary.json` (per-round rows, the R1-R4 mean row, the stage note) and `reproducibility.json`, exactly as written |

All four ranking-evaluation tables are written only by `python -m egx_mi.evaluation.load_ranking_results`,
which copies the ranking report and recomputes nothing. Development and lockbox rows never mix; loading
a lockbox stage needs `--allow-lockbox` and the project owner's disclosure approval.

## Views

| View | What it gives |
|---|---|
| `v_article_effective_date` | first trading day each article can affect (after 14:30 Cairo → next day) |
| `v_daily_sentiment` | per stock per day: `sent_mean`, `news_count` (active model, guardrails passed) |
| `v_price_factor` | adjustment factor per stock per day from `corporate_actions` |
| `v_qlib_daily` | everything Qlib needs: adjusted OHLCV + factor + sentiment, one symbol per membership stretch |
