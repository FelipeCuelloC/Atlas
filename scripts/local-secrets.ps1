function Import-AtlasLocalSecrets {
    param(
        [string]$Runtime = '.atlas-runtime'
    )

    if ($PSVersionTable.Platform -and $PSVersionTable.Platform -ne 'Win32NT') {
        return
    }

    $secrets = @(
        @{ Variable = 'TIINGO_API_KEY'; File = 'tiingo.dpapi' },
        @{ Variable = 'ALPHA_VANTAGE_API_KEY'; File = 'alpha-vantage.dpapi' }
    )
    foreach ($secretSpec in $secrets) {
        if (Test-Path "Env:$($secretSpec.Variable)") { continue }
        $encryptedPath = Join-Path $Runtime "secrets\$($secretSpec.File)"
        if (-not (Test-Path -LiteralPath $encryptedPath)) { continue }
        $encryptedText = (Get-Content -Raw -LiteralPath $encryptedPath).Trim()
        if ($encryptedText -notmatch '^[0-9a-fA-F]+$') {
            throw "El secreto cifrado tiene un formato inválido: $encryptedPath"
        }
        $secure = $encryptedText | ConvertTo-SecureString
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        try {
            Set-Item -Path "Env:$($secretSpec.Variable)" `
                -Value ([Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer))
        }
        finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
        }
    }
}
