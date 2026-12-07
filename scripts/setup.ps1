. "$PSScriptRoot\common.ps1"
Push-Location $ProjectRoot
try {
    if (-not (Test-Path -LiteralPath $PythonPath)) {
        if (Get-Command py -ErrorAction SilentlyContinue) {
            Invoke-Checked -Program 'py' -Arguments @('-3.12', '-m', 'venv', '.venv')
        } else {
            Invoke-Checked -Program 'python' -Arguments @('-m', 'venv', '.venv')
        }
    }
    $requirements = if (Test-Path -LiteralPath 'requirements-lock.txt') { 'requirements-lock.txt' } else { 'requirements.txt' }
    Invoke-Checked -Program $PythonPath -Arguments @('-m', 'pip', 'install', '-r', $requirements)
    Invoke-Checked -Program $PythonPath -Arguments @('-m', 'backend.app.database')
    Write-Host 'Python dependencies and database are ready. Next: scripts/build.ps1'
} finally { Pop-Location }
