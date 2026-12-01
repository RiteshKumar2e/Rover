<#
.SYNOPSIS
  Stop Rover. Data in Turso and Docker volumes is kept.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\stop-rover.ps1
  powershell -ExecutionPolicy Bypass -File scripts\stop-rover.ps1 -IncludeApps   # also stop deployed services
#>
param(
    [switch]$IncludeApps   # also stop customer service containers and their public tunnels
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $Root 'backend\.env'
Set-Location $Root

Write-Host '==> Stopping the Rover platform (tunnel, frontend, api, worker, gateway, redis)' -ForegroundColor Cyan
docker compose --env-file $EnvFile --profile tunnel stop
if ($LASTEXITCODE -ne 0) { Write-Host 'docker compose stop reported an error (see above).' -ForegroundColor Red; exit 1 }

if ($IncludeApps) {
    $apps = docker ps -q --filter 'name=rover-svc-'
    $tunnels = docker ps -q --filter 'name=rover-tunnel-'
    if ($apps) { Write-Host "==> Stopping $(@($apps).Count) deployed service container(s)"; docker stop $apps | Out-Null }
    if ($tunnels) { Write-Host "==> Stopping $(@($tunnels).Count) service tunnel(s)"; docker stop $tunnels | Out-Null }
    Write-Host '    Deployed services show as stopped in Rover until you start them again from the dashboard.'
} else {
    $running = @(docker ps -q --filter 'name=rover-svc-').Count
    if ($running) { Write-Host "    $running deployed service container(s) are still running (use -IncludeApps to stop them)." }
}
Write-Host 'Stopped. Start again with scripts\start-rover.ps1 -NoBuild' -ForegroundColor Green
