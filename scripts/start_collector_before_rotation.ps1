$ErrorActionPreference = "Continue"

$project = Join-Path $PSScriptRoot ".."

Set-Location $project -ErrorAction Stop

$python = Join-Path $project "venv\Scripts\python.exe"

$log = Join-Path $project "logs\collector.log"

if (-not (Test-Path $python)) {
    exit 1
}

while ($true) {

    Add-Content $log "`nCollector started: $(Get-Date)"

    & $python -u collector.py >> $log 2>&1

    $exitCode = $LASTEXITCODE

    Add-Content $log "Collector exited: $(Get-Date)"

    Add-Content $log "Exit code: $exitCode"

    Add-Content $log "Restarting collector in 10 seconds..."

    Start-Sleep -Seconds 10
}