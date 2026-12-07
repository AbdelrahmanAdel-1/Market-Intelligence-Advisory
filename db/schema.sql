-- =====================================================================
-- Market Intelligence & Advisory - PostgreSQL schema (v1)
-- Quantitative data (EGX100 stocks + EGX30 index) and the news/NLP layer
-- Target: PostgreSQL 14+
-- Run:  psql -d egx_gp -f schema.sql
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- 0. Reference: where every row came from
-- ---------------------------------------------------------------------
CREATE TABLE data_sources (
    source_id     SERIAL PRIMARY KEY,
    source_name   TEXT NOT NULL UNIQUE,        -- e.g. 'mekaweey/egx-data (GitHub daily mirror)', 'TradingView'
    source_url    TEXT,
    notes         TEXT
);

-- ---------------------------------------------------------------------
-- 1. Companies (master) + every name/ticker they have ever had
-- ---------------------------------------------------------------------
CREATE TABLE companies (
    company_id         TEXT PRIMARY KEY,           -- canonical id, e.g. 'EGXCO_EGS38191C010'
    isin               CHAR(12) UNIQUE,            -- 'EGS38191C010'
    name_en            TEXT,
    name_ar            TEXT,
    sector             TEXT,                       -- fill later (needed for sector-neutral analysis)
    resolution_status  TEXT,                       -- e.g. 'VERIFIED_ISIN_AND_TICKER'
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Replaces 'name_variants' and the single 'ticker' column.
-- One row per identifier, with the dates it was valid.
-- The NLP team uses this table to link news articles to companies.
CREATE TABLE company_aliases (
    alias_id     SERIAL PRIMARY KEY,
    company_id   TEXT NOT NULL REFERENCES companies(company_id) ON DELETE CASCADE,
    alias_type   TEXT NOT NULL CHECK (alias_type IN
                   ('ticker','reuters_ticker','source_symbol','name_en','name_ar','news_alias')),
    alias        TEXT NOT NULL,
    valid_from   DATE,                             -- NULL = unknown / always
    valid_to     DATE,
    UNIQUE (company_id, alias_type, alias)
);
CREATE INDEX idx_aliases_lookup ON company_aliases (alias_type, lower(alias));

-- ---------------------------------------------------------------------
-- 2. Index membership over time (survivorship-bias-free universe)
-- ---------------------------------------------------------------------
CREATE TABLE index_periods (
    period_id          SERIAL PRIMARY KEY,
    index_code         TEXT NOT NULL,              -- 'EGX100'
    period_name        TEXT NOT NULL,              -- 'Post_Feb_2024'
    start_date         DATE NOT NULL,
    end_date           DATE NOT NULL,
    constituent_count  INT,                        -- official count from the snapshot file
    UNIQUE (index_code, period_name),
    CHECK (end_date >= start_date)
);

-- Which companies were in the index in each period.
-- (In the proposed schema this was a period_id column on every price row.)
CREATE TABLE index_constituents (
    period_id         INT  NOT NULL REFERENCES index_periods(period_id) ON DELETE CASCADE,
    company_id        TEXT NOT NULL REFERENCES companies(company_id),
    ticker_at_period  TEXT NOT NULL,
    has_prices        BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (period_id, company_id)
);

-- ---------------------------------------------------------------------
-- 3. Trading calendar (EGX trades Sunday-Thursday)
-- ---------------------------------------------------------------------
CREATE TABLE trading_calendar (
    trade_date  DATE PRIMARY KEY
);

-- ---------------------------------------------------------------------
-- 4. Daily stock prices (main table)
-- ---------------------------------------------------------------------
CREATE TABLE stock_prices_daily (
    company_id     TEXT NOT NULL REFERENCES companies(company_id),
    trade_date     DATE NOT NULL,
    ticker         TEXT NOT NULL,                  -- ticker as traded on that day (EIUD -> GPIM etc.)
    open           NUMERIC(18,6),                  -- nullable: some sources lack a true open
    high           NUMERIC(18,6) NOT NULL,
    low            NUMERIC(18,6) NOT NULL,
    close          NUMERIC(18,6) NOT NULL CHECK (close > 0),
    volume         NUMERIC(22,4) NOT NULL CHECK (volume >= 0),  -- adjusted sources give fractional volume
    source_id      INT REFERENCES data_sources(source_id),
    price_basis    TEXT NOT NULL DEFAULT 'unknown'
                     CHECK (price_basis IN ('raw','adjusted','unverified','unknown')),
    quality_flag   TEXT NOT NULL DEFAULT 'OK',     -- OK | INVALID_OHLC_RANGE | MISSING_OPEN | ZERO_VOLUME | SERIES_RESTART | PRICE_JUMP_REVIEW | PENDING_BASIS ('|'-joined)
    is_usable      BOOLEAN NOT NULL DEFAULT TRUE,  -- FALSE = keep for audit, exclude from modelling
    ingested_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, trade_date)
);
CREATE INDEX idx_prices_date ON stock_prices_daily (trade_date);

-- Splits / bonus shares / dividends -> used to build a consistent adjusted series
CREATE TABLE corporate_actions (
    action_id     SERIAL PRIMARY KEY,
    company_id    TEXT NOT NULL REFERENCES companies(company_id),
    ex_date       DATE NOT NULL,
    action_type   TEXT NOT NULL CHECK (action_type IN ('split','reverse_split','bonus_shares','cash_dividend','rights_issue','other')),
    ratio         NUMERIC(18,8),                  -- price multiplier, e.g. 0.5 for a 2:1 split
    cash_amount   NUMERIC(18,6),
    source_id     INT REFERENCES data_sources(source_id),
    notes         TEXT,
    UNIQUE (company_id, ex_date, action_type)
);

