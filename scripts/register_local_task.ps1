<#
    Registers the Windows scheduled task that runs the daily review locally.
    Run once from an ordinary PowerShell prompt:   .\scripts\register_local_task.ps1
    Optional run time:                             .\scripts\register_local_task.ps1 -Time "08:00"
    Remove later:  Unregister-ScheduledTask -TaskName "Games in Education Lit Review" -Confirm:$false
#>
param([string]$Time = "07:30")

$Root = Split-Path $PSScriptRoot -Parent
$Script = Join-Path $PSScriptRoot "run_daily_local.ps1"
$Action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Script`"" -WorkingDirectory $Root
$Trigger = New-ScheduledTaskTrigger -Daily -At $Time
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopOnIdleEnd -AllowStartIfOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 3)

Register-ScheduledTask -TaskName "Games in Education Lit Review" -Action $Action -Trigger $Trigger `
    -Settings $Settings -Description "Daily games-in-education literature review (local stand-in for GitHub Actions)" -Force | Out-Null
Write-Host "Registered 'Games in Education Lit Review' daily at $Time. It only runs while this PC is on (missed runs start when it next is)."
