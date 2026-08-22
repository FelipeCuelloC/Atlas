param(
    [Parameter(Mandatory = $true)]
    [string]$Ticker,
    [switch]$Refresh,
    [switch]$Offline,
    [switch]$Adjusted,
    [ValidateSet('tiingo', 'alpha-vantage')]
    [string]$Provider = 'tiingo',
    [string]$Runtime = '.atlas-runtime'
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root

if (-not (Test-Path -LiteralPath ".\.venv\Scripts\python.exe")) {
    throw "Falta el entorno local. Ejecuta primero .\scripts\setup.ps1"
}
. (Join-Path $PSScriptRoot 'local-secrets.ps1')
Import-AtlasLocalSecrets -Runtime $Runtime
if (-not $Offline -and $Provider -eq 'tiingo' -and -not $env:TIINGO_API_KEY) {
    throw "Configura gratis Tiingo con .\scripts\set-tiingo-key.ps1 o usa -Offline."
}
if (-not $Offline -and $Provider -eq 'alpha-vantage' -and -not $env:ALPHA_VANTAGE_API_KEY) {
    throw "Define ALPHA_VANTAGE_API_KEY o usa -Offline si existe caché."
}

$commandArgs = @(
    "-m", "atlas_finance", "--runtime", $Runtime, "prices", $Ticker,
    "--provider", $Provider
)
if ($Refresh) { $commandArgs += "--refresh" }
if ($Offline) { $commandArgs += "--offline" }
if ($Adjusted -and $Provider -eq 'alpha-vantage') { $commandArgs += "--adjusted" }
& .\.venv\Scripts\python.exe @commandArgs
