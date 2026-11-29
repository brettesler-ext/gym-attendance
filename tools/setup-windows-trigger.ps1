# Sets up a Windows scheduled task that triggers the "Collect gym attendance"
# GitHub Actions workflow every 15 minutes while you're logged in.
#
# Run once in PowerShell (no admin needed):
#   powershell -ExecutionPolicy Bypass -File .\setup-windows-trigger.ps1
#
# You'll be asked for a GitHub fine-grained personal access token with access to
# ONLY brettesler-ext/gym-attendance and the permission "Actions: Read and write".
# The token is stored encrypted for your Windows user (DPAPI), never in plain text.
#
# To remove everything later:
#   powershell -ExecutionPolicy Bypass -File .\setup-windows-trigger.ps1 -Uninstall

param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'
$TaskName = 'Gym attendance trigger'
$Dir      = Join-Path $env:LOCALAPPDATA 'GymAttendance'
$Repo     = 'brettesler-ext/gym-attendance'
$Workflow = 'collect.yml'

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Remove-Item $Dir -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "Removed scheduled task and stored token." -ForegroundColor Green
    return
}

New-Item -ItemType Directory -Force -Path $Dir | Out-Null

# 1. Store the token, encrypted for this Windows user
$secure = Read-Host -AsSecureString "Paste your GitHub fine-grained token (input hidden)"
$secure | ConvertFrom-SecureString | Set-Content -Path (Join-Path $Dir 'token.txt')

# 2. The script the scheduled task runs
$trigger = @"
`$ErrorActionPreference = 'Stop'
`$log   = Join-Path '$Dir' 'trigger.log'
try {
    `$token = [System.Net.NetworkCredential]::new('', (Get-Content '$Dir\token.txt' | ConvertTo-SecureString)).Password
    Invoke-RestMethod -Method Post ``
        -Uri 'https://api.github.com/repos/$Repo/actions/workflows/$Workflow/dispatches' ``
        -Headers @{ Authorization = "Bearer `$token"; Accept = 'application/vnd.github+json'; 'X-GitHub-Api-Version' = '2022-11-28' } ``
        -Body '{"ref":"main"}' -ContentType 'application/json' | Out-Null
    "`$(Get-Date -Format s)  triggered" | Add-Content `$log
} catch {
    "`$(Get-Date -Format s)  FAILED: `$(`$_.Exception.Message)" | Add-Content `$log
}
# keep the log short
`$lines = Get-Content `$log -ErrorAction SilentlyContinue
if (`$lines.Count -gt 500) { `$lines | Select-Object -Last 200 | Set-Content `$log }
"@
$triggerPath = Join-Path $Dir 'trigger.ps1'
Set-Content -Path $triggerPath -Value $trigger -Encoding UTF8

# 3. Test it once now
Write-Host "Testing the trigger..."
& powershell -NoProfile -ExecutionPolicy Bypass -File $triggerPath
$last = Get-Content (Join-Path $Dir 'trigger.log') -Tail 1
Write-Host "  $last"
if ($last -match 'FAILED') { throw "Trigger failed - check the token has 'Actions: Read and write' on $Repo." }

# 4. Scheduled task: every 15 minutes, hidden window, catches up after sleep
$psArgs = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$triggerPath`""
$conhost = Join-Path $env:WINDIR 'System32\conhost.exe'
if (Test-Path $conhost) {
    $action = New-ScheduledTaskAction -Execute $conhost -Argument "--headless powershell.exe $psArgs"
} else {
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $psArgs
}
$start   = (Get-Date).Date.AddHours((Get-Date).Hour).AddMinutes(15 * [math]::Ceiling((Get-Date).Minute / 15))
$trig    = New-ScheduledTaskTrigger -Once -At $start -RepetitionInterval (New-TimeSpan -Minutes 15)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
            -ExecutionTimeLimit (New-TimeSpan -Minutes 2)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trig -Settings $settings `
    -Description "Triggers the $Repo GitHub workflow every 15 minutes" -Force | Out-Null

Write-Host ""
Write-Host "Done. '$TaskName' will run every 15 minutes starting $($start.ToString('h:mm tt'))." -ForegroundColor Green
Write-Host "Log: $Dir\trigger.log"
