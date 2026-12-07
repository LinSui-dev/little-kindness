param([Parameter(Mandatory=$true)][ValidateSet('public','admin')][string]$Service)
. "$PSScriptRoot\common.ps1"
$recordFile=Join-Path $RuntimeDir "$Service.json"
if(Test-Path -LiteralPath $recordFile){
    $record=Get-Content -Raw -LiteralPath $recordFile | ConvertFrom-Json
    $existing=Get-Process -Id $record.id -ErrorAction SilentlyContinue
    if($existing -and $existing.StartTime.ToUniversalTime().Ticks -eq $record.started -and $existing.Path -eq $record.executable){return}
}
$port=if($Service -eq 'public'){if($env:PUBLIC_PORT){[int]$env:PUBLIC_PORT}else{8000}}else{if($env:ADMIN_PORT){[int]$env:ADMIN_PORT}else{8001}}
if(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue){throw "Port $port is occupied. No existing process was stopped."}
$process=Start-Process -FilePath $PythonPath -ArgumentList @('-m','uvicorn',"backend.app.$($Service)_main:app",'--host','127.0.0.1','--port',"$port",'--no-access-log') -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $RuntimeDir "$Service.out.log") -RedirectStandardError (Join-Path $RuntimeDir "$Service.err.log")
Start-Sleep -Milliseconds 300
$process.Refresh()
if($process.HasExited){throw "The $Service process exited; no database reset was performed."}
Save-ProcessRecord -Process $process -Name $Service
Write-Host "Restarted owned $Service service."
