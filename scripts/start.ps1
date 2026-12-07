. "$PSScriptRoot\common.ps1"
if (-not (Test-Path -LiteralPath $PythonPath)) { throw 'Run scripts/setup.ps1 first.' }
foreach ($name in @('user', 'admin')) {
    if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot "frontend\$name\dist\index.html"))) {
        throw 'Run scripts/build.ps1 before starting the services.'
    }
}
$publicPort = if ($env:PUBLIC_PORT) { [int]$env:PUBLIC_PORT } else { 8000 }
$adminPort = if ($env:ADMIN_PORT) { [int]$env:ADMIN_PORT } else { 8001 }
if ($publicPort -eq $adminPort) { throw 'Public and admin ports must differ.' }
foreach ($port in @($publicPort, $adminPort)) {
    if ($port -lt 1024 -or $port -gt 65535) { throw 'Choose a port between 1024 and 65535.' }
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { throw "Port $port is already in use." }
}
New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null
foreach ($name in @('public', 'admin')) {
    $recordFile = Join-Path $RuntimeDir "$name.json"
    if (Test-Path -LiteralPath $recordFile) {
        $record = Get-Content -Raw -LiteralPath $recordFile | ConvertFrom-Json
        $existing = Get-Process -Id $record.id -ErrorAction SilentlyContinue
        if ($existing -and $existing.StartTime.ToUniversalTime().Ticks -eq $record.started -and $existing.Path -eq $record.executable) {
            throw "The recorded $name process is still running. Stop it before starting another instance."
        }
    }
}
Push-Location $ProjectRoot
$launched = @()
try {
    # Apply migrations before creating the two shared-database processes.
    Invoke-Checked -Program $PythonPath -Arguments @('-m', 'backend.app.database')
    foreach ($service in @(@{name='public';port=$publicPort}, @{name='admin';port=$adminPort})) {
        $module = "backend.app.$($service.name)_main:app"
        $process = Start-Process -FilePath $PythonPath -ArgumentList @('-m','uvicorn',$module,'--host','127.0.0.1','--port',"$($service.port)",'--no-access-log') -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $RuntimeDir "$($service.name).out.log") -RedirectStandardError (Join-Path $RuntimeDir "$($service.name).err.log")
        $launched += $process
        Start-Sleep -Milliseconds 250
        $process.Refresh()
        if ($process.HasExited) { throw "$($service.name) exited during startup. See .runtime/$($service.name).err.log." }
        Save-ProcessRecord -Process $process -Name $service.name
    }
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    $servicesReady = $false
    do {
        $servicesReady = $true
        foreach ($service in @(@{name='public';port=$publicPort}, @{name='admin';port=$adminPort})) {
            try {
                $health = Invoke-RestMethod -Uri "http://127.0.0.1:$($service.port)/api/health" -TimeoutSec 2
                if ($health.code -ne 'OK' -or $health.data.service -ne $service.name) { $servicesReady = $false }
            } catch { $servicesReady = $false }
        }
        if ($servicesReady) { break }
        foreach ($process in $launched) {
            $process.Refresh()
            if ($process.HasExited) { throw 'A service exited before becoming ready. Inspect .runtime/*.err.log.' }
        }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $deadline)
    if (-not $servicesReady) { throw 'Service readiness timed out. Inspect .runtime/*.err.log.' }
    Write-Host "Services ready. User: http://127.0.0.1:$publicPort / Admin: http://127.0.0.1:$adminPort"
    Write-Host 'Both health endpoints responded. This startup check is not full acceptance testing.'
} catch {
    foreach ($process in $launched) {
        if (-not $process.HasExited) { Stop-Process -Id $process.Id }
    }
    throw
} finally { Pop-Location }
