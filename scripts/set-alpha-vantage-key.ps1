param(
    [string]$Runtime = '.atlas-runtime'
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $projectRoot
$secretDirectory = Join-Path $Runtime 'secrets'
$secretPath = Join-Path $secretDirectory 'alpha-vantage.dpapi'
$secureKey = Read-Host 'Pega tu clave de Alpha Vantage; no se mostrará' -AsSecureString
if ($secureKey.Length -lt 1) {
    throw 'La clave no puede estar vacía.'
}
New-Item -ItemType Directory -Path $secretDirectory -Force | Out-Null
$secureKey | ConvertFrom-SecureString | Set-Content -LiteralPath $secretPath -Encoding UTF8 -NoNewline

[pscustomobject]@{
    Status = 'configured'
    Provider = 'Alpha Vantage'
    Storage = 'Windows DPAPI encrypted, current user only'
    Path = (Resolve-Path -LiteralPath $secretPath).Path
    SecretPrinted = $false
} | ConvertTo-Json
