<#
.SYNOPSIS
  Start the whole app: the PostgreSQL container, the API and the production dashboard.

.DESCRIPTION
  1. Starts the database container (docker compose service "db") and waits until it is ready.
  2. Starts the FastAPI service on http://localhost:8000 and waits for /v1/models.
  3. Builds the dashboard (unless -SkipBuild and a build exists) and starts it on http://localhost:3100.
  API and dashboard run in the background; their logs and process ids go to .run\ (git-ignored).
  Stop them with scripts\stop_app.ps1 (the database keeps running).

  Needs: Docker Desktop, the project venv (.venv) and dashboard\node_modules (see scripts\setup.ps1).
  "Why did the rank change?" also needs data\processed\explain\score_parts.json; the script builds it
  once if it is missing (python -m egx_mi.models.score_parts, about a minute).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\start_app.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\start_app.ps1 -SkipBuild
#>
param([switch]$SkipBuild)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Run = Join-Path $Root ".run"
New-Item -ItemType Directory -Force $Run | Out-Null
$Python = Join-Path $Root ".venv\Scripts\python.exe"

function Wait-Url([string]$Url, [int]$Seconds, [string]$What) {
  $deadline = (Get-Date).AddSeconds($Seconds)
  while ((Get-Date) -lt $deadline) {
    try {
      $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5
      if ($r.StatusCode -lt 500) { Write-Host "  $What is up ($Url)"; return }
    } catch { Start-Sleep -Seconds 2 }
  }
  throw "$What did not answer at $Url within $Seconds s. See the logs in $Run."
}

function Test-Port([int]$Port) {
  return [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

if (-not (Test-Path $Python)) { throw "No .venv found. Run scripts\setup.ps1 first." }

Write-Host "1/3 Database"
Push-Location $Root
try { docker compose up -d db | Out-Host } finally { Pop-Location }
$deadline = (Get-Date).AddSeconds(90)
do {
  $state = docker inspect -f "{{.State.Health.Status}}" egx-postgres 2>$null
  if ($state -eq "healthy") { break }
  Start-Sleep -Seconds 2
} while ((Get-Date) -lt $deadline)
if ($state -ne "healthy") { throw "The database container did not become healthy (state: $state)." }
Write-Host "  database is ready"

Write-Host "2/3 API"
$parts = Join-Path $Root "data\processed\explain\score_parts.json"
if (-not (Test-Path $parts)) {
  Write-Host "  building score parts for 'Why did the rank change?' (once)"
  $env:PYTHONPATH = Join-Path $Root "src"
  & $Python -m egx_mi.models.score_parts
}
if (Test-Port 8000) {
  Write-Host "  something already listens on port 8000; using it"
} else {
  $env:PYTHONPATH = Join-Path $Root "src"
  $api = Start-Process -FilePath $Python -ArgumentList "-m", "uvicorn", "--factory", "egx_mi.api.risk_ranking:create_app", "--port", "8000" `
    -WorkingDirectory $Root -RedirectStandardOutput (Join-Path $Run "api.log") -RedirectStandardError (Join-Path $Run "api.err.log") -WindowStyle Hidden -PassThru
  Set-Content -Path (Join-Path $Run "api.pid") -Value $api.Id -Encoding ascii
}
Wait-Url "http://localhost:8000/v1/models" 60 "API"

Write-Host "3/3 Dashboard (production build)"
$Dash = Join-Path $Root "dashboard"
if (-not (Test-Path (Join-Path $Dash "node_modules"))) { throw "dashboard\node_modules is missing. Run: cd dashboard; npm install" }
if (-not (Test-Path (Join-Path $Dash ".env.local"))) { Write-Warning "dashboard\.env.local is missing: sign-in needs it (copy .env.example and fill it in)." }
if (Test-Port 3100) {
  Write-Host "  something already listens on port 3100; using it"
} else {
  Push-Location $Dash
  try {
    if (-not $SkipBuild -or -not (Test-Path (Join-Path $Dash ".next\BUILD_ID"))) {
      npm run build | Out-Host
      if ($LASTEXITCODE -ne 0) { throw "The dashboard build failed." }
    }
  } finally { Pop-Location }
  $dash = Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npm run start" -WorkingDirectory $Dash `
    -RedirectStandardOutput (Join-Path $Run "dashboard.log") -RedirectStandardError (Join-Path $Run "dashboard.err.log") -WindowStyle Hidden -PassThru
  Set-Content -Path (Join-Path $Run "dashboard.pid") -Value $dash.Id -Encoding ascii
}
Wait-Url "http://localhost:3100/sign-in" 90 "Dashboard"

Write-Host ""
Write-Host "Ready: http://localhost:3100  (API docs: http://localhost:8000/docs)"
Write-Host "Stop the API and dashboard with: powershell -ExecutionPolicy Bypass -File scripts\stop_app.ps1"
