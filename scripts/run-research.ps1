param(
    [Parameter(Mandatory = $true)]
    [string]$Ticker,

    [string]$AsOf = (Get-Date -Format 'yyyy-MM-dd'),

    [switch]$Offline,

    [switch]$RefreshDocuments,

    [string]$Runtime = '.atlas-runtime'
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'check-focus.ps1')
Assert-AtlasProjectFocus -Command 'research'
$arguments = @('--runtime', $Runtime, 'research', $Ticker, '--as-of', $AsOf)
if ($Offline) { $arguments += '--offline' }
if ($RefreshDocuments) { $arguments += '--refresh-documents' }

& '.\.venv\Scripts\python.exe' -m atlas_finance @arguments
