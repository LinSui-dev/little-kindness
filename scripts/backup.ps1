. "$PSScriptRoot\common.ps1"
Push-Location $ProjectRoot
try {
    Invoke-Checked -Program $PythonPath -Arguments @('-c', 'from backend.app.database import backup; print(backup())')
} finally { Pop-Location }
