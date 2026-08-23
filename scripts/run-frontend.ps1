$ErrorActionPreference = "Stop"

$repositoryRoot = Split-Path -Parent $PSScriptRoot
$frontendRoot = Join-Path $repositoryRoot "frontend"
$codexPnpm = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\bin\fallback\pnpm.cmd"

if (-not (Test-Path (Join-Path $frontendRoot "node_modules"))) {
    throw "Faltan dependencias. Ejecuta primero .\scripts\setup-frontend.ps1"
}

$packageManager = if (Get-Command pnpm -ErrorAction SilentlyContinue) {
    "pnpm"
}
elseif (Get-Command npm -ErrorAction SilentlyContinue) {
    "npm"
}
elseif (Test-Path -LiteralPath $codexPnpm) {
    $codexPnpm
}
else {
    throw "No hay un gestor de paquetes disponible. Instala Node.js LTS y vuelve a intentarlo."
}

Push-Location $frontendRoot
try {
    & $packageManager run dev
}
finally {
    Pop-Location
}
