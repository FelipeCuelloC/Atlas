param(
    [int]$Port = 8765,
    [string[]]$CorsOrigin = @(
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://localhost:3000"
    )
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$RuntimeRoot = Join-Path $ProjectRoot ".atlas-runtime"

if (-not (Test-Path -LiteralPath $PythonPath)) {
    throw "Atlas environment not found. Run scripts/setup.ps1 first."
}

$Arguments = @(
    "-m", "atlas_finance", "--runtime", $RuntimeRoot,
    "serve", "--host", "127.0.0.1", "--port", $Port
)
foreach ($Origin in $CorsOrigin) {
    $Arguments += @("--cors-origin", $Origin)
}

Push-Location $ProjectRoot
try {
    & $PythonPath @Arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
