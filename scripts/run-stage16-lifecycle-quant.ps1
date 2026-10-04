param(
    [string]$Runtime = '.atlas-runtime',

    [string]$LifecycleConfig = 'config\historical_universe_pilot.json',

    [switch]$RefreshDirectory,

    [switch]$RefreshVerifications,

    [switch]$RefreshPrices
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'check-focus.ps1')
Assert-AtlasProjectFocus -Command 'lifecycle-run'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $projectRoot

if (-not (Test-Path -LiteralPath '.\.venv\Scripts\python.exe')) {
    throw 'Falta el entorno local. Ejecuta primero .\scripts\setup.ps1'
}
. (Join-Path $PSScriptRoot 'local-secrets.ps1')
Import-AtlasLocalSecrets -Runtime $Runtime
if (-not $env:TIINGO_API_KEY) {
    throw 'Falta el token gratuito. Ejecuta .\scripts\set-tiingo-key.ps1 y vuelve a intentarlo.'
}

function Invoke-AtlasJson {
    param([string[]]$Arguments)

    $raw = & '.\.venv\Scripts\python.exe' -m atlas_finance @Arguments | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "Atlas terminó con código $LASTEXITCODE.`n$raw"
    }
    try {
        $payload = $raw | ConvertFrom-Json
    }
    catch {
        throw "Atlas devolvió una respuesta inesperada.`n$raw"
    }
    if ($payload.status -ne 'success') {
        throw $payload.error
    }
    return $payload
}

$lifecycleArguments = @(
    '--runtime', $Runtime,
    'lifecycle-run',
    '--config', $LifecycleConfig,
    '--optimization-template', 'config\quant_optimization.json'
)
if ($RefreshDirectory) { $lifecycleArguments += '--refresh-directory' }
if ($RefreshVerifications) { $lifecycleArguments += '--refresh-verifications' }
if ($RefreshPrices) { $lifecycleArguments += '--refresh-prices' }

Write-Host 'Verificando cohorte histórica, identidades y retornos terminales...'
$lifecycle = Invoke-AtlasJson -Arguments $lifecycleArguments
$asOf = [string]$lifecycle.summary.feed_as_of

Write-Host 'Ejecutando Quant Lab con universo temporal y salidas verificadas...'
$quant = Invoke-AtlasJson -Arguments @(
    '--runtime', $Runtime,
    'quant-run',
    '--watchlist', 'config\watchlist.json',
    '--config', 'config\quant_baseline.json',
    '--strategies', 'config\quant_strategies.json',
    '--universe', [string]$lifecycle.universe,
    '--capacity', 'config\quant_capacity.json',
    '--optimization', [string]$lifecycle.optimization,
    '--execution-impact', 'config\quant_execution_impact.json',
    '--exit-returns', [string]$lifecycle.exit_returns,
    '--evidence', 'config\quant_evidence.json',
    '--forward-validation', 'config\quant_forward_validation.json',
    '--as-of', $asOf
)

[pscustomobject]@{
    Status = 'completed'
    AtlasVersion = '0.16.0'
    LifecycleRun = $lifecycle.run_id
    LifecycleAudit = $lifecycle.summary.status
    ActiveSymbols = $lifecycle.summary.active_symbols
    EndedSymbols = $lifecycle.summary.delisted_symbols
    VerifiedExitReturns = $lifecycle.summary.verified_exit_returns
    QuantRun = $quant.run_id
    QuantAudit = $quant.summary.status
    ResearchReady = $quant.summary.research_ready
    InvestmentReady = $false
    OrdersCreated = 0
    Report = $quant.report
} | ConvertTo-Json -Depth 5
