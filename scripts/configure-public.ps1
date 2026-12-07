param([string]$PublicUrl='')
. "$PSScriptRoot\common.ps1"
$publicPort = if ($env:PUBLIC_PORT) { [int]$env:PUBLIC_PORT } else { 8000 }
$adminPort = if ($env:ADMIN_PORT) { [int]$env:ADMIN_PORT } else { 8001 }
if ($PublicUrl) { $url=$PublicUrl.Trim().TrimEnd('/') } else {
    $logFile = Join-Path $RuntimeDir 'tunnel.err.log'
    if (-not (Test-Path -LiteralPath $logFile)) { throw 'Start the tunnel first.' }
    $matchesFound = [regex]::Matches((Get-Content -Raw -LiteralPath $logFile), 'https://[a-z0-9-]+\.trycloudflare\.com')
    if ($matchesFound.Count -eq 0) { throw 'The tunnel has not received an HTTPS URL yet. Inspect .runtime/tunnel.err.log.' }
    $url = $matchesFound[$matchesFound.Count - 1].Value
}
if ($url -notmatch '^https://[a-zA-Z0-9.-]+(?::[0-9]+)?$') { throw 'PublicUrl must be an HTTPS root address.' }
$health=Invoke-RestMethod -Uri "$url/api/health" -Headers @{'ngrok-skip-browser-warning'='1'} -TimeoutSec 20
if ($health.code -ne 'OK' -or $health.data.service -ne 'public') { throw 'The public tunnel is not connected to the public application. Configuration was not changed.' }
$session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$base = "http://127.0.0.1:$adminPort/api/v1/admin"
$csrf = Invoke-RestMethod -Uri "$base/session" -WebSession $session -TimeoutSec 15
$body = @{ public_url = $url } | ConvertTo-Json -Compress
$null = Invoke-RestMethod -Uri "$base/config" -Method Patch -WebSession $session -Headers @{ 'X-CSRF-Token'=$csrf.data.csrfToken } -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body)) -TimeoutSec 20
Invoke-WebRequest -UseBasicParsing -Uri "$base/qrcode" -WebSession $session -OutFile (Join-Path $RuntimeDir 'activity-qr.png') -TimeoutSec 20 | Out-Null
$url | Set-Content -LiteralPath (Join-Path $RuntimeDir 'public-url.txt') -Encoding ascii
$html = @"
<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>祝福交换 · 当前入口</title><style>body{font-family:system-ui,sans-serif;background:#fff7e8;color:#57443c;text-align:center;padding:30px 20px;line-height:1.8}main{max-width:640px;margin:auto}img{width:300px;max-width:85%;display:block;margin:20px auto}a{color:#8e5d45;overflow-wrap:anywhere}.button{display:inline-block;background:#ae765c;color:white;border-radius:12px;padding:12px 24px;text-decoration:none;margin:12px}p{font-size:16px}</style><main><h1>把温柔，传给下一个人</h1><p>使用手机扫码进入，填写祝福并开启盲盒。</p><img src="activity-qr.png" alt="当前活动二维码"><p><a href="$url">$url</a></p><a class="button" href="http://127.0.0.1:$adminPort">打开本机管理后台</a><p>当前使用明确标注的占位祝福；正式活动前请替换。<br>保持电脑和代理联网、业务服务及隧道运行。重新创建隧道后需重新生成二维码。</p></main></html>
"@
$html | Set-Content -LiteralPath (Join-Path $RuntimeDir 'entry.html') -Encoding UTF8
Write-Host "Configured public URL: $url"
Write-Host "QR code: $(Join-Path $RuntimeDir 'activity-qr.png')"
Write-Host "Entry page: $(Join-Path $RuntimeDir 'entry.html')"
