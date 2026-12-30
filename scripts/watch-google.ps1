param(
    [int]$IntervalSeconds = 60,
    [string]$SheetId = "",
    [string]$Worksheet = "",
    [string]$Credentials = "",
    [string]$DateOrder = "dmy"
)

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "Google Sheets sync watcher started. Interval: $IntervalSeconds seconds."
Write-Host "Press Ctrl+C to stop."

while ($true) {
    $Started = Get-Date
    try {
        & "$PSScriptRoot\sync-google.ps1" `
            -SheetId $SheetId `
            -Worksheet $Worksheet `
            -Credentials $Credentials `
            -DateOrder $DateOrder
    } catch {
        Write-Host "Sync failed: $($_.Exception.Message)"
    }
    $Elapsed = ((Get-Date) - $Started).TotalSeconds
    $SleepSeconds = [Math]::Max(5, [Math]::Round($IntervalSeconds - $Elapsed))
    Start-Sleep -Seconds $SleepSeconds
}