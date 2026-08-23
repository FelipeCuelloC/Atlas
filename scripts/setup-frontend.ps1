$ErrorActionPreference = "Stop"

$repositoryRoot = Split-Path -Parent $PSScriptRoot
$frontendRoot = Join-Path $repositoryRoot "frontend"
$codexPnpm = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\bin\fallback\pnpm.cmd"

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
    throw "No hay un gestor de paquetes disponible. Instala Node.js LTS y vuelve a ejecutar este script."
}

Push-Location $frontendRoot
try {
    & $packageManager install
}
finally {
    Pop-Location
}
