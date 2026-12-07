# 0001 - PostgreSQL for all project data
Date: 2026-12-07   Status: accepted (replaces the earlier MongoDB plan)

## Context
We store daily prices for ~150 companies, an index, news articles, sentiment scores and model outputs.
MongoDB was considered first.

## Decision
One PostgreSQL database for quantitative and news data. Files for Qlib are exports, never edited.

## Why
- The data is highly structured (company x day) and the core operation is joining prices with
  sentiment on (company, date): a natural fit for SQL.
- Constraints (unique keys, foreign keys, checks) catch data errors at load time.
- Views make the leakage rules (14:30 news cut-off) part of the database, not of each script.

## Consequences
Schema changes go through a new Flyway migration in `database/migrations/` and `docs/data_dictionary.md` together.
