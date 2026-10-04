# Read-only preflight, before any source credentials or data-writing stage.
function Assert-AtlasProjectFocus {
    param([Parameter(Mandatory = $true)][string]$Command)
    $focusRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
    $focusPython = Join-Path $focusRoot '.venv\Scripts\python.exe'
    & $focusPython -m atlas_finance focus-check --command $Command
    if ($LASTEXITCODE -ne 0) {
        throw "Atlas bloqueó '$Command' por el foco activo. Consulta config/project_focus.json."
    }
}
