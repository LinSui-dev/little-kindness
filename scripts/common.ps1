Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonPath = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$RuntimeDir = Join-Path $ProjectRoot '.runtime'

function Import-ProjectEnvironment {
    $envFile = Join-Path $ProjectRoot '.env'
    if (Test-Path -LiteralPath $envFile) {
        foreach ($line in Get-Content -LiteralPath $envFile -Encoding UTF8) {
            if ($line -match '^\s*([A-Z][A-Z0-9_]*)\s*=(.*)$') {
                [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim().Trim('"').Trim("'"), 'Process')
            }
        }
    }
}
function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed: $Program (exit $LASTEXITCODE)" }
}
function Save-ProcessRecord {
    param($Process, [string]$Name)
    $Process.Refresh()
    @{ id = $Process.Id; started = $Process.StartTime.ToUniversalTime().Ticks; executable = $Process.Path } |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $RuntimeDir "$Name.json") -Encoding UTF8
}
Import-ProjectEnvironment
