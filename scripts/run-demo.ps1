$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root

if (-not (Test-Path -LiteralPath ".\.venv\Scripts\python.exe")) {
    throw "Falta el entorno local. Ejecuta primero .\scripts\setup.ps1"
}

& .\.venv\Scripts\python.exe -m atlas_finance demo
