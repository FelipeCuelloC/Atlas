param(
    [string]$Runtime = '.atlas-runtime',

    [string]$Config = 'config\world_intelligence.json',

    [string]$Model = 'qwen3:4b',

    [switch]$Offline,

    [switch]$DeterministicOnly
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'check-focus.ps1')
Assert-AtlasProjectFocus -Command 'world-run'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $projectRoot

if (-not (Test-Path -LiteralPath '.\.venv\Scripts\python.exe')) {
    throw 'Falta el entorno local. Ejecuta primero .\scripts\setup.ps1'
}

function Invoke-AtlasJson {
    param([string[]]$Arguments)

    $raw = & '.\.venv\Scripts\python.exe' -m atlas_finance @Arguments | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "Atlas terminó con código $LASTEXITCODE.`n$raw"
    }
    $payload = $raw | ConvertFrom-Json
    if ($payload.status -ne 'success') {
        throw $payload.error
    }
    return $payload
}

$worldArguments = @('--runtime', $Runtime, 'world-run', '--config', $Config)
if ($Offline) { $worldArguments += '--offline' }

Write-Host 'Construyendo el grafo temporal y la propagación de exposición...'
$world = Invoke-AtlasJson -Arguments $worldArguments

$agentArguments = @(
    '--runtime', $Runtime,
    'world-agents',
    '--world-run', [string]$world.run_id,
    '--model', $Model
)
if ($DeterministicOnly) { $agentArguments += '--deterministic-only' }

Write-Host 'Creando propuestas especializadas pendientes de revisión humana...'
$agents = Invoke-AtlasJson -Arguments $agentArguments

[pscustomobject]@{
    Status = 'completed'
    AtlasVersion = '0.19.0'
    WorldRun = $world.run_id
    WorldAudit = $world.summary.blocking_checks_passed
    Entities = $world.summary.counts.entities
    Relations = $world.summary.counts.relations
    Events = $world.summary.counts.events
    Exposures = $world.summary.counts.exposures
    AgentRun = $agents.run_id
    Proposals = $agents.summary.proposals
    ModelSuccesses = $agents.summary.model_successes
    HumanReviewRequired = $true
    InvestmentReady = $false
    OrdersSent = 0
    Report = $world.report
} | ConvertTo-Json -Depth 5
