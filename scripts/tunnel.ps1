param(
    [string]$TunnelName = "allianz-dashboard"
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
    throw "cloudflared is not installed or not on PATH."
}

cloudflared tunnel run $TunnelName