. "$PSScriptRoot\common.ps1"
$mode=if($env:FREE_TUNNEL_PROVIDER -eq 'ngrok'){'ngrok'}else{'localhostrun'}
$recordFile=Join-Path $RuntimeDir 'watcher.json'
if(Test-Path -LiteralPath $recordFile) {
    $record=Get-Content -Raw -LiteralPath $recordFile | ConvertFrom-Json
    $existing=Get-Process -Id $record.id -ErrorAction SilentlyContinue
    if($existing -and $existing.StartTime.ToUniversalTime().Ticks -eq $record.started -and $existing.Path -eq $record.executable) {
        $oldMode=if($record.PSObject.Properties.Name -contains 'mode'){$record.mode}else{'localhostrun'}
        if($oldMode -eq $mode){Write-Host 'Tunnel supervisor is already running.';return}
        Stop-Process -Id $existing.Id
    }
}
$watchScript=if($mode -eq 'ngrok'){'scripts/watch-ngrok.py'}else{'scripts/watch-tunnel.py'}
# Both supervisors use only the standard library. Launch the base interpreter
# directly to avoid leaving a venv launcher/child pair on Windows.
$watchPythonPath=(& $PythonPath -c 'import sys; print(sys._base_executable)').Trim()
$watcher=Start-Process -FilePath $watchPythonPath -ArgumentList @('-u',$watchScript) -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $RuntimeDir 'watcher.out.log') -RedirectStandardError (Join-Path $RuntimeDir 'watcher.err.log')
Start-Sleep -Milliseconds 300
$watcher.Refresh()
if($watcher.HasExited) { throw 'Tunnel monitor failed to start; inspect .runtime/watcher.err.log.' }
Save-ProcessRecord -Process $watcher -Name 'watcher'
$saved=Get-Content -Raw -LiteralPath $recordFile | ConvertFrom-Json
$saved | Add-Member -NotePropertyName mode -NotePropertyValue $mode
$saved | ConvertTo-Json | Set-Content -LiteralPath $recordFile -Encoding UTF8
Write-Host "Tunnel supervisor started in $mode mode."
