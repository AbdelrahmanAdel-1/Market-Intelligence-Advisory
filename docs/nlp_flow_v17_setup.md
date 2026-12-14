# Reproduce the PoC news dataset from Flyway V17

Start with the existing PostgreSQL database at Flyway V17 and the team's `news_data.zip`. Keep the existing `.env` so Docker Compose and Python connect to the same database. Place the ZIP at the repository root or set `$archive` below to its full path. The archive is shared separately from Git.

## 1. Check out the branch and prepare Python

Run these commands from your repository root in PowerShell. If `NLP-flow` already exists locally, use `git switch NLP-flow`.

```powershell
git fetch origin
git switch --track origin/NLP-flow

if (-not (Test-Path .\.venv\Scripts\python.exe)) {
    py -3.10 -m venv .venv
}
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install -e .

$archive = (Resolve-Path .\news_data.zip).Path
(Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash
```

The archive used to verify the published counts has SHA-256 `E1D5EC7DFACD3690D8CE7A1E7A4647784B271D08342844E14A0851FF51E3BAF7`.

## 2. Confirm the starting database

```powershell
docker compose up -d db

@'
SELECT version, description, success
FROM public.flyway_schema_history
WHERE version IS NOT NULL AND success
ORDER BY installed_rank DESC
LIMIT 1;

SELECT count(DISTINCT company_id) AS poc_companies
FROM public.poc_stock_prices_daily
WHERE trade_date BETWEEN DATE '2021-08-01' AND DATE '2022-07-31';
'@ | docker compose exec -T db sh -lc 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Continue when this shows version `17` and `15` PoC companies. The V17 database must already contain the project's trading calendar, company mappings and PoC price data.

## 3. Apply V18–V20, then load news and tickers

Run these commands in order. Continue after each command succeeds.

```powershell
docker compose run --rm -e FLYWAY_TARGET=20 flyway

& $python -m egx_mi.ingestion.news.load_news_data --archive $archive
& $python -m egx_mi.ingestion.news.backfill_article_tickers --archive $archive
& $python -m egx_mi.ingestion.news.backfill_article_tickers --archive $archive --infer-missing
```

V18 creates the provenance table, while V19 and V20 add the original and inferred ticker arrays. The first Flyway run also installs the updated preprocessing and quality views. The full importer works with an already-loaded archive by retaining existing article URLs and associations and adding missing provenance and links.

Before moving to V21–V23, verify the archive load and the V22 view dependencies.

```powershell
@'
SELECT count(DISTINCT snapshot_path) AS snapshots,
       count(*) AS source_records,
       count(DISTINCT article_id) AS linked_articles
FROM public.news_article_provenance;

SELECT to_regclass('public.v_news_articles_preprocessed') AS preprocessing_view,
       to_regclass('public.v_news_article_quality') AS quality_view;
'@ | docker compose exec -T db sh -lc 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Expected archive counts are **11 snapshots**, **19,347 source records** and **18,867 linked articles**. Both view names should appear. If the views are missing, stop before V21 and run `docker compose run --rm -e FLYWAY_TARGET=current flyway` to apply the repeatable migration, then check again.

## 4. Apply V21–V23 and verify the result

V21 fills remaining ticker aliases. V22 selects and inserts the PoC articles using the already-loaded archive and views. V23 renames the populated table to `direct_poc_article_news`.

```powershell
docker compose run --rm -e FLYWAY_TARGET=23 flyway

@'
SELECT count(*) AS articles,
       sum(cardinality(company_ids)) AS article_company_links,
       count(*) FILTER (WHERE review_note IS NOT NULL) AS reviewed_articles,
       min(effective_trade_date) AS first_trading_date,
       max(effective_trade_date) AS last_trading_date
FROM public.direct_poc_article_news;
'@ | docker compose exec -T db sh -lc 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Expected result: **1,803 articles**, **2,364 article–company links**, **2 reviewed articles** and effective dates from **2021-08-01** to **2022-07-31**. See [the dataset documentation](poc_news_dataset.md) for the complete company breakdown and its SQL query.

Running the final Flyway command before loading provenance can leave V22 with no articles. Flyway applies V22 once, so rerunning `migrate` after ingestion does not repopulate it. Keep the two migration phases in order.
