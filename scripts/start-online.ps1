. "$PSScriptRoot\common.ps1"
$publicPort = if ($env:PUBLIC_PORT) { [int]$env:PUBLIC_PORT } else { 8000 }
$adminPort = if ($env:ADMIN_PORT) { [int]$env:ADMIN_PORT } else { 8001 }
$publicRunning = Get-NetTCPConnection -State Listen -LocalPort $publicPort -ErrorAction SilentlyContinue
$adminRunning = Get-NetTCPConnection -State Listen -LocalPort $adminPort -ErrorAction SilentlyContinue
if (-not $publicRunning -and -not $adminRunning) { & "$PSScriptRoot\start.ps1" }
elseif (-not $publicRunning -or -not $adminRunning) { throw 'Only one application port is listening. Inspect status/logs and stop the owned services before restarting.' }
if ($env:FREE_TUNNEL_PROVIDER -eq 'ngrok') {
    & "$PSScriptRoot\start-ngrok.ps1" -Activate
    & "$PSScriptRoot\start-watch.ps1"
    exit 0
}
$recordFile = Join-Path $RuntimeDir 'tunnel.json'
if (Test-Path -LiteralPath $recordFile) {
    $record = Get-Content -Raw -LiteralPath $recordFile | ConvertFrom-Json
    $process = Get-Process -Id $record.id -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.ToUniversalTime().Ticks -eq $record.started -and $process.Path -eq $record.executable) {
        $urlFile = Join-Path $RuntimeDir 'public-url.txt'
        if ($process.Path -like '*\ssh.exe') {
            $fallbackLog = Join-Path $RuntimeDir 'fallback.out.log'
            if (Test-Path -LiteralPath $fallbackLog) {
                $logText = Get-Content -Raw -LiteralPath $fallbackLog
                $addresses = @()
                if (-not [string]::IsNullOrEmpty($logText)) {
                    $addresses = [regex]::Matches($logText, '(?m)^[^\r\n]*\btunneled\b[^\r\n]*?(https://[a-z0-9.-]+\.(?:lhr\.life|localhost\.run))')
                }
                if ($addresses.Count -gt 0) {
                    & "$PSScriptRoot\configure-public.ps1" -PublicUrl $addresses[$addresses.Count - 1].Groups[1].Value
                    & "$PSScriptRoot\start-watch.ps1"
                    exit 0
                }
            }
        }
        if (-not (Test-Path -LiteralPath $urlFile)) { throw 'Tunnel is already running but its public address has not been configured. Inspect the tunnel logs.' }
        & "$PSScriptRoot\configure-public.ps1" -PublicUrl (Get-Content -Raw -LiteralPath $urlFile).Trim()
        exit 0
    }
    & "$PSScriptRoot\stop.ps1" -TunnelOnly
}
if ($env:FREE_TUNNEL_PROVIDER -eq 'localhostrun') {
    & "$PSScriptRoot\start-fallback.ps1"
} else {
    & "$PSScriptRoot\start-tunnel.ps1"
    Write-Host 'Cloudflare is starting. Once connected, run scripts/configure-public.ps1.'
}
