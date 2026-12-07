# Restore a backup made by backup_db.ps1 into the local database.
# Run from the project root:   .\scripts\restore_db.ps1 backups\egx_gp_2026-12-07.dump
#
# How it avoids conflicts:
#   1. Structure comes from Flyway, data from the dump. The dump is data-only, so it never creates or
#      drops tables, and the schema stays exactly what the migrations built.
#   2. The backup's .schema.txt must equal this database's migrations (same versions, same checksums).
#      Otherwise columns could differ, so it refuses. Fix: git pull + docker compose up -d (or use a newer backup).
#   3. Every table must be empty (a fresh database). Otherwise primary keys would clash, so it refuses.
#      Fix: .\scripts\reset_db.ps1 (or docker compose down -v; docker compose up -d).
#   4. pg_restore runs as ONE transaction (--single-transaction --exit-on-error): all or nothing.
#      pg_dump writes table data in foreign-key order and includes the sequence values (SERIAL ids).
# Afterwards run .\scripts\verify_db.ps1. It must say ALL MATCH.
param([Parameter(Mandatory = $true)][string]$File)
$ErrorActionPreference = "Stop"

if (-not (Test-Path $File)) { throw "Backup not found: $File" }
$schemaFile = $File -replace '\.dump$', '.schema.txt'
if (-not (Test-Path $schemaFile)) { throw "Missing $schemaFile (it is written next to the dump by backup_db.ps1)." }

# 2. same migrations?
$current = Get-Content db\queries\schema_version.sql -Raw | docker exec -i egx_postgres psql -U gp -d egx_gp -At
if ($LASTEXITCODE -ne 0) { throw "Database not reachable or not migrated. Run: docker compose up -d" }
$expected = Get-Content $schemaFile
$diff = Compare-Object @($expected) @($current)
if ($diff) {
    Write-Host "Backup schema (<=) vs this database (=>):"
    $diff | ForEach-Object { Write-Host ("  {0} {1}" -f $_.SideIndicator, $_.InputObject) }
    throw "The backup was made with different migrations. git pull, docker compose up -d, or use a matching backup."
}

# 3. empty database?
$nonEmpty = docker exec egx_postgres psql -U gp -d egx_gp -At -c @"
SELECT string_agg(table_name, ', ' ORDER BY table_name) FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE' AND table_name <> 'flyway_schema_history'
  AND (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM %I', table_name), false, true, '')))[1]::text::int > 0
"@
if ($nonEmpty) { throw "These tables already have data: $nonEmpty. Reset first: .\scripts\reset_db.ps1" }

# 4. restore, all or nothing
docker cp $File egx_postgres:/tmp/egx_gp_restore.dump | Out-Null
if ($LASTEXITCODE -ne 0) { throw "docker cp failed" }
docker exec egx_postgres pg_restore -U gp -d egx_gp --data-only --single-transaction --exit-on-error `
    /tmp/egx_gp_restore.dump
$rc = $LASTEXITCODE
docker exec egx_postgres rm -f /tmp/egx_gp_restore.dump
if ($rc -ne 0) { throw "pg_restore failed; nothing was restored (single transaction)." }
Write-Host "Restored $File. Now run: .\scripts\verify_db.ps1   (it must say ALL MATCH)"
