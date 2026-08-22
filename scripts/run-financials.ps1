param(
    [Parameter(Mandatory = $true)]
    [string]$Ticker,

    [string]$AsOf = (Get-Date -Format 'yyyy-MM-dd'),

    [string]$Runtime = '.atlas-runtime'
)

$ErrorActionPreference = 'Stop'

& '.\.venv\Scripts\python.exe' -m atlas_finance.cli `
    --runtime $Runtime `
    financials $Ticker `
    --as-of $AsOf
