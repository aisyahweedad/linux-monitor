$ErrorActionPreference = "Continue"

$project = Join-Path $PSScriptRoot ".."

Set-Location $project -ErrorAction Stop

$python = Join-Path $project "venv\Scripts\python.exe"

$log = Join-Path $project "logs\server.log"

$archive = Join-Path $project "logs\archive"

. "$PSScriptRoot\log_rotation.ps1"

if (-not (Test-Path $python)) {
    exit 1
}

function Write-ServerLog {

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

    Write-ServerLog "`nServer started: $(Get-Date)"

    & $python -u server.py 2>&1 |
    ForEach-Object {
        Write-ServerLog -Message "$_"
    }

    $exitCode = $LASTEXITCODE

    Write-ServerLog "Server exited: $(Get-Date)"

    Write-ServerLog "Exit code: $exitCode"

    Write-ServerLog "Restarting server in 10 seconds..."

    Start-Sleep -Seconds 10
}