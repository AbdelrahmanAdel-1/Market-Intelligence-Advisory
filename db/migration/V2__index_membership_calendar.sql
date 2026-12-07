-- V2: EGX100 membership over time and the EGX trading calendar.
-- Creates index_periods, index_constituents, trading_calendar.
-- Membership per period gives a survivorship-bias-free universe; the calendar
-- maps news to the first trading day it can affect (see R__views.sql).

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
