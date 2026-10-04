param(
    [string]$AsOf = (Get-Date).ToString('yyyy-MM-dd'),
    [string]$Runtime = '.atlas-runtime',
    [string]$WorkRun = ''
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
    $arguments = @(
        '-m', 'atlas_finance', '--runtime', $Runtime,
        'research-draft-preflight', '--as-of', $AsOf,
        '--config', 'config\research_drafts.json'
    )
    if ($WorkRun) {
        $arguments += @('--work-run', $WorkRun)
    }
    & $pythonPath @arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
