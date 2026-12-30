#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [string]$ServiceName = "cloudflared-allianz",
    [string]$DisplayName = "cloudflared (allianz)",
    [string]$CloudflaredPath = "C:\Program Files (x86)\cloudflared\cloudflared.exe",
    [string]$ConfigPath = "$env:USERPROFILE\.cloudflared\config.yml",
    [string]$OriginCert = "$env:USERPROFILE\.cloudflared\cert.pem",
    [string]$TunnelName = "allianz-dashboard",
    [string]$Token = "",
    [switch]$RemoteConfig,
    [switch]$StopForeground
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $CloudflaredPath)) {
    throw "cloudflared.exe not found: $CloudflaredPath"
}
if (-not $RemoteConfig -and -not (Test-Path -LiteralPath $ConfigPath)) {
    throw "Tunnel config not found: $ConfigPath"
}

if (-not $Token) {
    if (-not (Test-Path -LiteralPath $OriginCert)) {
        throw "Origin certificate not found: $OriginCert. Pass -Token explicitly."
    }
    $Token = (& cmd.exe /c "`"$CloudflaredPath`" tunnel --origincert `"$OriginCert`" token $TunnelName 2>nul" | Select-Object -Last 1)
    if ($Token) {
        $Token = $Token.Trim()
    }
}
if (-not $Token) {
    throw "Could not obtain a tunnel token. Pass -Token explicitly or run cloudflared tunnel login."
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

if ($RemoteConfig) {
    $binaryPath = "`"$CloudflaredPath`" tunnel run --token `"$Token`""
    $mode = "token only (remote ingress from Cloudflare dashboard)"
} else {
    $binaryPath = "`"$CloudflaredPath`" tunnel --config `"$ConfigPath`" run --token `"$Token`""
    $mode = "token authentication + local config ingress"
}

Write-Host "Creating token-based Windows service '$ServiceName'..."
Write-Host "Mode: $mode"
Write-Host "The token is stored in the Windows service configuration and is not printed."

New-Service `
    -Name $ServiceName `
    -BinaryPathName $binaryPath `
    -DisplayName $DisplayName `
    -Description "Cloudflare Tunnel for the Allianz insurance dashboard (token-based)" `
    -StartupType Automatic

& sc.exe config $ServiceName obj= LocalSystem start= auto | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Could not configure the service account."
}

& sc.exe failure $ServiceName reset= 86400 actions= restart/5000/restart/10000/restart/30000 | Out-Null

Write-Host "Starting service..."
Start-Service -Name $ServiceName
Start-Sleep -Seconds 2

$legacyName = "-StopForeground"
if ($ServiceName -ne $legacyName) {
    $legacy = Get-Service -Name $legacyName -ErrorAction SilentlyContinue
    if ($legacy) {
        Write-Host "Removing legacy misnamed service '$legacyName'..."
        if ($legacy.Status -eq "Running") {
            Stop-Service -Name $legacyName -Force -ErrorAction SilentlyContinue
        }
        & sc.exe delete $legacyName | Out-Null
    }
}

if ($StopForeground) {
    Write-Host "Stopping manual allianz tunnel processes..."
    Get-CimInstance Win32_Process -Filter "Name='cloudflared.exe'" | ForEach-Object {
        if ($_.CommandLine -match "tunnel run allianz-dashboard") {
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
$service | Format-Table Name, DisplayName, Status, StartType -AutoSize

if ($service.Status -ne "Running") {
    Write-Warning "Service is not running. Check the Windows Event Log and run the service command manually."
} else {
    Write-Host "Allianz tunnel is now running as an auto-start token-based service."
    if ($RemoteConfig) {
        Write-Host "Remote config mode: ensure Cloudflare Zero Trust has the public hostname"
        Write-Host "  il.prepress.my.id -> http://127.0.0.1:8000"
    } else {
        Write-Host "Ingress hostname comes from: $ConfigPath"
    }
    Write-Host "Verify connectors: cloudflared tunnel info $TunnelName"
}