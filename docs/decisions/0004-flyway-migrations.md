# 0004 - Flyway migrations for the database schema
Date: 2026-12-07   Status: accepted (replaces the schema workflow in 0001)

## Context
The whole schema was one file, `db/schema.sql`, which the PostgreSQL container ran only on its first
start. Changing it meant either editing that file and wiping every teammate's database, or writing
ad-hoc `ALTER` statements that nobody else got. Nothing recorded which version of the schema a
database had. Options: keep `schema.sql`; hand-written numbered scripts; Alembic; Flyway.

## Decision
Flyway (`flyway/flyway:13.13.0`), running in Docker next to PostgreSQL.
- Every table, index, constraint and view is created by a migration in `db/migration/`:
  versioned files `V1__...` to `V5__...` (split from the old `schema.sql` with identical definitions)
  and one repeatable file `R__views.sql` for all views.
- `docker compose up -d` waits for PostgreSQL to be healthy, then runs `flyway migrate`.
- A change is always a **new** migration; applied migrations are never edited.
- `cleanDisabled=true`, so `flyway clean` cannot wipe a database by accident.
- Data stays outside Flyway: the loader fills the tables and `db/queries/corrections.sql` fixes data.
- Everything stays in the `public` schema (namespaces were considered and rejected for now: they would
  require schema-qualified names in the loader, views, queries and notebooks for little benefit at 18 tables).
- `db/schema.sql` is deleted. `db/schema_snapshot.sql` is a generated, read-only `pg_dump --schema-only`
  for reading and review (`scripts/dump_schema.ps1`).

## Why
- Every database records its version in `flyway_schema_history`; `flyway info` shows it.
- Teammates get schema changes with `git pull` + `docker compose up -d`, without losing loaded data.
- Checksums stop someone from silently changing a migration that others have already applied.
- Plain SQL files, so the team needs no new language; Flyway is language-independent, unlike Alembic,
  which would tie the schema to SQLAlchemy models we do not use.
- Views in a repeatable migration are rebuilt whenever they change, without a new version number.

## Consequences
- The database has 19 tables (18 project tables + `flyway_schema_history`) and 4 views.
- CI runs `flyway migrate` + `flyway info` against a fresh PostgreSQL 16 on every pull request.
- Rules for writing migrations: `CONTRIBUTING.md`. How-to: `README.md`.
- A migration number can clash between two open PRs; the second one to merge renumbers.
