<#
.SYNOPSIS
  Expose Rover publicly with a Cloudflare Quick Tunnel (free, no account, no domain).

.DESCRIPTION
  Starts the "cloudflared" container (docker compose profile "tunnel"), waits for Cloudflare to assign
  a https://<random>.trycloudflare.com address and prints it.

  IMPORTANT: Quick Tunnel URLs are temporary. A new URL is assigned whenever the tunnel restarts
  (laptop reboot, Docker restart, this script with -Restart). There is no uptime guarantee. Use it for
  testing and a small invited beta, not as a permanent address.

  With -UpdateEnv the script writes the URL to APP_URL in backend\.env and restarts the API and worker,
  so e-mail links and sign-in redirects use it.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\start-tunnel.ps1
  powershell -ExecutionPolicy Bypass -File scripts\start-tunnel.ps1 -UpdateEnv
  powershell -ExecutionPolicy Bypass -File scripts\start-tunnel.ps1 -Restart     # get a fresh URL
#>
param(
    [switch]$UpdateEnv,
    [switch]$Restart,
    [int]$TimeoutSeconds = 90
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $Root 'backend\.env'
Set-Location $Root

function Fail($text) { Write-Host "ERROR: $text" -ForegroundColor Red; exit 1 }

$front = (docker compose --env-file $EnvFile ps -q frontend) | Select-Object -First 1
if (-not $front) { Fail 'Rover is not running. Start it first: scripts\start-rover.ps1' }

if ($Restart) { docker compose --env-file $EnvFile --profile tunnel rm -sf cloudflared | Out-Null }
Write-Host '==> Starting Cloudflare Quick Tunnel' -ForegroundColor Cyan
docker compose --env-file $EnvFile --profile tunnel up -d cloudflared
if ($LASTEXITCODE -ne 0) { Fail 'Could not start the cloudflared container (see above).' }

$url = $null
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
do {
    Start-Sleep -Seconds 2
    $logs = (docker compose --env-file $EnvFile --profile tunnel logs --no-color cloudflared 2>&1) -join "`n"
    $found = [regex]::Matches($logs, 'https://[a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com')
    if ($found.Count) { $url = $found[$found.Count - 1].Value }   # newest URL wins after restarts
    # cloudflared retries on its own (container restart policy); report progress, keep waiting.
    $failures = ([regex]::Matches($logs, 'failed to request quick Tunnel')).Count
    if ($failures -and -not $url) { Write-Host "    Cloudflare did not answer yet (attempt $failures); retrying..." -ForegroundColor Yellow }
} until ($url -or (Get-Date) -gt $deadline)
if (-not $url) {
    $last = ($logs -split "`n" | Where-Object { $_ -match 'failed|error|ERR' } | Select-Object -Last 2) -join "`n"
    Fail "No tunnel URL after $TimeoutSeconds s. Cloudflare's Quick Tunnel service did not respond (network or rate limit).`n$last`nTry again in a few minutes: scripts\start-tunnel.ps1 -Restart"
}

# Verify the URL actually reaches Rover through Cloudflare (DNS for new tunnels can take a few seconds).
$ok = $false
for ($i = 0; $i -lt 15 -and -not $ok; $i++) {
    try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 "$url/api/status"; $ok = $r.StatusCode -eq 200 } catch { Start-Sleep -Seconds 3 }
}

Write-Host ''
Write-Host "Public URL: $url" -ForegroundColor Green
if ($ok) { Write-Host '    Verified: the Rover API answered through the tunnel.' } else { Write-Host '    Not reachable yet; Cloudflare DNS can take up to a minute. Try the URL in a browser shortly.' -ForegroundColor Yellow }
Write-Host '    Temporary: this URL changes whenever the tunnel restarts. Do not hard-code it anywhere.' -ForegroundColor Yellow

if ($UpdateEnv) {
    $text = Get-Content $EnvFile -Raw
    if ($text -match '(?m)^APP_URL=.*$') { $text = $text -replace '(?m)^APP_URL=.*$', "APP_URL=$url" } else { $text += "`r`nAPP_URL=$url`r`n" }
    [System.IO.File]::WriteAllText($EnvFile, $text, (New-Object System.Text.UTF8Encoding $false))
    Write-Host '==> APP_URL updated in backend\.env; restarting api and worker' -ForegroundColor Cyan
    docker compose --env-file $EnvFile up -d --no-deps api worker | Out-Null
}

Write-Host ''
Write-Host 'If you use these features, update them to the new URL (they cannot follow a changing URL automatically):'
Write-Host "    GitHub App  > Webhook URL ............ $url/api/github/webhook"
Write-Host "    GitHub App  > Setup URL .............. $url/api/github/setup"
Write-Host "    GitHub OAuth app > Callback URL ...... $url/api/auth/oauth/github/callback"
Write-Host "    Google OAuth > Redirect URI .......... $url/api/auth/oauth/google/callback"
if (-not $UpdateEnv) { Write-Host '    APP_URL in backend\.env (or rerun with -UpdateEnv) so e-mails and sign-in redirects use it.' }
