<#
.SYNOPSIS
  Report what is actually running: Docker, containers, API, Turso, Redis, worker, tunnels, deployed apps.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\check-rover.ps1
#>
$Root = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $Root 'backend\.env'
Set-Location $Root
$problems = 0

function Show($name, $ok, $detail) {
    $mark = if ($ok) { 'OK  ' } else { 'FAIL' }
    $color = if ($ok) { 'Green' } else { 'Red' }
    Write-Host ("{0} {1,-22} {2}" -f $mark, $name, $detail) -ForegroundColor $color
    if (-not $ok) { $script:problems++ }
}

docker info *> $null
Show 'Docker' ($LASTEXITCODE -eq 0) $(if ($LASTEXITCODE -eq 0) { (docker version --format '{{.Server.Version}}') } else { 'not running: start Docker Desktop' })
if ($LASTEXITCODE -ne 0) { exit 1 }

foreach ($svc in 'redis', 'api', 'worker', 'frontend', 'traefik') {
    $id = (docker compose --env-file $EnvFile ps -q $svc) | Select-Object -First 1
    $state = if ($id) { docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' $id } else { 'not started' }
    Show "container $svc" ($state -in 'healthy', 'running') $state
}

try {
    $status = Invoke-RestMethod -TimeoutSec 10 'http://localhost:8080/api/status'
    Show 'API (localhost:8080)' ($status.status -eq 'ok') ("database=" + $status.checks.database + ", queue=" + $status.checks.queue)
} catch { Show 'API (localhost:8080)' $false $_.Exception.Message }

$redis = (docker compose --env-file $EnvFile ps -q redis) | Select-Object -First 1
if ($redis) {
    $workers = docker exec $redis sh -c 'redis-cli -a "$REDIS_PASSWORD" --no-auth-warning --scan --pattern "rover:worker:*"'
    Show 'Worker heartbeat' ([bool]$workers) $(if ($workers) { ($workers -join ', ') } else { 'no worker online: deploys are refused' })
}

$tunnel = (docker compose --env-file $EnvFile --profile tunnel ps -q cloudflared) | Select-Object -First 1
if ($tunnel) {
    $logs = (docker logs $tunnel 2>&1) -join "`n"
    $found = [regex]::Matches($logs, 'https://[a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com')
    $url = if ($found.Count) { $found[$found.Count - 1].Value } else { $null }
    $reach = $false
    if ($url) { try { $reach = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 "$url/api/status").StatusCode -eq 200 } catch {} }
    Show 'App tunnel' $reach $(if ($url) { "$url" + $(if ($reach) { '' } else { ' (not reachable)' }) } else { 'no URL yet' })
} else {
    Write-Host 'INFO App tunnel             not started (scripts\start-tunnel.ps1)' -ForegroundColor Yellow
}

$apps = docker ps --filter 'name=rover-svc-' --format '{{.Names}} ({{.Status}})'
$svcTunnels = docker ps --filter 'name=rover-tunnel-' --format '{{.Names}}'
Write-Host ("INFO Deployed services      {0} running" -f @($apps | Where-Object { $_ }).Count)
$apps | Where-Object { $_ } | ForEach-Object { Write-Host "       $_" }
Write-Host ("INFO Service tunnels        {0} running" -f @($svcTunnels | Where-Object { $_ }).Count)

$mem = docker info --format '{{.MemTotal}}'
if ($mem) { Write-Host ("INFO Docker memory         {0:N1} GB available to Docker (WSL2 VM)" -f ([double]$mem / 1GB)) }

if ($problems) { Write-Host "`n$problems problem(s) found." -ForegroundColor Red; exit 1 }
Write-Host "`nAll checks passed." -ForegroundColor Green
