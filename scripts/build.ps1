param(
    [string]$InputFile = "",
    [string]$OutputFile = "dashboard.html",
    [int]$WarmMin = 0,
    [int]$HotMin = 0
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$CliArgs = @()
if ($InputFile) { $CliArgs += @("--input", $InputFile) }
if ($OutputFile) { $CliArgs += @("--output", $OutputFile) }
if ($WarmMin -gt 0) { $CliArgs += @("--warm-min", "$WarmMin") }
if ($HotMin -gt 0) { $CliArgs += @("--hot-min", "$HotMin") }

python build_dashboard.py @CliArgs