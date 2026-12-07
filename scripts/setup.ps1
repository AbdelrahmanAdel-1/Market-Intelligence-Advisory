# One-time setup on Windows.   Run from the project root:  .\scripts\setup.ps1
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt            # pinned versions; add extras later, e.g. pip install -e ".[model]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "Created .env - edit it if needed" }
docker compose up -d
Write-Host "Done. Next: unzip the data into data\raw\quant\ and run .\scripts\load_data.ps1"
