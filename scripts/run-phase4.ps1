param(
    [string]$AsOf = (Get-Date).ToString('yyyy-MM-dd'),
    [string]$Runtime = '.atlas-runtime',
    [string]$QuantRun = '',
    [switch]$ReadOnly
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'check-focus.ps1')
if (-not $ReadOnly) { Assert-AtlasProjectFocus -Command 'phase4-run' }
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
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if (-not $ReadOnly -and $AsOf -eq (Get-Date).ToString('yyyy-MM-dd')) {
        & $pythonPath -m atlas_finance --runtime $Runtime reference-run
        exit $LASTEXITCODE
    }
    exit 0
}
finally {
    Pop-Location
}
