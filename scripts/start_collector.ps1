
$ErrorActionPreference = "Continue"

$project = Join-Path $PSScriptRoot ".."

Set-Location $project -ErrorAction Stop

$python = Join-Path $project "venv\Scripts\pythonw.exe"

$log = Join-Path $project "logs\collector.log"

$archive = Join-Path $project "logs\archive"

. "$PSScriptRoot\log_rotation.ps1"
. "$PSScriptRoot\process_lifecycle.ps1"

if (-not (Test-Path $python)) {
    exit 1
}

function Write-CollectorLog {

    param ([string]$Message)

    try {

        Invoke-LogRotation `
            -LogPath $log `
            -ArchivePath $archive `
            -MaxSize 10MB `
            -MaxArchives 5

    } catch {

        Add-Content -LiteralPath $log `
            -Value "Log rotation failed: $_"
    }

    Add-Content -LiteralPath $log -Value $Message
}

try {

    Initialize-ProcessLifecycle -ErrorAction Stop

    if (-not [LinuxMonitor.ProcessLifecycle]::IsInitialized()) {
        throw "Process lifecycle initialization failed."
    }

    Write-CollectorLog "Process lifecycle protection initialized."

} catch {

    Write-CollectorLog "Process lifecycle initialization failed: $_"

    exit 1
}

while ($true) {

    Write-CollectorLog "`nCollector started: $(Get-Date)"

    try {
        Invoke-LogRotation -LogPath $log -ArchivePath $archive -MaxSize 10MB -MaxArchives 5
    } catch {}

    $arg = "/c """"$python"" -u collector.py >> ""$log"" 2>&1"""
    $proc = Start-Process -FilePath "cmd.exe" -ArgumentList $arg -WorkingDirectory $project -WindowStyle Hidden -PassThru
    $proc.WaitForExit()
    $exitCode = $proc.ExitCode

    Write-CollectorLog "Collector exited: $(Get-Date)"

    Write-CollectorLog "Exit code: $exitCode"

    Write-CollectorLog "Restarting collector in 10 seconds..."

    Start-Sleep -Seconds 10
}
