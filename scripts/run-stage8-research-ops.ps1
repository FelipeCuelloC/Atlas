param(
    [string]$AsOf = (Get-Date).ToString('yyyy-MM-dd'),
    [string]$Runtime = '.atlas-runtime',
    [switch]$RefreshResearch,
    [switch]$OfflineResearch,
    [string]$OllamaModel = 'qwen3:4b',
    [ValidateSet('tiingo', 'alpha-vantage')]
    [string]$MarketProvider = 'tiingo'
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
    if ($RefreshResearch) {
        $daily = @(
            '-NoProfile', '-ExecutionPolicy', 'Bypass',
            '-File', (Join-Path $projectRoot 'scripts\run-daily.ps1'),
            '-AsOf', $AsOf,
            '-Runtime', $Runtime,
            '-OllamaModel', $OllamaModel,
            '-MarketProvider', $MarketProvider
        )
        if ($OfflineResearch) { $daily += '-Offline' }
        & powershell.exe @daily
        if ($LASTEXITCODE -ne 0) {
            throw "La actualización de investigación falló con código $LASTEXITCODE"
        }
    }

    & $pythonPath -m atlas_finance --runtime $Runtime research-ops --as-of $AsOf
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if ($AsOf -eq (Get-Date).ToString('yyyy-MM-dd')) {
        & $pythonPath -m atlas_finance --runtime $Runtime reference-run
        exit $LASTEXITCODE
    }
    exit 0
}
finally {
    Pop-Location
}
