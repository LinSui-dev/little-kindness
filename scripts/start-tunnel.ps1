. "$PSScriptRoot\common.ps1"
$cloudflaredPath = Join-Path $ProjectRoot '.tools\cloudflared\cloudflared.exe'
if (-not (Test-Path -LiteralPath $cloudflaredPath)) {
    $cloudflared = Get-Command cloudflared -ErrorAction SilentlyContinue
    if (-not $cloudflared) { throw 'Run scripts/install-cloudflared.ps1 first. No paid account or domain is required for Quick Tunnel.' }
    $cloudflaredPath = $cloudflared.Source
}
$publicPort = if ($env:PUBLIC_PORT) { [int]$env:PUBLIC_PORT } else { 8000 }
if (-not (Get-NetTCPConnection -LocalPort $publicPort -State Listen -ErrorAction SilentlyContinue)) { throw 'Start the public service first.' }
$recordFile = Join-Path $RuntimeDir 'tunnel.json'
if (Test-Path -LiteralPath $recordFile) { throw 'A tunnel record exists. Run scripts/stop.ps1 -TunnelOnly before creating a new tunnel.' }
New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null
$tunnelLog = Join-Path $RuntimeDir 'tunnel.err.log'
$protocol = if ($env:CLOUDFLARED_PROTOCOL) { $env:CLOUDFLARED_PROTOCOL } else { 'http2' }
if ($protocol -notin @('auto', 'http2', 'quic')) { throw 'CLOUDFLARED_PROTOCOL must be auto, http2 or quic.' }
$process = Start-Process -FilePath $cloudflaredPath -ArgumentList @('tunnel','--url',"http://127.0.0.1:$publicPort",'--no-autoupdate','--protocol',$protocol,'--edge-ip-version','4') -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $RuntimeDir 'tunnel.out.log') -RedirectStandardError $tunnelLog
Start-Sleep -Milliseconds 250
$process.Refresh()
if ($process.HasExited) { throw 'Tunnel process exited. Inspect .runtime/tunnel.err.log.' }
Save-ProcessRecord -Process $process -Name 'tunnel'
Write-Host 'Free temporary tunnel launched. Read the HTTPS URL in .runtime/tunnel.err.log.'
Write-Host 'Copy that URL to Admin > Activity configuration > Public HTTPS URL, then download a new QR code.'
Write-Host 'A new tunnel uses a different hostname. Do not recreate during an activity with pending opportunities.'
