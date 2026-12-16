
$ErrorActionPreference = "Stop"

$project = Join-Path $PSScriptRoot ".."

Set-Location $project

$python = Join-Path $project "venv\Scripts\python.exe"

$log = Join-Path $project "logs\backup.log"

$archive = Join-Path $project "logs\archive"

. "$PSScriptRoot\log_rotation.ps1"

function Write-BackupLog {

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

    Write-BackupLog "`n========================================"

    Write-BackupLog "Backup started: $(Get-Date)"

    if (-not (Test-Path $python)) {
        throw "Python executable not found."
    }

    $ErrorActionPreference = "Continue"

    & $python -u backup_database.py 2>&1 |
    ForEach-Object {
        Write-BackupLog -Message "$_"
    }

    $exitCode = $LASTEXITCODE

    $ErrorActionPreference = "Stop"

    Write-BackupLog "Backup finished: $(Get-Date)"

    Write-BackupLog "Exit code: $exitCode"

    if ($exitCode -eq 0) {

        Write-BackupLog "Scheduled backup: SUCCESSFUL"

    } else {

        Write-BackupLog "Scheduled backup: FAILED"
    }

    Write-BackupLog "========================================"

    exit $exitCode

} catch {

    Write-BackupLog "Backup execution error: $_"

    exit 1
}
