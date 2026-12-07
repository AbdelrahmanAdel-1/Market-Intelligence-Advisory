# Load price data into PostgreSQL, apply manual corrections, print health checks.
.\.venv\Scripts\Activate.ps1
Get-Content .env | Where-Object { $_ -match '^PG_DSN=' } | ForEach-Object { $env:PG_DSN = $_.Substring(7) }
python -m egx_mi.ingestion.quant.load_quant_data
Get-Content db\queries\corrections.sql | docker exec -i egx-postgres psql -U egx_admin -d egx_gp
Get-Content db\queries\data_quality.sql | docker exec -i egx-postgres psql -U egx_admin -d egx_gp
