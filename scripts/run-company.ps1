param(
    [Parameter(Mandatory = $true)]
    [string]$Ticker,
    [switch]$Refresh,
    [switch]$Offline
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot 'check-focus.ps1')
Assert-AtlasProjectFocus -Command 'company'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root

if (-not (Test-Path -LiteralPath ".\.venv\Scripts\python.exe")) {
    throw "Falta el entorno local. Ejecuta primero .\scripts\setup.ps1"
}
if (-not $Offline -and -not $env:SEC_USER_AGENT) {
    throw "Define SEC_USER_AGENT con el nombre de la aplicación y un correo de contacto. Consulta README.md."
}

$commandArgs = @("-m", "atlas_finance", "company", $Ticker)
if ($Refresh) { $commandArgs += "--refresh" }
if ($Offline) { $commandArgs += "--offline" }
& .\.venv\Scripts\python.exe @commandArgs
