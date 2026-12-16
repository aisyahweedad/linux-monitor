$ErrorActionPreference = "Stop"

$project = Join-Path $PSScriptRoot ".."

Set-Location $project

$python = Join-Path $project "venv\Scripts\python.exe"

$log = Join-Path $project "logs\server.log"

Add-Content $log "`nServer started: $(Get-Date)"

& $python -u server.py >> $log 2>&1

exit $LASTEXITCODE