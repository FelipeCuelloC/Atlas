param(
    [string]$Runtime = '',
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'Programs\Atlas'),
    [switch]$NoDesktopShortcut,
    [switch]$Frozen
)

# Creates the Atlas shortcuts for the current user. It never creates, moves or copies ledgers.
#
# Default: the shortcut opens the desktop shell with the project's own signed pythonw.exe, so
# the window always runs the current code and Smart App Control has nothing unsigned to block.
# -Frozen installs the PyInstaller bundle from dist\Atlas instead; Windows may refuse to run
# that unsigned executable.
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not $Runtime) { $Runtime = Join-Path $projectRoot '.atlas-runtime' }
$runtimeRoot = (Resolve-Path -LiteralPath $Runtime).Path
$icon = Join-Path $projectRoot 'packaging\atlas.ico'

if ($Frozen) {
    $bundle = Join-Path $projectRoot 'dist\Atlas'
    if (-not (Test-Path -LiteralPath (Join-Path $bundle 'Atlas.exe'))) {
        throw 'Falta dist\Atlas\Atlas.exe. Ejecuta primero .\scripts\build-desktop.ps1'
    }
    if (Get-Process -Name 'Atlas' -ErrorAction SilentlyContinue) {
        throw 'Atlas esta abierto. Cierralo antes de instalar.'
    }
    if (Test-Path -LiteralPath $InstallDir) {
        Remove-Item -LiteralPath $InstallDir -Recurse -Force -Confirm:$false
    }
    New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
    Copy-Item -Path (Join-Path $bundle '*') -Destination $InstallDir -Recurse

    $pointerDir = Join-Path $env:LOCALAPPDATA 'Atlas'
    New-Item -ItemType Directory -Force -Path $pointerDir | Out-Null
    $pointer = [ordered]@{
        runtime_root = $runtimeRoot
        config_root  = (Join-Path $projectRoot 'config')
        source_root  = $projectRoot
    }
    [IO.File]::WriteAllText((Join-Path $pointerDir 'atlas-home.json'), ($pointer | ConvertTo-Json))

    $target = Join-Path $InstallDir 'Atlas.exe'
    $arguments = ''
    $workingDirectory = $InstallDir
    $icon = "$target,0"
}
else {
    $target = Join-Path $projectRoot '.venv\Scripts\pythonw.exe'
    if (-not (Test-Path -LiteralPath $target)) {
        throw 'Falta el entorno local. Ejecuta primero .\scripts\setup.ps1'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $projectRoot 'frontend\dist\index.html'))) {
        throw 'Falta el build del terminal. Ejecuta primero .\scripts\build-desktop.ps1 -FrontendOnly'
    }
    $arguments = '-m atlas_finance.desktop.app'
    $workingDirectory = $projectRoot
}

$shell = New-Object -ComObject WScript.Shell
$locations = @([Environment]::GetFolderPath('Programs'))
if (-not $NoDesktopShortcut) { $locations += [Environment]::GetFolderPath('Desktop') }
foreach ($location in $locations) {
    $shortcut = $shell.CreateShortcut((Join-Path $location 'Atlas.lnk'))
    $shortcut.TargetPath = $target
    $shortcut.Arguments = $arguments
    $shortcut.WorkingDirectory = $workingDirectory
    $shortcut.IconLocation = $icon
    # ASCII only: Windows PowerShell 5.1 reads this file with the ANSI code page.
    $shortcut.Description = 'Atlas: terminal local. Sin broker ni ordenes.'
    $shortcut.Save()
}
Write-Output "Acceso directo de Atlas: $target $arguments"
Write-Output "Runtime: $runtimeRoot"
