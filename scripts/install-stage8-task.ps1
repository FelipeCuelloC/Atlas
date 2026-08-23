param(
    [string]$TaskName = 'Atlas Research Operations',
    [string]$At = '20:30',
    [switch]$RefreshResearch,
    [switch]$OfflineResearch,
    [ValidateSet('tiingo', 'alpha-vantage')]
    [string]$MarketProvider = 'tiingo'
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$runner = Join-Path $projectRoot 'scripts\run-stage8-research-ops.ps1'
$argument = "-NoProfile -ExecutionPolicy Bypass -File `"$runner`""
$argument += " -MarketProvider $MarketProvider"
if ($RefreshResearch) { $argument += ' -RefreshResearch' }
if ($OfflineResearch) { $argument += ' -OfflineResearch' }
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argument `
    -WorkingDirectory $projectRoot
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings `
    -Description 'Atlas health, alerts and forward research; never sends broker orders.' -Force
