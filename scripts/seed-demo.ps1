param([switch]$ConfirmDemoOnly)
. "$PSScriptRoot\common.ps1"
if (-not $ConfirmDemoOnly) { throw 'This creates explicitly labeled placeholder blessings. Use -ConfirmDemoOnly only for local development.' }
Push-Location $ProjectRoot
try { Invoke-Checked -Program $PythonPath -Arguments @('-m','backend.app.seed_demo') }
finally { Pop-Location }
