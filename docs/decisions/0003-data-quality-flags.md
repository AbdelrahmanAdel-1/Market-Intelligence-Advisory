# 0003 - Flag data problems, never silently fix them
Date: 2026-12-07   Status: accepted

## Decision
Every price row keeps its raw values plus `quality_flag` and `is_usable`. Corrections are recorded in
`corporate_actions` or `db/queries/corrections.sql` with an evidence link.

## Why
The results must be reproducible and defensible: anyone can rebuild the database and see exactly what
was changed and why.
