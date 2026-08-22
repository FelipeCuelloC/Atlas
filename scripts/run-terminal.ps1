param(
    [string]$Watchlist = 'config\watchlist.json',

    [string]$Runtime = '.atlas-runtime'
)

$ErrorActionPreference = 'Stop'
$result = & '.\.venv\Scripts\python.exe' -m atlas_finance `
    --runtime $Runtime terminal --watchlist $Watchlist | ConvertFrom-Json
if ($result.status -ne 'success') { throw $result.error }
Start-Process -FilePath $result.terminal
