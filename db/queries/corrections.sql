-- Manual data fixes. Every fix goes in this file (with the evidence link), so the
-- database can be rebuilt from scratch and end up identical. Run after loading, as ONE transaction:
--   psql "$PG_DSN" -1 -v ON_ERROR_STOP=1 -f db/queries/corrections.sql
-- `load_quant_data --replace` runs this file inside its own reload transaction, so it must NOT
-- contain BEGIN / COMMIT. Every statement must be safe to run once on freshly loaded data.
-- A fix that changes data must update db/expected_state.json in the same PR (CONTRIBUTING.md).
-- Source of the items: docs/data_quality/price_jumps_to_review.csv

-- 1) Confirmed corporate actions (splits / bonus shares). ratio = price multiplier.
--    Example (NOT verified - fill in the real ratio and link before uncommenting):
-- INSERT INTO corporate_actions (company_id, ex_date, action_type, ratio, notes)
-- VALUES ('EGXCO_EGS65851C015', '2025-08-17', 'split', 0.25, 'OCDI - <EGX disclosure link>')
-- ON CONFLICT DO NOTHING;

-- 2) Bad rows -> excluded from modelling (kept for audit)
-- ASPI placeholder prices before trading resumed (frozen 0.0046, zero volume)
-- UPDATE stock_prices_daily SET is_usable = false
-- WHERE ticker = 'ASPI' AND trade_date < '2021-10-11';
