. "$PSScriptRoot\common.ps1"
foreach ($name in @('user', 'admin')) {
    Push-Location (Join-Path $ProjectRoot "frontend\$name")
    try {
        if (Test-Path -LiteralPath 'package-lock.json') {
            Invoke-Checked -Program 'npm.cmd' -Arguments @('ci', '--no-audit', '--no-fund')
        } else {
            Invoke-Checked -Program 'npm.cmd' -Arguments @('install', '--no-audit', '--no-fund')
        }
        Invoke-Checked -Program 'npm.cmd' -Arguments @('run', 'build')
    } finally { Pop-Location }
}
Write-Host 'Both frontends have been built. Next: scripts/start.ps1'
