# Dashboard

The dashboard web app currently lives in its own repository and will be moved here later.

When it moves, it should read only from PostgreSQL:
- `predictions` + `model_runs` for daily stock rankings and model metrics
- `v_daily_sentiment` and `news_articles` for the news view
- `stock_prices_daily` / `index_prices_daily` for charts
