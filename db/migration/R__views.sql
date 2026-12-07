-- R__views: all views, as a repeatable migration.
-- Creates v_article_effective_date, v_daily_sentiment, v_price_factor, v_qlib_daily.
-- Flyway re-runs this file whenever its checksum changes, so edit views HERE
-- (never in a V file). Views are dropped and recreated because CREATE OR REPLACE
-- cannot change a view's columns. Order matters: each view is created after
-- the views it reads from.

DROP VIEW IF EXISTS v_qlib_daily CASCADE;
DROP VIEW IF EXISTS v_price_factor CASCADE;
DROP VIEW IF EXISTS v_daily_sentiment CASCADE;
DROP VIEW IF EXISTS v_article_effective_date CASCADE;



-- News -> the trading day it can first affect.
-- EGX session closes 14:30 Cairo time; anything later (or on a weekend/holiday)
-- rolls to the next trading day. This prevents look-ahead leakage in Model B.
CREATE VIEW v_article_effective_date AS
SELECT a.article_id,
       a.published_at,
       (SELECT min(c.trade_date)
          FROM trading_calendar c
         WHERE c.trade_date > (a.published_at AT TIME ZONE 'Africa/Cairo')::date
            OR (c.trade_date = (a.published_at AT TIME ZONE 'Africa/Cairo')::date
                AND (a.published_at AT TIME ZONE 'Africa/Cairo')::time < TIME '14:30')
       ) AS effective_trade_date
FROM news_articles a;

-- One row per company per trading day that had news (active NLP model only)
CREATE VIEW v_daily_sentiment AS
SELECT s.company_id,
       e.effective_trade_date AS trade_date,
       avg(s.score)::NUMERIC(6,4)   AS sent_mean,
       count(*)                     AS news_count
FROM article_sentiment s
JOIN nlp_models m              ON m.model_id = s.model_id AND m.is_active
JOIN v_article_effective_date e ON e.article_id = s.article_id
WHERE s.passed_guardrails
  AND e.effective_trade_date IS NOT NULL
GROUP BY s.company_id, e.effective_trade_date;

-- Price adjustment factor per company per day, from corporate_actions.
-- Backward adjustment: every price BEFORE an ex_date is multiplied by that action's ratio
-- (4-for-1 split -> ratio 0.25), so the series has no artificial jump.
CREATE VIEW v_price_factor AS
SELECT p.company_id,
       p.trade_date,
       COALESCE((SELECT exp(sum(ln(ca.ratio)))
                   FROM corporate_actions ca
                  WHERE ca.company_id = p.company_id
                    AND ca.ex_date > p.trade_date
                    AND ca.ratio IS NOT NULL), 1.0) AS factor
FROM stock_prices_daily p;

-- What Qlib reads: adjusted prices + sentiment (0 on no-news days).
-- * symbol  = latest ticker, so a renamed stock (EIUD -> GPIM) stays ONE instrument
-- * a stock that left EGX100 and came back gets a new symbol per stretch (ABUK, ABUK_S1, ...)
--   so Qlib never computes returns or rolling features across the missing months
-- Model A ignores sent_mean/news_count; Model B uses them.
CREATE VIEW v_qlib_daily AS
WITH latest_ticker AS (
    SELECT DISTINCT ON (company_id) company_id, ticker
    FROM stock_prices_daily
    ORDER BY company_id, trade_date DESC
),
seg AS (
    SELECT p.*,
           sum(CASE WHEN p.quality_flag LIKE '%SERIES_RESTART%' THEN 1 ELSE 0 END)
               OVER (PARTITION BY p.company_id ORDER BY p.trade_date) AS segment_no
    FROM stock_prices_daily p
    WHERE p.is_usable
)
SELECT CASE WHEN s.segment_no = 0 THEN lt.ticker
            ELSE lt.ticker || '_S' || s.segment_no END  AS symbol,
       s.company_id,
       s.trade_date                AS date,
       s.open  * f.factor          AS open,
       s.high  * f.factor          AS high,
       s.low   * f.factor          AS low,
       s.close * f.factor          AS close,
       s.volume / f.factor         AS volume,
       f.factor,
       COALESCE(ds.sent_mean, 0)   AS sent_mean,
       COALESCE(ds.news_count, 0)  AS news_count
FROM seg s
JOIN latest_ticker lt  ON lt.company_id = s.company_id
JOIN v_price_factor f  ON f.company_id = s.company_id AND f.trade_date = s.trade_date
LEFT JOIN v_daily_sentiment ds
       ON ds.company_id = s.company_id AND ds.trade_date = s.trade_date;
