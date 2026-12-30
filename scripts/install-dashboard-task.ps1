#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [string]$TaskName = "Allianz Dashboard Server",
    [string]$PythonwPath = "C:\Users\admin\AppData\Local\Python\pythoncore-3.14-64\pythonw.exe",
    [string]$ScriptPath = "D:\KERJAAN\ONGOING\happy-life\serve.py",
    [string]$WorkingDirectory = "D:\KERJAAN\ONGOING\happy-life",
    [switch]$StopExisting
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $PythonwPath)) {
    $resolved = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
    if ($resolved) {
        $PythonwPath = $resolved
    } else {
        throw "pythonw.exe not found. Pass -PythonwPath explicitly."
    }
}
if (-not (Test-Path -LiteralPath $ScriptPath)) {
    throw "serve.py not found: $ScriptPath"
}
if (-not (Test-Path -LiteralPath $WorkingDirectory)) {
    throw "Working directory not found: $WorkingDirectory"
}

if ($StopExisting) {
    $existingTask = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existingTask) {
        Write-Host "Stopping existing scheduled task '$TaskName'..."
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 1
    }

    Write-Host "Stopping existing serve.py processes..."
    Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" | ForEach-Object {
        if ($_.CommandLine -match "serve\.py") {
            Write-Host "  Stopping PID $($_.ProcessId): $($_.CommandLine)"
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        }
    }
    Start-Sleep -Seconds 1

    $listener = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($listener) {
        $owner = Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
        if ($owner -and $owner.ProcessName -in @("python", "pythonw")) {
            Write-Host "Stopping process on port 8000: PID $($owner.Id)"
            Stop-Process -Id $owner.Id -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 1
        }
    }
}

& icacls "$WorkingDirectory" /grant "SYSTEM:(OI)(CI)M" | Out-Null

$action = New-ScheduledTaskAction `
    -Execute $PythonwPath `
    -Argument "`"$ScriptPath`"" `
    -WorkingDirectory $WorkingDirectory

$trigger = New-ScheduledTaskTrigger -AtStartup

$principal = New-ScheduledTaskPrincipal `
    -UserId "SYSTEM" `
    -LogonType ServiceAccount `
    -RunLevel Highest

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew `
    -Hidden

Write-Host "Registering scheduled task '$TaskName'..."
Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Principal $principal `
    -Settings $settings `
    -Description "Runs the Allianz insurance dashboard server at startup." `
    -Force | Out-Null

Start-ScheduledTask -TaskName $TaskName
Start-Sleep -Seconds 2

$healthy = $false
for ($attempt = 0; $attempt -lt 10; $attempt++) {
    try {
        $response = Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" -UseBasicParsing -TimeoutSec 3
        if ($response.StatusCode -eq 200) {
            $healthy = $true
            Write-Host "Health check: $($response.Content)"
            break
        }
    } catch {
        Start-Sleep -Seconds 1
    }
}

Get-ScheduledTask -TaskName $TaskName | Format-Table TaskName, State -AutoSize
Get-ScheduledTaskInfo -TaskName $TaskName | Format-List LastRunTime, LastTaskResult, NextRunTime

if (-not $healthy) {
    Write-Warning "Server health check did not pass yet. Check Task Scheduler history and port 8000."
} else {
    Write-Host "Dashboard server is now configured to start at boot as SYSTEM."
}