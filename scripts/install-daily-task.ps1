param(
    [string]$TaskName = 'Atlas Daily Research',

    [string]$At = '18:30',

    [switch]$Offline,

    [switch]$AdjustedMarket,

    [ValidateSet('tiingo', 'alpha-vantage')]
    [string]$MarketProvider = 'tiingo',

    [switch]$OllamaAll
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$dailyScript = Join-Path $projectRoot 'scripts\run-daily.ps1'
$argument = "-NoProfile -ExecutionPolicy Bypass -File `"$dailyScript`""
$argument += " -MarketProvider $MarketProvider"
if ($Offline) { $argument += ' -Offline' }
if ($AdjustedMarket -and $MarketProvider -eq 'alpha-vantage') {
    $argument += ' -AdjustedMarket'
}
if ($OllamaAll) { $argument += ' -OllamaAll' }

$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argument `
    -WorkingDirectory $projectRoot
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Description 'Atlas daily local research; never sends broker orders.' `
    -Force
