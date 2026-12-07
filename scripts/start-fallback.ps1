. "$PSScriptRoot\common.ps1"
$publicPort = if ($env:PUBLIC_PORT) { [int]$env:PUBLIC_PORT } else { 8000 }
if (-not (Get-NetTCPConnection -State Listen -LocalPort $publicPort -ErrorAction SilentlyContinue)) { throw 'Start the public application first.' }
if (Test-Path -LiteralPath (Join-Path $RuntimeDir 'tunnel.json')) { throw 'Tunnel record exists. Run scripts/stop.ps1 -TunnelOnly before creating a new tunnel.' }
$ssh = Get-Command ssh.exe -ErrorAction Stop
$keyscan = Get-Command ssh-keyscan.exe -ErrorAction Stop
$keygen = Get-Command ssh-keygen.exe -ErrorAction Stop
New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null
$proxyUrl = $env:FREE_TUNNEL_PROXY
$targetHost = 'localhost.run'
$targetPort = 22
$launched = @()
try {
    if ($proxyUrl) {
        if (Get-NetTCPConnection -State Listen -LocalPort 17844 -ErrorAction SilentlyContinue) { throw 'Relay port 17844 is already in use; stop the existing owned tunnel before retrying.' }
        $relay = Start-Process -FilePath $PythonPath -ArgumentList @('-u','scripts/tunnel-relay.py','--proxy',$proxyUrl,'--port','17844','--target','localhost.run:22') -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $RuntimeDir 'relay.out.log') -RedirectStandardError (Join-Path $RuntimeDir 'relay.err.log')
        $launched += $relay
        Start-Sleep -Milliseconds 300
        $relay.Refresh()
        if ($relay.HasExited) { throw 'Local proxy relay did not start; inspect .runtime/relay.err.log.' }
        Save-ProcessRecord -Process $relay -Name 'relay'
        $targetHost = '127.0.0.1'
        $targetPort = 17844
    }
    $scan = Start-Process -FilePath $keyscan.Source -ArgumentList @('-T','10','-p',"$targetPort",'-t','ed25519',$targetHost) -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $RuntimeDir 'localhost-known-hosts') -RedirectStandardError (Join-Path $RuntimeDir 'localhost-keyscan.err.log')
    if (-not $scan.WaitForExit(20000)) { Stop-Process -Id $scan.Id; throw 'SSH host key scan timed out.' }
    $fingerprint = & $keygen.Source -lf (Join-Path $RuntimeDir 'localhost-known-hosts') -E sha256
    # Pin the fingerprint published by https://localhost.run/docs/security.
    if ($LASTEXITCODE -ne 0 -or $fingerprint -notmatch 'SHA256:pG6qrBxubYfWa1Zadu/V0NUgjEDiBds/7e2xzte/QNM') {
        throw 'SSH host fingerprint did not match the official localhost.run documentation. No tunnel was opened.'
    }
    $arguments = @('-T','-p',"$targetPort",'-o','ConnectTimeout=15','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile=.runtime/localhost-known-hosts','-o','IdentityAgent=none','-o','IdentityFile=none','-o','PubkeyAuthentication=no','-o','PasswordAuthentication=no','-o','KbdInteractiveAuthentication=no','-o','PreferredAuthentications=none','-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=30','-o','ServerAliveCountMax=3','-R',"80:127.0.0.1:$publicPort","nokey@$targetHost")
    $process = Start-Process -FilePath $ssh.Source -ArgumentList $arguments -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $RuntimeDir 'fallback.out.log') -RedirectStandardError (Join-Path $RuntimeDir 'fallback.err.log')
    $launched += $process
    Start-Sleep -Milliseconds 300
    $process.Refresh()
    if ($process.HasExited) { throw 'SSH tunnel did not start; inspect .runtime/fallback.err.log.' }
    Save-ProcessRecord -Process $process -Name 'tunnel'
} catch {
    foreach ($process in $launched) {
        $process.Refresh()
        if (-not $process.HasExited) { Stop-Process -Id $process.Id }
    }
    throw
}
$deadline = [DateTime]::UtcNow.AddSeconds(45)
do {
    $content = Get-Content -Raw -LiteralPath (Join-Path $RuntimeDir 'fallback.out.log') -ErrorAction SilentlyContinue
    $matchesFound = @()
    if (-not [string]::IsNullOrEmpty($content)) {
        $matchesFound = [regex]::Matches($content, '(?m)^[^\r\n]*\btunneled\b[^\r\n]*?(https://[a-z0-9.-]+\.(?:lhr\.life|localhost\.run))')
    }
    if ($matchesFound.Count -gt 0) {
        & "$PSScriptRoot\configure-public.ps1" -PublicUrl $matchesFound[$matchesFound.Count - 1].Groups[1].Value
        & "$PSScriptRoot\start-watch.ps1"
        exit 0
    }
    $process.Refresh()
    if ($process.HasExited) { throw 'SSH tunnel exited before receiving an HTTPS address; inspect the fallback logs.' }
    Start-Sleep -Seconds 1
} while ([DateTime]::UtcNow -lt $deadline)
throw 'The tunnel is still waiting for its public address. Inspect .runtime/fallback.out.log; do not repeatedly create new tunnels.'
