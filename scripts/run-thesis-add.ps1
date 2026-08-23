param(
    [Parameter(Mandatory = $true)]
    [string]$Ticker,

    [Parameter(Mandatory = $true)]
    [string]$Statement,

    [Parameter(Mandatory = $true)]
    [string]$Metric,

    [Parameter(Mandatory = $true)]
    [ValidateSet('>', '>=', '<', '<=')]
    [string]$Operator,

    [Parameter(Mandatory = $true)]
    [double]$Threshold,

    [Parameter(Mandatory = $true)]
    [string]$Deadline,

    [string]$AsOf = (Get-Date -Format 'yyyy-MM-dd'),

    [Nullable[double]]$Confidence = $null,

    [string]$Runtime = '.atlas-runtime'
)

$ErrorActionPreference = 'Stop'
$arguments = @('-m', 'atlas_finance', '--runtime', $Runtime, 'thesis-add', $Ticker,
    '--statement', $Statement, '--metric', $Metric, '--operator', $Operator,
    '--threshold', $Threshold, '--deadline', $Deadline, '--as-of', $AsOf)
if ($null -ne $Confidence) {
    $arguments += @('--confidence', $Confidence)
}
& '.\.venv\Scripts\python.exe' @arguments
