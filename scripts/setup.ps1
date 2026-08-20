param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root

& $Python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.lock
& .\.venv\Scripts\python.exe -m atlas_finance doctor
$Runtime = if ($env:ATLAS_HOME) { $env:ATLAS_HOME } else { Join-Path $Root ".atlas-runtime" }
& .\.venv\Scripts\python.exe -m pytest --basetemp (Join-Path $Runtime "pytest")

Write-Host "Atlas quedó preparado. Ejecuta .\scripts\run-demo.ps1"
