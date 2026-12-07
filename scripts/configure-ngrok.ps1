param([string]$Domain='', [string]$ProxyUrl='')
. "$PSScriptRoot\common.ps1"
$binary=Join-Path $ProjectRoot '.tools\ngrok\ngrok.exe'
if (-not (Test-Path -LiteralPath $binary)) { throw 'Install the official ngrok agent first.' }
if (-not $Domain) { $Domain=Read-Host 'Paste the assigned FREE development domain from dashboard.ngrok.com/domains' }
$Domain=$Domain.Trim().ToLowerInvariant() -replace '^https://','' -replace '/$',''
if ($Domain -notmatch '^[a-z0-9-]+\.ngrok-free\.(app|dev)$') { throw 'Use the assigned free ngrok-free.app or ngrok-free.dev domain, not a paid/custom domain.' }
if ($ProxyUrl -and $ProxyUrl -notmatch '^(socks5|http)://(127\.0\.0\.1|localhost):[0-9]+$') { throw 'ProxyUrl must be an existing local proxy URL, or empty for direct access.' }
$secureToken=Read-Host 'Paste your ngrok Authtoken (hidden; do not send it in chat)' -AsSecureString
$pointer=[IntPtr]::Zero
try {
    $pointer=[Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
    $tokenValue=[Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer).Trim()
    if ($tokenValue.Length -lt 20 -or $tokenValue.Length -gt 512 -or $tokenValue -match '\s') { throw 'The token format is invalid. Copy the Authtoken only.' }
    $agent=[ordered]@{authtoken=$tokenValue; console_ui=$false; remote_management=$false; web_addr='127.0.0.1:4041'; log_level='info'; log_format='json'; inspect_db_size=0}
    if ($ProxyUrl) { $agent['proxy_url']=$ProxyUrl }
    $document=[ordered]@{version='3'; agent=$agent}
    $path=Join-Path $ProjectRoot '.tools\ngrok\agent.yml'
    [IO.File]::WriteAllText($path,($document | ConvertTo-Json -Depth 6),[Text.UTF8Encoding]::new($false))
    $acl=[Security.AccessControl.FileSecurity]::new()
    $acl.SetAccessRuleProtection($true,$false)
    foreach($sid in @([Security.Principal.WindowsIdentity]::GetCurrent().User.Value,'S-1-5-18','S-1-5-32-544')) {
        $identity=[Security.Principal.SecurityIdentifier]::new($sid)
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($identity,'FullControl','Allow'))
    }
    Set-Acl -LiteralPath $path -AclObject $acl
    $envPath=Join-Path $ProjectRoot '.env'
    $text=[IO.File]::ReadAllText($envPath)
    if ($text -match '(?m)^NGROK_DOMAIN=') { $text=[regex]::Replace($text,'(?m)^NGROK_DOMAIN=.*$',"NGROK_DOMAIN=$Domain") }
    else { $text+="`nNGROK_DOMAIN=$Domain`n" }
    [IO.File]::WriteAllText($envPath,$text,[Text.UTF8Encoding]::new($false))
    Write-Host 'Saved the token to a private, Git-ignored local agent configuration. The current tunnel provider was not changed.'
    Write-Host "Free domain: https://$Domain"
    Write-Host 'Tell Codex that local configuration is complete. Do not paste the token.'
} finally {
    if ($pointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
    $tokenValue=$null; $agent=$null; $document=$null
    if ($secureToken) { $secureToken.Dispose() }
}
