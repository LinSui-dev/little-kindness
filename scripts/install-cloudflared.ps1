. "$PSScriptRoot\common.ps1"
$ProgressPreference = 'SilentlyContinue'
$architecture = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
if ($architecture -ne 'X64') { throw 'This installer currently supports Windows x64 only.' }
$installDir = Join-Path $ProjectRoot '.tools\cloudflared'
New-Item -ItemType Directory -Force -Path $installDir | Out-Null
$release = Invoke-RestMethod -Uri 'https://api.github.com/repos/cloudflare/cloudflared/releases/latest' -Headers @{ 'User-Agent' = 'blessing-box-setup' } -TimeoutSec 30
$asset = $release.assets | Where-Object { $_.name -eq 'cloudflared-windows-amd64.exe' } | Select-Object -First 1
if (-not $asset -or $asset.digest -notmatch '^sha256:([a-fA-F0-9]{64})$') { throw 'Official release or SHA-256 digest is unavailable; refusing an unverified download.' }
$expectedHash = $Matches[1].ToLowerInvariant()
$target = Join-Path $installDir 'cloudflared.exe'
if ((Test-Path -LiteralPath $target) -and (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant() -eq $expectedHash) {
    Write-Host "Already installed and verified: $($release.tag_name)"
    & $target --version
    exit $LASTEXITCODE
}
$temporary = Join-Path $installDir 'cloudflared.download'
Write-Host "Downloading official cloudflared $($release.tag_name) for Windows x64..."
Invoke-WebRequest -UseBasicParsing -Uri $asset.browser_download_url -OutFile $temporary -TimeoutSec 180
$actualHash = (Get-FileHash -LiteralPath $temporary -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualHash -ne $expectedHash) { throw 'Downloaded file SHA-256 does not match the official release.' }
Move-Item -LiteralPath $temporary -Destination $target -Force
@{ version=$release.tag_name; sha256=$actualHash; source=$asset.browser_download_url; installedAt=[DateTime]::UtcNow.ToString('o') } |
    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $installDir 'installation.json') -Encoding UTF8
& $target --version
if ($LASTEXITCODE -ne 0) { throw 'Installed cloudflared failed to report its version.' }
Write-Host "Installed locally: $target. No administrator account or global PATH modification required."
