
ALTER TABLE poc_stock_prices_daily
    ADD COLUMN daily_adjusted_return NUMERIC(24,16),
    ADD COLUMN volatility_20d NUMERIC(24,16),
    ADD COLUMN volatility_floor_p20 NUMERIC(24,16),
    ADD COLUMN adjusted_volatility NUMERIC(24,16),
    ADD COLUMN forward_return_5d NUMERIC(24,16),
    ADD COLUMN risk_adjusted_return NUMERIC(24,16);

COMMENT ON COLUMN poc_stock_prices_daily.daily_adjusted_return
    IS 'One-session return calculated from adjusted_close.';

COMMENT ON COLUMN poc_stock_prices_daily.volatility_20d
    IS 'Rolling 20-session sample standard deviation of daily adjusted returns.';

COMMENT ON COLUMN poc_stock_prices_daily.volatility_floor_p20
    IS 'Daily cross-sectional 20th percentile of 20-session volatility across the POC universe.';

COMMENT ON COLUMN poc_stock_prices_daily.adjusted_volatility
    IS 'Maximum of the stock 20-session volatility and daily cross-sectional volatility floor.';

COMMENT ON COLUMN poc_stock_prices_daily.forward_return_5d
    IS 'Forward five-session return calculated using adjusted_close.';

COMMENT ON COLUMN poc_stock_prices_daily.risk_adjusted_return
    IS 'Five-session forward return divided by adjusted volatility multiplied by sqrt(5).';
