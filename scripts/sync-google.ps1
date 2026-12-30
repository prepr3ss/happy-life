param(
    [string]$SheetId = "",
    [string]$Worksheet = "",
    [string]$Credentials = "",
    [string]$DateOrder = "dmy",
    [string]$OutputFile = "dashboard.html"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$CliArgs = @("build_dashboard.py", "--source", "google", "--date-order", $DateOrder, "--output", $OutputFile)
if ($SheetId) { $CliArgs += @("--sheet-id", $SheetId) }
if ($Worksheet) { $CliArgs += @("--worksheet", $Worksheet) }
if ($Credentials) { $CliArgs += @("--google-credentials", $Credentials) }

python @CliArgs
exit $LASTEXITCODE