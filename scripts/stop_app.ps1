<#
.SYNOPSIS
  Stop the API and dashboard that scripts\start_app.ps1 started (by the process ids it saved in .run\).
  The database container keeps running; stop it with "docker compose stop db" if you want.
#>
$ErrorActionPreference = "Stop"
$Run = Join-Path (Split-Path -Parent $PSScriptRoot) ".run"
foreach ($name in "dashboard", "api") {
  $file = Join-Path $Run "$name.pid"
  if (-not (Test-Path $file)) { Write-Host "${name}: not started by start_app.ps1"; continue }
  $id = [int](Get-Content $file)
  # The dashboard runs under cmd.exe -> npm -> node: stop the whole tree.
  & taskkill.exe /PID $id /T /F 2>$null | Out-Null
  if ($LASTEXITCODE -eq 0) { Write-Host "${name}: stopped (process $id)" } else { Write-Host "${name}: process $id was not running" }
  Remove-Item $file
}
