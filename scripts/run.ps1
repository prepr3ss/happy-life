param(
    [string]$InputFile = "",
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$BuildArgs = @("build_dashboard.py")
if ($InputFile) { $BuildArgs += @("--input", $InputFile) }
python @BuildArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python serve.py --host $HostAddress --port $Port