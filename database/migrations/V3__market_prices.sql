-- V3: market data.
-- Creates stock_prices_daily (+ idx_prices_date), corporate_actions, index_prices_daily.
-- Daily OHLCV per company, the actions used to build the adjusted series,
-- and the EGX30 benchmark levels. Depends on V1 (companies, data_sources).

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
