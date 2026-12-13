-- V16: Store US-01 derived features and targets separately from POC market data.
-- The source POC table and its existing calculation columns are not modified.

-- Derive column types directly from the source table to avoid type drift.
CREATE TABLE poc_target_calculations AS
SELECT
    company_id,
    trade_date,
    daily_adjusted_return,
    volatility_20d,
    volatility_floor_p20,
    adjusted_volatility,
    forward_return_5d,
    risk_adjusted_return
FROM poc_stock_prices_daily
WITH NO DATA;

ALTER TABLE poc_target_calculations
    ADD COLUMN calculation_version TEXT NOT NULL DEFAULT 'US-01-v1',
    ADD COLUMN calculated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP;

ALTER TABLE poc_target_calculations
    ADD CONSTRAINT pk_poc_target_calculations
        PRIMARY KEY (company_id, trade_date),
    ADD CONSTRAINT fk_poc_target_calculations_poc_prices
        FOREIGN KEY (company_id, trade_date)
        REFERENCES poc_stock_prices_daily (company_id, trade_date)
        ON DELETE CASCADE;

CREATE INDEX idx_poc_target_calculations_trade_date
    ON poc_target_calculations (trade_date);

-- Backfill all existing POC rows, including warm-up observations and
-- evaluation rows whose forward return/target is NULL at the end of the period.
INSERT INTO poc_target_calculations (
    company_id,
    trade_date,
    daily_adjusted_return,
    volatility_20d,
    volatility_floor_p20,
    adjusted_volatility,
    forward_return_5d,
    risk_adjusted_return
)
SELECT
    company_id,
    trade_date,
    daily_adjusted_return,
    volatility_20d,
    volatility_floor_p20,
    adjusted_volatility,
    forward_return_5d,
    risk_adjusted_return
FROM poc_stock_prices_daily
ORDER BY trade_date, company_id;
