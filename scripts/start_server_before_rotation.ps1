$ErrorActionPreference = "Continue"

$project = Join-Path $PSScriptRoot ".."

Set-Location $project -ErrorAction Stop

$python = Join-Path $project "venv\Scripts\python.exe"

$log = Join-Path $project "logs\server.log"

if (-not (Test-Path $python)) {
    exit 1
}

while ($true) {

    Add-Content $log "`nServer started: $(Get-Date)"

    & $python -u server.py >> $log 2>&1

    $exitCode = $LASTEXITCODE

    Add-Content $log "Server exited: $(Get-Date)"

    Add-Content $log "Exit code: $exitCode"

    Add-Content $log "Restarting server in 10 seconds..."

    Start-Sleep -Seconds 10
}