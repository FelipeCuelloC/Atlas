param(
    [string]$AsOf = (Get-Date).ToString('yyyy-MM-dd'),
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
    & $pythonPath -m atlas_finance --runtime $Runtime research-ops --as-of $AsOf `
        --shadow-portfolio config\shadow_portfolio.json `
        --decision-journal config\decision_journal.json `
        --work-queue config\research_work_queue.json `
        --research-drafts config\research_drafts.json
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
