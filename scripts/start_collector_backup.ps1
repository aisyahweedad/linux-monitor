$ErrorActionPreference = "Stop"

$project = Join-Path $PSScriptRoot ".."

Set-Location $project

$python = Join-Path $project "venv\Scripts\python.exe"

$log = Join-Path $project "logs\collector.log"

Add-Content $log "`nCollector started: $(Get-Date)"

& $python -u collector.py >> $log 2>&1

exit $LASTEXITCODE