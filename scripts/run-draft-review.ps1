param(
    [Parameter(Mandatory = $true)]
    [string]$DraftRun,

    [Parameter(Mandatory = $true)]
    [string]$TaskId,

    [Parameter(Mandatory = $true)]
    [ValidateSet('useful', 'needs_revision', 'rejected')]
    [string]$Verdict,

    [Parameter(Mandatory = $true)]
    [ValidateSet('pass', 'fail', 'not_checked')]
    [string]$CitationCheck,

    [Parameter(Mandatory = $true)]
    [ValidateSet('pass', 'fail', 'not_checked')]
    [string]$RelevanceCheck,

    [Parameter(Mandatory = $true)]
    [ValidateSet('pass', 'fail', 'not_checked')]
    [string]$FactualCheck,

    [Parameter(Mandatory = $true)]
    [ValidateRange(0, 480)]
    [int]$MinutesSaved,

    [Parameter(Mandatory = $true)]
    [string]$Reviewer,

    [string]$Note = '',
    [string]$Runtime = '.atlas-runtime',
    [switch]$ConfirmHumanReview
)

$ErrorActionPreference = 'Stop'
if (-not $ConfirmHumanReview) {
    throw 'Confirma que una persona hizo la revisión usando -ConfirmHumanReview.'
}
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Falta el entorno local. Ejecuta primero .\scripts\setup.ps1'
}

Push-Location $projectRoot
try {
    & $pythonPath -m atlas_finance --runtime $Runtime draft-review `
        --draft-run $DraftRun `
        --task-id $TaskId `
        --verdict $Verdict `
        --citation-check $CitationCheck `
        --relevance-check $RelevanceCheck `
        --factual-check $FactualCheck `
        --minutes-saved $MinutesSaved `
        --reviewer $Reviewer `
        --note $Note `
        --confirm-human-review
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
