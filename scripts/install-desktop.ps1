param(
    [string]$Runtime = '',
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'Programs\Atlas'),
    [switch]$NoDesktopShortcut
)

# Installs the built bundle for the current user and points it at this installation's
# existing runtime. It never creates, moves or copies ledgers.
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$bundle = Join-Path $projectRoot 'dist\Atlas'
if (-not (Test-Path -LiteralPath (Join-Path $bundle 'Atlas.exe'))) {
    throw 'Falta dist\Atlas\Atlas.exe. Ejecuta primero .\scripts\build-desktop.ps1'
}
if (-not $Runtime) { $Runtime = Join-Path $projectRoot '.atlas-runtime' }
$runtimeRoot = (Resolve-Path -LiteralPath $Runtime).Path

if (Get-Process -Name 'Atlas' -ErrorAction SilentlyContinue) {
    throw 'Atlas está abierto. Ciérralo antes de instalar.'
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
$json = $pointer | ConvertTo-Json
[IO.File]::WriteAllText((Join-Path $pointerDir 'atlas-home.json'), $json)

$target = Join-Path $InstallDir 'Atlas.exe'
$shell = New-Object -ComObject WScript.Shell
$locations = @([Environment]::GetFolderPath('Programs'))
if (-not $NoDesktopShortcut) { $locations += [Environment]::GetFolderPath('Desktop') }
foreach ($location in $locations) {
    $shortcut = $shell.CreateShortcut((Join-Path $location 'Atlas.lnk'))
    $shortcut.TargetPath = $target
    $shortcut.WorkingDirectory = $InstallDir
    $shortcut.IconLocation = "$target,0"
    $shortcut.Description = 'Atlas: terminal local de investigación. Sin bróker ni órdenes.'
    $shortcut.Save()
}
Write-Output "Atlas instalado en $InstallDir"
Write-Output "Runtime: $runtimeRoot"
