param(
    [Parameter(Mandatory = $true)]
    [string]$Ticker,

    [string]$AsOf = (Get-Date -Format 'yyyy-MM-dd'),

    [string]$Runtime = '.atlas-runtime'
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'check-focus.ps1')
Assert-AtlasProjectFocus -Command 'financials'

& '.\.venv\Scripts\python.exe' -m atlas_finance.cli `
    --runtime $Runtime `
    financials $Ticker `
    --as-of $AsOf
