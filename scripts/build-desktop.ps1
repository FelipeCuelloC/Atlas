param(
    [switch]$SkipFrontend,
    [switch]$FrontendOnly
)

# Builds the terminal (frontend\dist) and, unless -FrontendOnly, dist\Atlas\Atlas.exe.
# The default shortcut runs from source and only needs the frontend build.
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Falta el entorno local. Ejecuta primero .\scripts\setup.ps1'
}

Push-Location $projectRoot
try {
    $required = if ($FrontendOnly) { 'import webview' } else { 'import webview, PyInstaller' }
    & $pythonPath -c $required 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw 'Faltan dependencias de escritorio. Ejecuta: .\.venv\Scripts\python.exe -m pip install -e ".[desktop]"'
    }
    if (-not $SkipFrontend) {
        $pnpm = Get-Command pnpm -ErrorAction SilentlyContinue
        $fallback = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies'
        if (-not $pnpm -and (Test-Path -LiteralPath (Join-Path $fallback 'bin\fallback\pnpm.cmd'))) {
            $env:PATH = (Join-Path $fallback 'node\bin') + ';' + $env:PATH
            $pnpm = Join-Path $fallback 'bin\fallback\pnpm.cmd'
        }
        if (-not $pnpm) { throw 'No se encontró pnpm para construir el frontend.' }
        Push-Location (Join-Path $projectRoot 'frontend')
        try {
            & $pnpm run build
            if ($LASTEXITCODE -ne 0) { throw 'El build del frontend falló.' }
        }
        finally { Pop-Location }
    }
    if (-not (Test-Path -LiteralPath 'frontend\dist\index.html')) {
        throw 'Falta frontend\dist\index.html; construye el frontend primero.'
    }
    & $pythonPath 'packaging\make_icon.py'
    if ($FrontendOnly) {
        Write-Output (Join-Path $projectRoot 'frontend\dist\index.html')
        return
    }
    & $pythonPath -m PyInstaller 'packaging\atlas.spec' --noconfirm --clean `
        --distpath 'dist' --workpath 'build'
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller falló.' }
    Write-Output (Join-Path $projectRoot 'dist\Atlas\Atlas.exe')
}
finally {
    Pop-Location
}
