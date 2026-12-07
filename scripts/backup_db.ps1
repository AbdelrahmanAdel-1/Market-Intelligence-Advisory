# Back up all DATA of the local database to backups\egx_gp_<date>.dump (+ .schema.txt).
# Run from the project root:   .\scripts\backup_db.ps1          (-Force overwrites today's backup)
#
# Data only: the structure always comes from the Flyway migrations, never from a dump. The .schema.txt
# file records which migrations (and checksums) the data belongs to; restore_db.ps1 checks it.
# backups/ is git-ignored. Share a backup with teammates over the team drive, never through git.
param([switch]$Force)
$ErrorActionPreference = "Stop"

$date = Get-Date -Format "yyyy-MM-dd"
New-Item -ItemType Directory -Force backups | Out-Null
$dump = "backups\egx_gp_$date.dump"
$schema = "backups\egx_gp_$date.schema.txt"
if ((Test-Path $dump) -and -not $Force) { throw "$dump already exists. Use -Force to overwrite it." }

# pg_dump writes inside the container, then docker cp copies the file out byte for byte
# (piping a binary dump through PowerShell would corrupt it).
docker exec egx_postgres pg_dump -U gp -d egx_gp --format=custom --data-only `
    --exclude-table=flyway_schema_history --file=/tmp/egx_gp_backup.dump
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed. Is the database running? (docker compose up -d)" }
docker cp egx_postgres:/tmp/egx_gp_backup.dump $dump | Out-Null
if ($LASTEXITCODE -ne 0) { throw "docker cp failed" }
docker exec egx_postgres rm -f /tmp/egx_gp_backup.dump

$version = Get-Content db\queries\schema_version.sql -Raw | docker exec -i egx_postgres psql -U gp -d egx_gp -At
if ($LASTEXITCODE -ne 0) { throw "could not read flyway_schema_history" }
Set-Content -Path $schema -Value $version -Encoding ascii

$size = "{0:N1} MB" -f ((Get-Item $dump).Length / 1MB)
Write-Host "Wrote $dump ($size) and $schema"
Write-Host "Teammates restore it with:  .\scripts\restore_db.ps1 $dump"
