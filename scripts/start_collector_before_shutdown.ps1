$ErrorActionPreference = "Continue"

$project = Join-Path $PSScriptRoot ".."

Set-Location $project -ErrorAction Stop

$python = Join-Path $project "venv\Scripts\python.exe"

$log = Join-Path $project "logs\collector.log"

$archive = Join-Path $project "logs\archive"

. "$PSScriptRoot\log_rotation.ps1"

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

while ($true) {

    Write-CollectorLog "`nCollector started: $(Get-Date)"

    & $python -u collector.py 2>&1 |
    ForEach-Object {
        Write-CollectorLog -Message "$_"
    }

    $exitCode = $LASTEXITCODE

    Write-CollectorLog "Collector exited: $(Get-Date)"

    Write-CollectorLog "Exit code: $exitCode"

    Write-CollectorLog "Restarting collector in 10 seconds..."

    Start-Sleep -Seconds 10
}