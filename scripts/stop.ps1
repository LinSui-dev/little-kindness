param([switch]$TunnelOnly)
. "$PSScriptRoot\common.ps1"
$names = if ($TunnelOnly) { @('validation', 'watcher', 'ngrok', 'tunnel', 'relay') } else { @('validation', 'watcher', 'ngrok', 'tunnel', 'relay', 'public', 'admin') }
foreach ($name in $names) {
    $recordFile = Join-Path $RuntimeDir "$name.json"
    if (-not (Test-Path -LiteralPath $recordFile)) { continue }
    $record = Get-Content -Raw -LiteralPath $recordFile | ConvertFrom-Json
    $process = Get-Process -Id $record.id -ErrorAction SilentlyContinue
    if ($process) {
        if ($process.StartTime.ToUniversalTime().Ticks -ne $record.started -or $process.Path -ne $record.executable) {
            throw "Process identity changed for $name; refusing to stop an unrelated process."
        }
        Stop-Process -Id $process.Id
        Write-Host "Stopped $name"
    }
    Remove-Item -LiteralPath $recordFile
}
