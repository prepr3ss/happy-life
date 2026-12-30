param(
    [string]$Hostname = "",
    [string]$TunnelName = "allianz-dashboard",
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
    throw "cloudflared is not installed or not on PATH."
}

if (-not $Hostname) {
    $Hostname = Read-Host "Hostname to expose (for example leads.yourdomain.com)"
}
if (-not $Hostname) {
    throw "A hostname is required."
}
$Hostname = ($Hostname -replace '^https?://', '' -replace '/.*$', '').Trim()

Write-Host ""
Write-Host "Step 1/4: cloudflared login"
Write-Host "A browser will open. Select the Cloudflare zone for your domain."
cloudflared tunnel login

Write-Host ""
Write-Host "Step 2/4: create tunnel"
try {
    cloudflared tunnel create $TunnelName
} catch {
    Write-Host "Tunnel create reported an error. It may already exist; continuing."
}

$tunnels = cloudflared tunnel list --output json | ConvertFrom-Json
$tunnel = $tunnels | Where-Object { $_.name -eq $TunnelName } | Select-Object -First 1
if (-not $tunnel) {
    throw "Tunnel '$TunnelName' was not found after create. Run 'cloudflared tunnel list'."
}
$Uuid = $tunnel.id
$Credentials = Join-Path $env:USERPROFILE ".cloudflared\$Uuid.json"
if (-not (Test-Path -LiteralPath $Credentials)) {
    throw "Tunnel credentials were not found at $Credentials."
}

Write-Host ""
Write-Host "Step 3/4: route DNS"
try {
    cloudflared tunnel route dns $TunnelName $Hostname
} catch {
    Write-Host "DNS route reported an error. It may already exist; continuing."
}

Write-Host ""
Write-Host "Step 4/4: write cloudflared config"
$ConfigPath = Join-Path $env:USERPROFILE ".cloudflared\config.yml"
if (Test-Path -LiteralPath $ConfigPath) {
    $Backup = "$ConfigPath.backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
    Copy-Item -LiteralPath $ConfigPath -Destination $Backup
    Write-Host "Backed up existing config to $Backup"
}

$CredentialsForYaml = $Credentials -replace "\\", "/"
$Yaml = @"
tunnel: $Uuid
credentials-file: $CredentialsForYaml

ingress:
  - hostname: $Hostname
    service: http://127.0.0.1:$Port
  - service: http_status:404

warp-routing:
  enabled: false
"@

$Utf8NoBom = New-Object System.Text.UTF8Encoding -ArgumentList $false
[System.IO.File]::WriteAllText($ConfigPath, $Yaml, $Utf8NoBom)

Write-Host ""
Write-Host "Tunnel configured."
Write-Host "  Tunnel:    $TunnelName"
Write-Host "  UUID:      $Uuid"
Write-Host "  Hostname:  $Hostname"
Write-Host "  Config:    $ConfigPath"
Write-Host ""
Write-Host "Start the local dashboard first:"
Write-Host "  python serve.py"
Write-Host "Then run the tunnel:"
Write-Host "  cloudflared tunnel run $TunnelName"
Write-Host ""
Write-Host "Required before sharing: configure Cloudflare Access for $Hostname in Zero Trust."