. "$PSScriptRoot\common.ps1"
$folder=Join-Path $ProjectRoot '.tools\ngrok'
New-Item -ItemType Directory -Force -Path $folder | Out-Null
$binary=Join-Path $folder 'ngrok.exe'
if(-not(Test-Path -LiteralPath $binary)){
    $ProgressPreference='SilentlyContinue'
    $archive=Join-Path $folder 'ngrok.zip'
    Invoke-WebRequest -UseBasicParsing -Uri 'https://bin.ngrok.com/c/bNyj1mQVY4c/ngrok-v3-stable-windows-amd64.zip' -OutFile $archive -TimeoutSec 120
    Expand-Archive -LiteralPath $archive -DestinationPath $folder -Force
}
$signature=Get-AuthenticodeSignature -LiteralPath $binary
if($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'ngrok'){
    throw 'The official ngrok publisher signature could not be verified; the binary was not executed.'
}
$version=& $binary version
if($LASTEXITCODE -ne 0){throw 'ngrok version check failed.'}
@{version=$version;sha256=(Get-FileHash -LiteralPath $binary -Algorithm SHA256).Hash;signature='Valid';source='https://ngrok.com/download/windows'} |
    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $folder 'installation.json') -Encoding UTF8
Write-Host $version
Write-Host 'Installed locally and verified the official publisher signature. No subscription was created.'
