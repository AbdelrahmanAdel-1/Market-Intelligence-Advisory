-- V8__create_poc_stock_prices_daily.sql
--
-- Creates a POC-only copy of stock_prices_daily using the existing master
-- table as the source. The master table is not modified.
--
-- POC period: 2021-08-01 through 2022-07-31 (inclusive).
-- GB Auto's database ticker during the stored history is GBCO (historical
-- POC ticker: AUTO). Elsewedy Electric is stored as SWDY.

CREATE TABLE poc_stock_prices_daily
(
    LIKE stock_prices_daily INCLUDING ALL
);

-- PostgreSQL LIKE INCLUDING ALL copies defaults, CHECK constraints, indexes,
-- and other table properties, but does not copy foreign-key constraints.
-- Recreate the source table's key relationships on the POC table.
ALTER TABLE poc_stock_prices_daily
    ADD CONSTRAINT fk_poc_stock_prices_daily_company
        FOREIGN KEY (company_id) REFERENCES companies (company_id),
    ADD CONSTRAINT fk_poc_stock_prices_daily_source
        FOREIGN KEY (source_id) REFERENCES data_sources (source_id),
    ADD CONSTRAINT fk_poc_stock_prices_daily_open_source
        FOREIGN KEY (open_source_id) REFERENCES data_sources (source_id);

INSERT INTO poc_stock_prices_daily
SELECT *
FROM stock_prices_daily
WHERE trade_date >= DATE '2021-08-01'
  AND trade_date <= DATE '2022-07-31'
  AND ticker IN (
      'EGAL', -- Egypt Aluminium
      'SUGR', -- Delta Sugar
      'ASCM', -- ASCOM for Mining
      'ABUK', -- Abu Qir Fertilizers
      'MASR', -- Madinet Masr
      'COMI', -- Commercial International Bank
      'HRHO', -- EFG Hermes
      'PHDC', -- Palm Hills Developments
      'EAST', -- Eastern Company
      'ISPH', -- Ibn Sina Pharma
      'GBCO', -- GB Auto (historical POC ticker: AUTO)
      'ETEL', -- Telecom Egypt
      'PHAR', -- EIPICO
      'SKPC', -- Sidi Kerir Petrochemicals
      'SWDY'  -- Elsewedy Electric
  );

-- Fail the migration if the source query did not produce all 15 POC companies.
DO $$
DECLARE
    company_count integer;
    row_count bigint;
BEGIN
    SELECT COUNT(DISTINCT company_id), COUNT(*)
      INTO company_count, row_count
    FROM poc_stock_prices_daily;

    IF company_count <> 15 THEN
        RAISE EXCEPTION
            'POC snapshot validation failed: expected 15 companies, found % (rows=%)',
            company_count, row_count;
    END IF;

    IF row_count = 0 THEN
        RAISE EXCEPTION
            'POC snapshot validation failed: no records were inserted';
    END IF;
END
$$;
