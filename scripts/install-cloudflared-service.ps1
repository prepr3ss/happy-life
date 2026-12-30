#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [string]$ServiceName = "cloudflared-allianz",
    [string]$DisplayName = "cloudflared (allianz)",
    [string]$CloudflaredPath = "C:\Program Files (x86)\cloudflared\cloudflared.exe",
    [string]$ConfigPath = "$env:USERPROFILE\.cloudflared\config.yml",
    [string]$TunnelName = "allianz-dashboard",
    [switch]$StopForeground
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $CloudflaredPath)) {
    throw "cloudflared.exe not found: $CloudflaredPath"
}
if (-not (Test-Path -LiteralPath $ConfigPath)) {
    throw "Tunnel config not found: $ConfigPath"
}

$existing = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "Removing existing service '$ServiceName'..."
    if ($existing.Status -eq "Running") {
        Stop-Service -Name $ServiceName -Force
    }
    & sc.exe delete $ServiceName | Out-Null
    Start-Sleep -Seconds 2
}

$binaryPath = "`"$CloudflaredPath`" tunnel --config `"$ConfigPath`" run $TunnelName"
Write-Host "Creating Windows service '$ServiceName'..."
Write-Host "  Binary: $binaryPath"

New-Service `
    -Name $ServiceName `
    -BinaryPathName $binaryPath `
    -DisplayName $DisplayName `
    -Description "Cloudflare Tunnel for the Allianz insurance dashboard" `
    -StartupType Automatic

& sc.exe config $ServiceName obj= LocalSystem start= auto | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Could not configure the service account."
}

& sc.exe failure $ServiceName reset= 86400 actions= restart/5000/restart/10000/restart/30000 | Out-Null

Write-Host "Starting service..."
Start-Service -Name $ServiceName
Start-Sleep -Seconds 2

if ($StopForeground) {
    Write-Host "Stopping manual allianz tunnel processes..."
    Get-CimInstance Win32_Process -Filter "Name='cloudflared.exe'" | ForEach-Object {
        if ($_.CommandLine -match "allianz-dashboard") {
            $parent = Get-Process -Id $_.ParentProcessId -ErrorAction SilentlyContinue
            if (-not ($parent -and $parent.ProcessName -in @("services", "svchost"))) {
                Write-Host "  Stopping PID $($_.ProcessId)"
                Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
            }
        }
    }
}

$service = Get-Service -Name $ServiceName
Write-Host ""
Write-Host "Service status:"
$service | Format-Table Name, DisplayName, Status, StartType -AutoSize

if ($service.Status -ne "Running") {
    Write-Warning "Service is not running. Check: sc.exe qc $ServiceName"
    Write-Warning "Manual test: `"$CloudflaredPath`" tunnel --config `"$ConfigPath`" run $TunnelName"
} else {
    Write-Host "Allianz tunnel is now running as an auto-start Windows service."
    Write-Host "Verify connectors: cloudflared tunnel --config `"$ConfigPath`" info $TunnelName"
}