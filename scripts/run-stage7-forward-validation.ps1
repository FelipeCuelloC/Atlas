param(
    [string]$AsOf = (Get-Date).ToString('yyyy-MM-dd'),
    [string]$Watchlist = 'config\watchlist.json',
    [string]$Config = 'config\quant_baseline.json',
    [string]$Strategies = 'config\quant_strategies.json',
    [string]$Universe = 'config\quant_universe.json',
    [string]$Capacity = 'config\quant_capacity.json',
    [string]$Evidence = 'config\quant_evidence.json',
    [string]$ForwardValidation = 'config\quant_forward_validation.json',
    [string]$Runtime = '.atlas-runtime'
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'check-focus.ps1')
Assert-AtlasProjectFocus -Command 'research-ops'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Falta el entorno local. Ejecuta primero .\scripts\setup.ps1'
}

Push-Location $projectRoot
try {
    & $pythonPath -m atlas_finance --runtime $Runtime quant-run `
        --watchlist $Watchlist --config $Config --strategies $Strategies `
        --universe $Universe --capacity $Capacity --evidence $Evidence `
        --forward-validation $ForwardValidation --as-of $AsOf
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
