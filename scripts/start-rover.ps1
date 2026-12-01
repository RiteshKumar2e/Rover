<#
.SYNOPSIS
  Start the Rover platform with Docker Compose (Windows, Docker Desktop + WSL2).

.DESCRIPTION
  1. Makes sure Docker Desktop is running (starts it if needed).
  2. Checks backend/.env has the settings Rover cannot run without.
  3. Builds and starts: redis, api, worker, traefik (gateway for deployed apps), frontend.
  4. Waits until every container is healthy and prints the local URL.
  The public URL is separate: run scripts\start-tunnel.ps1 afterwards.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\start-rover.ps1
  powershell -ExecutionPolicy Bypass -File scripts\start-rover.ps1 -NoBuild
#>
param(
    [switch]$NoBuild,          # reuse existing images (faster)
    [int]$TimeoutSeconds = 300
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $Root 'backend\.env'
Set-Location $Root

function Write-Step($text) { Write-Host "==> $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host "ERROR: $text" -ForegroundColor Red; exit 1 }

# ---- 1. Docker --------------------------------------------------------------------------------
Write-Step 'Checking Docker'
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    $desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (-not (Test-Path $desktop)) { Fail 'Docker is not running and Docker Desktop was not found. Install Docker Desktop with the WSL2 backend.' }
    Write-Host '    Starting Docker Desktop (this can take a minute)...'
    Start-Process $desktop | Out-Null
    $deadline = (Get-Date).AddSeconds(180)
    do { Start-Sleep -Seconds 5; docker info *> $null } until ($LASTEXITCODE -eq 0 -or (Get-Date) -gt $deadline)
    if ($LASTEXITCODE -ne 0) { Fail 'Docker Desktop did not become ready within 3 minutes.' }
}
Write-Host '    Docker is running.'

# ---- 2. Configuration ---------------------------------------------------------------------------
Write-Step 'Checking backend\.env'
if (-not (Test-Path $EnvFile)) { Fail "backend\.env is missing. See README.md section 'Configure Rover'." }
$envText = Get-Content $EnvFile -Raw
$missing = @()
if ($envText -notmatch '(?m)^(DATABASE_URL|TURSO_DATABASE_URL)=libsql://\S+') { $missing += 'DATABASE_URL (Turso libsql:// URL)' }
foreach ($key in 'TURSO_AUTH_TOKEN', 'REDIS_PASSWORD', 'ROVER_ENCRYPTION_KEY', 'ROVER_SECRET_KEY') {
    if ($envText -notmatch "(?m)^$key=\S+") { $missing += $key }
}
if ($missing.Count) { Fail ("backend\.env is missing: " + ($missing -join ', ')) }
if ($envText -notmatch '(?m)^TRUSTED_REPOS=\S+') {
    Write-Host '    WARNING: TRUSTED_REPOS is empty, so ANY repository can be built on this laptop.' -ForegroundColor Yellow
    Write-Host '             Set it before sharing a public URL (see README "Private beta controls").' -ForegroundColor Yellow
}
if ($envText -notmatch '(?m)^SIGNUP_ALLOWLIST=\S+') {
    Write-Host '    WARNING: SIGNUP_ALLOWLIST is empty, so anyone with the URL can create an account.' -ForegroundColor Yellow
}

# ---- 3. Start ----------------------------------------------------------------------------------
Write-Step 'Starting containers'
$composeArgs = @('compose', '--env-file', $EnvFile, 'up', '-d')
if (-not $NoBuild) { $composeArgs += '--build' }
& docker @composeArgs
if ($LASTEXITCODE -ne 0) { Fail 'docker compose up failed (see the output above).' }

# ---- 4. Wait for health -------------------------------------------------------------------------
Write-Step 'Waiting for services to become healthy'
$services = 'redis', 'api', 'worker', 'frontend'
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
do {
    $states = @{}
    foreach ($svc in $services) {
        $id = (docker compose --env-file $EnvFile ps -q $svc) | Select-Object -First 1
        $states[$svc] = if ($id) { (docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' $id) } else { 'missing' }
    }
    $pending = $states.GetEnumerator() | Where-Object { $_.Value -ne 'healthy' }
    if ($pending) { Start-Sleep -Seconds 5 }
} while ($pending -and (Get-Date) -lt $deadline)
$states.GetEnumerator() | Sort-Object Name | ForEach-Object {
    $color = if ($_.Value -eq 'healthy') { 'Green' } else { 'Red' }
    Write-Host ("    {0,-9} {1}" -f $_.Name, $_.Value) -ForegroundColor $color
}
if ($pending) { Fail "Not healthy after $TimeoutSeconds s. Inspect logs: docker compose --env-file backend\.env logs <service>" }

Write-Host ''
Write-Host 'Rover is running:' -ForegroundColor Green
Write-Host '    App (this computer only): http://localhost:8080'
Write-Host '    Public URL:               run  scripts\start-tunnel.ps1'
Write-Host '    Status:                   run  scripts\check-rover.ps1'
