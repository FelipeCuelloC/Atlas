param(
    [string]$AsOf = (Get-Date -Format 'yyyy-MM-dd'),

    [string]$Watchlist = 'config\watchlist.json',

    [switch]$Refresh,

    [string]$Runtime = '.atlas-runtime'
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'check-focus.ps1')
Assert-AtlasProjectFocus -Command 'research-ops'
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

try {
    $watchlistPayload = Get-Content -Raw -LiteralPath $Watchlist | ConvertFrom-Json
}
catch {
    throw "No fue posible leer la lista piloto $Watchlist."
}
$tickers = @($watchlistPayload.tickers)
if ($tickers.Count -lt 1) {
    throw 'La lista piloto no contiene tickers.'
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

$marketResults = @()
foreach ($tickerValue in $tickers) {
    $ticker = [string]$tickerValue
    Write-Host "Descargando y validando $ticker..."
    $arguments = @(
        '--runtime', $Runtime, 'prices', $ticker,
        '--provider', 'tiingo'
    )
    if ($Refresh) { $arguments += '--refresh' }
    $market = Invoke-AtlasJson -Arguments $arguments
    $marketResults += [pscustomobject]@{
        Ticker = $market.symbol
        Rows = $market.summary.rows
        StartDate = $market.summary.start_date
        EndDate = $market.summary.end_date
        CorporateActions = $market.summary.corporate_actions_identified
    }
}

Write-Host 'Regenerando las investigaciones desde las fuentes verificadas...'
$daily = Invoke-AtlasJson -Arguments @(
    '--runtime', $Runtime, 'daily', '--watchlist', $Watchlist,
    '--as-of', $AsOf, '--offline'
)
Write-Host 'Actualizando el terminal local...'
$terminal = Invoke-AtlasJson -Arguments @(
    '--runtime', $Runtime, 'terminal', '--watchlist', $Watchlist
)
Write-Host 'Ejecutando la auditoría final de etapa 2...'
$audit = Invoke-AtlasJson -Arguments @(
    '--runtime', $Runtime, 'audit', '--watchlist', $Watchlist
)

[pscustomobject]@{
    Status = 'completed'
    Provider = 'Tiingo EOD Starter (free, internal use)'
    AsOf = $AsOf
    Markets = $marketResults
    ResearchRun = $daily.run_id
    Terminal = $terminal.terminal
    AuditStatus = $audit.audit_status
    AuditReport = $audit.report
    LiveTrading = $false
} | ConvertTo-Json -Depth 6
