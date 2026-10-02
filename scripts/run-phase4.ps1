param(
    [string]$AsOf = (Get-Date).ToString('yyyy-MM-dd'),
    [string]$Runtime = '.atlas-runtime',
    [string]$QuantRun = '',
    [switch]$ReadOnly
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Falta el entorno local. Ejecuta primero .\scripts\setup.ps1'
}

$arguments = @(
    '-m', 'atlas_finance', '--runtime', $Runtime,
    'phase4-run', '--as-of', $AsOf
)
if ($ReadOnly) {
    $arguments = @('-m', 'atlas_finance', '--runtime', $Runtime, 'phase4-status', '--as-of', $AsOf)
}
if ($QuantRun -and -not $ReadOnly) {
    $arguments += @('--quant-run', $QuantRun)
}

Push-Location $projectRoot
try {
    & $pythonPath @arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
