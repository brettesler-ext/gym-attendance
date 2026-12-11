# One-time setup for the gym login refresher.
#
#   powershell -ExecutionPolicy Bypass -File .\setup-cookie-refresh.ps1
#   powershell -ExecutionPolicy Bypass -File .\setup-cookie-refresh.ps1 -Uninstall
#
# Needs: Python 3 (py launcher), and setup-windows-trigger.ps1 already run (it
# stores the GitHub token). Keep refresh_cookie.py in the same folder as this script.
#
# Installs:
#   - Python packages: websocket-client, pynacl (for your Windows user only)
#   - %LOCALAPPDATA%\GymAttendance\refresh_cookie.py
#   - Desktop shortcut "Refresh gym login"
#   - Scheduled task "Gym login refresh check": every 15 min, if the repo has an open
#     "PB_COOKIE expired" issue, pops up the portal login window for you.

param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'
$Dir      = Join-Path $env:LOCALAPPDATA 'GymAttendance'
$TaskName = 'Gym login refresh check'
$Shortcut = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Refresh gym login.lnk'

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Remove-Item $Shortcut, (Join-Path $Dir 'refresh_cookie.py'), (Join-Path $Dir 'refresh_snooze.txt') -Force -ErrorAction SilentlyContinue
    Remove-Item (Join-Path $Dir 'browser-profile') -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "Removed the login refresher (the 15-minute trigger is untouched)." -ForegroundColor Green
    return
}

if (-not (Test-Path (Join-Path $Dir 'token.txt'))) {
    throw "No stored GitHub token - run setup-windows-trigger.ps1 first."
}
$src = Join-Path $PSScriptRoot 'refresh_cookie.py'
if (-not (Test-Path $src)) { throw "refresh_cookie.py must be in the same folder as this script." }

# 1. Python
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "Python not found. Install Python 3 from python.org (keep 'py launcher' ticked), then re-run."
}
$python  = (& py -3 -c "import sys; print(sys.executable)").Trim()
$pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
if (-not (Test-Path $pythonw)) { $pythonw = $python }
Write-Host "Using $python"

# 2. Packages (opens your installed Chrome/Edge as a normal window - no automation library)
Write-Host "Installing websocket-client and pynacl..."
& $python -m pip install --user --quiet --disable-pip-version-check --upgrade websocket-client pynacl
if ($LASTEXITCODE -ne 0) { throw "pip install failed." }

# 3. Script
New-Item -ItemType Directory -Force -Path $Dir | Out-Null
Copy-Item $src $Dir -Force
$script = Join-Path $Dir 'refresh_cookie.py'

# 4. Desktop shortcut for a manual refresh
$ws  = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut($Shortcut)
$lnk.TargetPath       = $pythonw
$lnk.Arguments        = "`"$script`""
$lnk.WorkingDirectory = $Dir
$lnk.Description      = 'Log in to ProjectBetter and update the gym tracker'
$lnk.Save()

# 5. Automatic check every 15 minutes
$action   = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$script`" --check" -WorkingDirectory $Dir
$trigger  = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 15)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
            -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Description 'Pops up the ProjectBetter login when the gym tracker session has expired' -Force | Out-Null

Write-Host ""
Write-Host "Done." -ForegroundColor Green
Write-Host " - Desktop shortcut: 'Refresh gym login' (run it now to reconnect)"
Write-Host " - '$TaskName' checks every 15 min and opens the login window when needed"
Write-Host " - Log: $Dir\refresh.log"
