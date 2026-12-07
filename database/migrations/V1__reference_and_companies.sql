-- V1: reference data and the company master.
-- Creates data_sources, companies, company_aliases (+ idx_aliases_lookup).
-- Every later table points back here: prices, news links and predictions all
-- reference companies(company_id), and price/action rows cite data_sources.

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
