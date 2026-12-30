#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [switch]$TokenBased,
    [switch]$RemoteConfig
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

if ($RemoteConfig -and -not $TokenBased) {
    throw "-RemoteConfig requires -TokenBased."
}

Write-Host "Installing the dashboard server startup task..."
& "$Root\scripts\install-dashboard-task.ps1" -StopExisting

Write-Host ""
if ($TokenBased) {
    Write-Host "Installing the Allianz token-based cloudflared service..."
    if ($RemoteConfig) {
        & "$Root\scripts\install-cloudflared-token-service.ps1" -RemoteConfig -StopForeground
    } else {
        & "$Root\scripts\install-cloudflared-token-service.ps1" -StopForeground
    }
} else {
    Write-Host "Installing the Allianz config-based cloudflared service..."
    & "$Root\scripts\install-cloudflared-service.ps1" -StopForeground
}

Write-Host ""
Write-Host "Installing the Google Sheets sync task..."
& "$Root\scripts\install-google-sync-task.ps1"

Write-Host ""
Write-Host "Auto-start setup complete."
Write-Host "The dashboard server and Allianz tunnel will start automatically after reboot."