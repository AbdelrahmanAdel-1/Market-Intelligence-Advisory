# The FULL way to build the quant data from the raw zips (see docs/team_data_setup.md):
#   check the raw files -> load -> apply corrections.sql (one transaction) -> verify_db (must say ALL MATCH)
# Run from the project root after `docker compose up -d`:
#   .\scripts\load_data.ps1             into an empty database (fresh, or after reset_db.ps1)
#   .\scripts\load_data.ps1 -Replace    reload over existing quant data (loader --replace: one transaction,
#                                       re-applies corrections.sql itself; refuses if news/sentiment/predictions
#                                       reference the companies)
param([switch]$Replace)
$ErrorActionPreference = "Stop"
$py = ".\.venv\Scripts\python.exe"

Write-Host "== 1/4 check raw data against db/data_manifest.csv"
& $py -m egx_mi.ingestion.quant.raw_inputs --check
if ($LASTEXITCODE -ne 0) { throw "Raw data differs from the manifest: fix data/raw/quant first (docs/team_data_setup.md)." }

if ($Replace) {
    Write-Host "== 2/4 + 3/4 reload and re-apply corrections (one transaction)"
    & $py -m egx_mi.ingestion.quant.load_quant_data --replace
    if ($LASTEXITCODE -ne 0) { throw "Loader failed; nothing was changed (one transaction)." }
} else {
    Write-Host "== 2/4 load"
    & $py -m egx_mi.ingestion.quant.load_quant_data
    if ($LASTEXITCODE -ne 0) { throw "Loader failed. If the tables already have data, use -Replace or .\scripts\reset_db.ps1." }
    Write-Host "== 3/4 apply db/queries/corrections.sql (one transaction)"
    Get-Content db\queries\corrections.sql -Raw | docker exec -i egx_postgres psql -U gp -d egx_gp -q -1 -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw "corrections.sql failed; none of its fixes were applied." }
}

Write-Host "== 4/4 verify"
& $py -m egx_mi.ingestion.quant.verify_db
exit $LASTEXITCODE
