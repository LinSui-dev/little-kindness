param([switch]$Activate)
. "$PSScriptRoot\common.ps1"
$binary=Join-Path $ProjectRoot '.tools\ngrok\ngrok.exe'
$configuration=Join-Path $ProjectRoot '.tools\ngrok\agent.yml'
if (-not (Test-Path -LiteralPath $configuration)) { throw 'Run scripts/configure-ngrok.ps1 locally first. Do not send the token in chat.' }
$domain=$env:NGROK_DOMAIN
if (-not $domain -or $domain -notmatch '^[a-z0-9-]+\.ngrok-free\.(app|dev)$') { throw 'NGROK_DOMAIN must be the assigned free development domain.' }
$publicPort=if($env:PUBLIC_PORT){[int]$env:PUBLIC_PORT}else{8000}
$adminPort=if($env:ADMIN_PORT){[int]$env:ADMIN_PORT}else{8001}
$health=Invoke-RestMethod -Uri "http://127.0.0.1:$publicPort/api/health" -TimeoutSec 5
if($health.data.service -ne 'public'){throw 'The public application is not ready.'}
New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null
$recordFile=Join-Path $RuntimeDir 'ngrok.json'
$running=$false
$process=$null
if(Test-Path -LiteralPath $recordFile) {
    $record=Get-Content -Raw -LiteralPath $recordFile | ConvertFrom-Json
    $existing=Get-Process -Id $record.id -ErrorAction SilentlyContinue
    $running=$existing -and $existing.StartTime.ToUniversalTime().Ticks -eq $record.started -and $existing.Path -eq $record.executable
}
if(-not $running) {
    if(Get-NetTCPConnection -State Listen -LocalPort 4041 -ErrorAction SilentlyContinue) { throw 'Port 4041 is occupied by another process; it was not stopped.' }
    $arguments=@('http',"http://127.0.0.1:$publicPort",'--url',"https://$domain",'--config','.tools/ngrok/agent.yml','--inspect=false','--log','stdout','--log-format','json','--log-level','info')
    # A free agent uses normal network routing. Optional built-in proxy support
    # may require a different plan; do not inherit proxy environment options.
    $proxyBackup=@{}
    foreach($key in @('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY')){
        $proxyBackup[$key]=[Environment]::GetEnvironmentVariable($key)
        [Environment]::SetEnvironmentVariable($key,$null,'Process')
    }
    try {
        $process=Start-Process -FilePath $binary -ArgumentList $arguments -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $RuntimeDir 'ngrok.out.log') -RedirectStandardError (Join-Path $RuntimeDir 'ngrok.err.log')
    } finally {
        foreach($key in $proxyBackup.Keys){[Environment]::SetEnvironmentVariable($key,$proxyBackup[$key],'Process')}
    }
    Start-Sleep -Milliseconds 500
    $process.Refresh()
    if($process.HasExited){throw 'ngrok exited during startup. Check the account and local configuration; no current tunnel was stopped.'}
    Save-ProcessRecord -Process $process -Name 'ngrok'
}
$url="https://$domain"
$ready=$false
$deadline=[DateTime]::UtcNow.AddSeconds(60)
do {
    try {
        $result=Invoke-RestMethod -Uri "$url/api/health" -Headers @{'ngrok-skip-browser-warning'='1'} -TimeoutSec 8
        if($result.code -eq 'OK' -and $result.data.service -eq 'public'){$ready=$true;break}
    } catch { }
    if($process){$process.Refresh();if($process.HasExited){throw 'ngrok exited before its endpoint became ready. Current activity data was not changed.'}}
    Start-Sleep -Seconds 2
} while([DateTime]::UtcNow -lt $deadline)
if(-not $ready){throw 'The fixed ngrok endpoint has not passed the public health check. The old entry was not replaced.'}
if($Activate) {
    $current=Invoke-RestMethod -Uri "http://127.0.0.1:$adminPort/api/v1/admin/config" -TimeoutSec 8
    $stats=Invoke-RestMethod -Uri "http://127.0.0.1:$adminPort/api/v1/admin/dashboard" -TimeoutSec 8
    if($current.data.public_url -ne $url -and $stats.data.pending -gt 0){throw 'Pending opportunities exist on the old domain. Fixed endpoint is ready, but automatic entry switching was refused.'}
    $watchRecord=Join-Path $RuntimeDir 'watcher.json'
    if(Test-Path -LiteralPath $watchRecord){
        $record=Get-Content -Raw -LiteralPath $watchRecord | ConvertFrom-Json
        $watcher=Get-Process -Id $record.id -ErrorAction SilentlyContinue
        if($watcher -and $watcher.StartTime.ToUniversalTime().Ticks -eq $record.started -and $watcher.Path -eq $record.executable){Stop-Process -Id $watcher.Id}
    }
    & "$PSScriptRoot\configure-public.ps1" -PublicUrl $url
    $envFile=Join-Path $ProjectRoot '.env'
    $text=[IO.File]::ReadAllText($envFile)
    $text=[regex]::Replace($text,'(?m)^FREE_TUNNEL_PROVIDER=.*$','FREE_TUNNEL_PROVIDER=ngrok')
    [IO.File]::WriteAllText($envFile,$text,[Text.UTF8Encoding]::new($false))
    Write-Host 'Activated fixed-domain entry. Existing SSH connections were retained for transition.'
}
Write-Host "Fixed endpoint verified: $url"
