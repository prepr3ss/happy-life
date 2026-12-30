#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [string]$TaskName = "Allianz Google Sync",
    [string]$PowerShellPath = "C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
    [string]$WrapperPath = "D:\KERJAAN\ONGOING\happy-life\scripts\sync-google-task.ps1",
    [string]$WorkingDirectory = "D:\KERJAAN\ONGOING\happy-life",
    [int]$IntervalMinutes = 2
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $PowerShellPath)) {
    throw "PowerShell not found: $PowerShellPath"
}
if (-not (Test-Path -LiteralPath $WrapperPath)) {
    throw "Sync wrapper not found: $WrapperPath"
}
if (-not (Test-Path -LiteralPath $WorkingDirectory)) {
    throw "Working directory not found: $WorkingDirectory"
}

& icacls "$WorkingDirectory" /grant "SYSTEM:(OI)(CI)M" | Out-Null

$action = New-ScheduledTaskAction `
    -Execute $PowerShellPath `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$WrapperPath`"" `
    -WorkingDirectory $WorkingDirectory

$startupTrigger = New-ScheduledTaskTrigger -AtStartup
$repeatTrigger = New-ScheduledTaskTrigger `
    -Once `
    -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

$principal = New-ScheduledTaskPrincipal `
    -UserId "SYSTEM" `
    -LogonType ServiceAccount `
    -RunLevel Highest

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 2 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15) `
    -MultipleInstances IgnoreNew

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
}

Write-Host "Registering scheduled task '$TaskName' every $IntervalMinutes minute(s)..."
Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger @($startupTrigger, $repeatTrigger) `
    -Principal $principal `
    -Settings $settings `
    -Description "Syncs Google Form responses into the Allianz dashboard." `
    -Force `
    -ErrorAction Stop | Out-Null

if (-not (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)) {
    throw "Task registration failed: $TaskName"
}

Start-ScheduledTask -TaskName $TaskName -ErrorAction Stop
Start-Sleep -Seconds 4

Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop | Format-Table TaskName, State -AutoSize
Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction Stop | Format-List LastRunTime, LastTaskResult, NextRunTime

$dataPath = Join-Path $WorkingDirectory "data\dashboard_data.json"
if (Test-Path -LiteralPath $dataPath) {
    $data = Get-Content -LiteralPath $dataPath -Raw | ConvertFrom-Json
    Write-Host "Dashboard data: generated_at=$($data.generated_at) total=$($data.summary.total_responses) latest=$($data.summary.date_max)"
}
Write-Host "Sync log: $(Join-Path $WorkingDirectory 'data\google-sync.log')"