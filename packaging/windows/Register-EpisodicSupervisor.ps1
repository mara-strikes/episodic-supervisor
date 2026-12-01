# Registers the episodic supervisor as a native Windows scheduled task.
# Native process only: no Podman Machine, no WSL. The supervisor is
# plain orchestration, so it runs directly under the system Python.
#
# Usage (elevated PowerShell):
#   .\Register-EpisodicSupervisor.ps1 -InstallDir C:\Tools\episodic-supervisor
#
# Provider keys: set GROQ_API_KEY / OPENROUTER_API_KEY in the task's
# environment via your secure storage flow. Do not put key values in
# this script or in the task XML.
param(
    [string]$InstallDir = "C:\Tools\episodic-supervisor",
    [string]$Python = "python",
    [int]$IntervalMinutes = 30
)

$ErrorActionPreference = "Stop"

$arguments = "-m supervisor.run --config `"$InstallDir\config.json`" --queue `"$InstallDir\queue.json`" --state `"$InstallDir\state.json`""
$action = New-ScheduledTaskAction -Execute $Python -Argument $arguments -WorkingDirectory $InstallDir
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)

# -StartWhenAvailable gives the missed-tick behaviour: one catch-up
# run when the machine wakes, not a replay of every missed interval.
Register-ScheduledTask -TaskName "EpisodicSupervisor" -Action $action `
    -Trigger $trigger -Settings $settings `
    -Description "One episodic supervisor pass per interval; exits after each run." -Force