-- ---------------------------------------------------------------------
-- 5. Index levels (EGX30 benchmark, room for EGX70/EGX100 later)
-- ---------------------------------------------------------------------
CREATE TABLE index_prices_daily (
    index_code    TEXT NOT NULL,                  -- 'EGX30'
    trade_date    DATE NOT NULL,
    open          NUMERIC(14,4),
    high          NUMERIC(14,4),
    low           NUMERIC(14,4),
    close         NUMERIC(14,4) NOT NULL,
    volume        NUMERIC(22,2),                  -- '154.98M' converted to 154980000
    change_pct    NUMERIC(9,4),
    quality_flag  TEXT NOT NULL DEFAULT 'OK',
    PRIMARY KEY (index_code, trade_date)
);

-- ---------------------------------------------------------------------
-- 6. News + NLP layer
-- ---------------------------------------------------------------------
CREATE TABLE news_sources (
    news_source_id  SERIAL PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,         -- 'Amwal Al Ghad', 'Al Mal'
    base_url        TEXT
);

CREATE TABLE news_articles (
    article_id      BIGSERIAL PRIMARY KEY,
    news_source_id  INT NOT NULL REFERENCES news_sources(news_source_id),
    url             TEXT NOT NULL UNIQUE,         -- stops the scrapers inserting duplicates
    title           TEXT NOT NULL,
    body            TEXT,
    language        CHAR(2) NOT NULL DEFAULT 'ar',
    published_at    TIMESTAMPTZ NOT NULL,         -- store WITH time zone
    scraped_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    content_hash    TEXT                          -- catches the same story at two URLs
);
CREATE INDEX idx_articles_published ON news_articles (published_at);

-- Which companies an article is about (one article can mention several)
CREATE TABLE article_companies (
    article_id    BIGINT NOT NULL REFERENCES news_articles(article_id) ON DELETE CASCADE,
    company_id    TEXT   NOT NULL REFERENCES companies(company_id),
    match_method  TEXT   NOT NULL,                -- 'alias_exact' | 'ner' | 'llm' | 'manual'
    confidence    NUMERIC(4,3) CHECK (confidence BETWEEN 0 AND 1),
    PRIMARY KEY (article_id, company_id)
);

-- Versioned NLP models, so results from different models never mix
CREATE TABLE nlp_models (
    model_id      SERIAL PRIMARY KEY,
    model_name    TEXT NOT NULL,                  -- 'arabert-finetuned', 'qwen2.5-7b-prompt-v3'
    version       TEXT NOT NULL,
    is_active     BOOLEAN NOT NULL DEFAULT FALSE, -- the version Model B reads
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (model_name, version)
);

CREATE TABLE article_sentiment (
    article_id      BIGINT NOT NULL,
    company_id      TEXT   NOT NULL,
    model_id        INT    NOT NULL REFERENCES nlp_models(model_id),
    score           NUMERIC(5,4) NOT NULL CHECK (score BETWEEN -1 AND 1),
    label           TEXT CHECK (label IN ('negative','neutral','positive')),
    confidence      NUMERIC(4,3),
    passed_guardrails BOOLEAN NOT NULL DEFAULT TRUE,   -- output of the evaluation/guardrail layer
    guardrail_reasons TEXT[],                          -- why it failed, e.g. {low_confidence,not_about_company}
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (article_id, company_id, model_id),
    FOREIGN KEY (article_id, company_id) REFERENCES article_companies(article_id, company_id) ON DELETE CASCADE
);

-- Human feedback loop: cases the guardrails send to a person, and the labels they give.
-- Labelled rows become the evaluation set for the NLP layer.
CREATE TABLE review_queue (
    review_id     BIGSERIAL PRIMARY KEY,
    article_id    BIGINT NOT NULL,
    company_id    TEXT   NOT NULL,
    model_id      INT REFERENCES nlp_models(model_id),
    reason        TEXT   NOT NULL,                -- 'guardrail_failed' | 'models_disagree' | 'random_sample'
    status        TEXT   NOT NULL DEFAULT 'open' CHECK (status IN ('open','labelled','skipped')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (article_id, company_id) REFERENCES article_companies(article_id, company_id) ON DELETE CASCADE
);
CREATE INDEX idx_review_open ON review_queue (status) WHERE status = 'open';

CREATE TABLE human_labels (
    article_id     BIGINT NOT NULL,
    company_id     TEXT   NOT NULL,
    labeller       TEXT   NOT NULL,               -- team member name
    is_relevant    BOOLEAN NOT NULL,              -- is the article really about this company?
    label          TEXT CHECK (label IN ('negative','neutral','positive')),
    notes          TEXT,
    labelled_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (article_id, company_id, labeller),
    FOREIGN KEY (article_id, company_id) REFERENCES article_companies(article_id, company_id) ON DELETE CASCADE
);

-- ---------------------------------------------------------------------
-- 7. Model outputs (feeds the dashboard)
-- ---------------------------------------------------------------------
CREATE TABLE model_runs (
    run_id        SERIAL PRIMARY KEY,
    model_label   TEXT NOT NULL,                  -- 'A_quant_only' | 'B_quant_plus_nlp'
    config        JSONB,                          -- the Qlib yaml, features, dates
    metrics       JSONB,                          -- IC, RankIC, excess return vs EGX30 ...
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE predictions (
    run_id      INT  NOT NULL REFERENCES model_runs(run_id) ON DELETE CASCADE,
    company_id  TEXT NOT NULL REFERENCES companies(company_id),
    trade_date  DATE NOT NULL,
    score       DOUBLE PRECISION NOT NULL,
    rank        INT,
    PRIMARY KEY (run_id, company_id, trade_date)
);

-- ---------------------------------------------------------------------
-- 8. Views
-- ---------------------------------------------------------------------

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

COMMIT;
