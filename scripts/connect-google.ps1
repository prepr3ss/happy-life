param(
    [string]$SheetUrl = "",
    [string]$Worksheet = "Form Responses 1",
    [switch]$Build
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Credentials = Join-Path $Root "credentials\google-service-account.json"
if (-not (Test-Path -LiteralPath $Credentials)) {
    throw "Service account key not found: $Credentials"
}

if (-not $SheetUrl) {
    $SheetUrl = Read-Host "Paste the Google Sheet URL (or Sheet ID)"
}
if (-not $SheetUrl) {
    throw "A Google Sheet URL or ID is required."
}

$Config = [ordered]@{
    sheet_id = $SheetUrl.Trim()
    worksheet = $Worksheet
    credentials_file = "credentials/google-service-account.json"
}
$Json = $Config | ConvertTo-Json
$Utf8NoBom = New-Object System.Text.UTF8Encoding -ArgumentList $false
$ConfigPath = Join-Path $Root "config.google.json"
[System.IO.File]::WriteAllText($ConfigPath, $Json, $Utf8NoBom)

Write-Host "Wrote $ConfigPath"
Write-Host "Checking worksheets..."
python build_dashboard.py --source google --list-worksheets
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

if ($Build) {
    Write-Host "Building dashboard from Google Sheets..."
    python build_dashboard.py --source google
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "Worksheet list verified. Build with:"
Write-Host "  python build_dashboard.py --source google"
Write-Host "Or rerun this script with -Build."