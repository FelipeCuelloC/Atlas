param(
    [string]$AsOf = (Get-Date -Format 'yyyy-MM-dd'),

    [string]$Watchlist = 'config\watchlist.json',

    [string]$OllamaModel = 'qwen3:4b',

    [switch]$OllamaAll,

    [switch]$Offline,

    [switch]$AdjustedMarket,

    [ValidateSet('tiingo', 'alpha-vantage')]
    [string]$MarketProvider = 'tiingo',

    [string]$Runtime = '.atlas-runtime'
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'check-focus.ps1')
Assert-AtlasProjectFocus -Command 'daily'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
. (Join-Path $PSScriptRoot 'local-secrets.ps1')
$arguments = @(
    '--runtime', $Runtime, 'daily', '--watchlist', $Watchlist,
    '--as-of', $AsOf, '--ollama-model', $OllamaModel,
    '--market-provider', $MarketProvider
)
if ($Offline) { $arguments += '--offline' }
if ($AdjustedMarket -and $MarketProvider -eq 'alpha-vantage') {
    $arguments += '--adjusted-market'
}
if ($OllamaAll) { $arguments += '--ollama-all' }

Push-Location $projectRoot
try {
    Import-AtlasLocalSecrets -Runtime $Runtime
    & '.\.venv\Scripts\python.exe' -m atlas_finance @arguments
    # Without this the scheduled task reports success even when the run failed.
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
