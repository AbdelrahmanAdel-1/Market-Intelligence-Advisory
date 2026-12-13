-- V17: Remove warm-up observations from the POC target-calculation output.
--
-- Keep the 75 warm-up observations in poc_stock_prices_daily.
-- They remain necessary when recalculating rolling volatility for the
-- first evaluation-period observations.
--
-- This migration only removes rows before the approved evaluation period
-- from poc_target_calculations. It does not modify source market data.

DELETE FROM poc_target_calculations
WHERE trade_date < DATE '2021-08-01';

-- Fail the migration if the target table does not contain exactly the
-- expected 15-company evaluation window (15 x 243 = 3,645 rows).
DO $$
DECLARE
    actual_rows BIGINT;
    expected_rows CONSTANT BIGINT := 3645;
    actual_min_date DATE;
    actual_max_date DATE;
BEGIN
    SELECT COUNT(*), MIN(trade_date), MAX(trade_date)
    INTO actual_rows, actual_min_date, actual_max_date
    FROM poc_target_calculations;

    IF actual_rows <> expected_rows
       OR actual_min_date <> DATE '2021-08-01'
       OR actual_max_date <> DATE '2022-07-31' THEN
        RAISE EXCEPTION
            'V17 validation failed: rows=%, min_date=%, max_date=%. Expected 3645 rows from 2021-08-01 through 2022-07-31.',
            actual_rows, actual_min_date, actual_max_date;
    END IF;
END $$;
