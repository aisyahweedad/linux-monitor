
$ErrorActionPreference = "Stop"

. "$PSScriptRoot\process_lifecycle.ps1"

Initialize-ProcessLifecycle

$child = Start-Process `
    -FilePath "$PSHOME\powershell.exe" `
    -ArgumentList '-NoProfile -Command "Start-Sleep -Seconds 300"' `
    -WindowStyle Hidden `
    -PassThru

$testInfo = @{
    SupervisorPID = $PID
    ChildPID = $child.Id
    Initialized = [LinuxMonitor.ProcessLifecycle]::IsInitialized()
}

$testInfo |
ConvertTo-Json |
Set-Content "$PSScriptRoot\lifecycle_test.json"

Start-Sleep -Seconds 300
