param(
    [string]$AsOf = (Get-Date).ToString("yyyy-MM-dd"),
    [string]$Watchlist = "config/watchlist.json",
    [string]$Config = "config/quant_baseline.json"
)
. (Join-Path $PSScriptRoot 'check-focus.ps1')
Assert-AtlasProjectFocus -Command 'research-ops'

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$RuntimeRoot = Join-Path $ProjectRoot ".atlas-runtime"

if (-not (Test-Path -LiteralPath $PythonPath)) {
    throw "Atlas environment not found. Run scripts/setup.ps1 first."
}

Push-Location $ProjectRoot
try {
    & $PythonPath -m atlas_finance --runtime $RuntimeRoot quant-run `
        --watchlist $Watchlist --config $Config --as-of $AsOf
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
