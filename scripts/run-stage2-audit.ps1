param(
    [string]$Watchlist = 'config\watchlist.json',

    [string]$Runtime = '.atlas-runtime'
)

$ErrorActionPreference = 'Stop'
& '.\.venv\Scripts\python.exe' -m atlas_finance `
    --runtime $Runtime audit --watchlist $Watchlist
