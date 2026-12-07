. "$PSScriptRoot\common.ps1"
foreach ($name in @('public', 'admin', 'tunnel', 'relay', 'ngrok', 'watcher', 'validation')) {
    $recordFile = Join-Path $RuntimeDir "$name.json"
    $state = 'not started'
    $processId = $null
    if (Test-Path -LiteralPath $recordFile) {
        $record = Get-Content -Raw -LiteralPath $recordFile | ConvertFrom-Json
        $process = Get-Process -Id $record.id -ErrorAction SilentlyContinue
        if (-not $process) { $state = 'stopped (record retained)' }
        elseif ($process.StartTime.ToUniversalTime().Ticks -eq $record.started -and $process.Path -eq $record.executable) {
            $state = 'running'
            $processId = $process.Id
        } else { $state = 'record no longer matches process identity' }
    }
    [PSCustomObject]@{ Service = $name; State = $state; ProcessId = $processId }
}
Write-Host 'Process status only; no HTTP, business, compatibility or concurrency tests are executed.'
