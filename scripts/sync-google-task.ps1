param(
    [string]$PythonPath = "C:\Users\admin\AppData\Local\Python\pythoncore-3.14-64\python.exe",
    [string]$BuildScript = "D:\KERJAAN\ONGOING\happy-life\build_dashboard.py",
    [string]$WorkingDirectory = "D:\KERJAAN\ONGOING\happy-life"
)

$ErrorActionPreference = "Continue"
$LogPath = Join-Path $WorkingDirectory "data\google-sync.log"

if (-not (Test-Path -LiteralPath $PythonPath)) {
    Add-Content -LiteralPath $LogPath -Value "=== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" -Encoding utf8
    Add-Content -LiteralPath $LogPath -Value "ERROR: Python not found at $PythonPath" -Encoding utf8
    exit 1
}
if (-not (Test-Path -LiteralPath $BuildScript)) {
    Add-Content -LiteralPath $LogPath -Value "=== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" -Encoding utf8
    Add-Content -LiteralPath $LogPath -Value "ERROR: Build script not found at $BuildScript" -Encoding utf8
    exit 1
}

if ((Test-Path -LiteralPath $LogPath) -and ((Get-Item -LiteralPath $LogPath).Length -gt 5MB)) {
    Move-Item -LiteralPath $LogPath -Destination "$LogPath.old" -Force
}

Add-Content -LiteralPath $LogPath -Value "=== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" -Encoding utf8
Set-Location -LiteralPath $WorkingDirectory
$Output = & $PythonPath $BuildScript --source google 2>&1
$Code = $LASTEXITCODE
$Output | Out-File -LiteralPath $LogPath -Append -Encoding utf8
Add-Content -LiteralPath $LogPath -Value "exit=$Code" -Encoding utf8
exit $Code