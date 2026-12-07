-- Quick health checks. Run:  psql "$PG_DSN" -f db/queries/data_quality.sql

-- Structure: expect 19 BASE TABLE (18 project tables + flyway_schema_history) and 4 VIEW
SELECT table_type, count(*) FROM information_schema.tables
WHERE table_schema = 'public' GROUP BY table_type ORDER BY table_type;

-- Row counts per table
SELECT 'companies' t, count(*) FROM companies UNION ALL
SELECT 'stock_prices_daily', count(*) FROM stock_prices_daily UNION ALL
SELECT 'index_prices_daily', count(*) FROM index_prices_daily UNION ALL
SELECT 'news_articles', count(*) FROM news_articles UNION ALL
SELECT 'article_sentiment', count(*) FROM article_sentiment;

-- Quality flags on stock prices
SELECT flag, count(*) FROM stock_prices_daily, unnest(string_to_array(quality_flag, '|')) AS flag
GROUP BY flag ORDER BY 2 DESC;

-- Rows still waiting for manual review (see docs/data_quality/price_jumps_to_review.csv)
SELECT ticker, trade_date, close FROM stock_prices_daily
WHERE quality_flag LIKE '%PRICE_JUMP_REVIEW%' ORDER BY ticker, trade_date;

-- Constituents per EGX100 period
SELECT p.period_name, count(*) FROM index_constituents c JOIN index_periods p USING (period_id)
GROUP BY p.period_id, p.period_name ORDER BY p.period_id;

-- News coverage: how many stocks have news, per month
SELECT date_trunc('month', trade_date)::date AS month, count(DISTINCT company_id) AS stocks_with_news,
       sum(news_count) AS articles
FROM v_daily_sentiment GROUP BY 1 ORDER BY 1;
