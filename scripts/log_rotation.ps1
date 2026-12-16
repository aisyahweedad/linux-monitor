function Invoke-LogRotation {

    param (
        [Parameter(Mandatory = $true)]
        [string]$LogPath,

        [Parameter(Mandatory = $true)]
        [string]$ArchivePath,

        [long]$MaxSize = 10MB,

        [int]$MaxArchives = 5
    )

    if (-not (Test-Path -LiteralPath $LogPath)) {
        return
    }

    $logFile = Get-Item -LiteralPath $LogPath

    if ($logFile.Length -lt $MaxSize) {
        return
    }

    New-Item -ItemType Directory `
        -Path $ArchivePath -Force | Out-Null

    $baseName = $logFile.BaseName

    $timestamp = Get-Date -Format "yyyyMMdd_HHmmss_fff"

    $archiveName = "${baseName}_${timestamp}.log"

    $destination = Join-Path $ArchivePath $archiveName

    Move-Item -LiteralPath $LogPath `
        -Destination $destination -ErrorAction Stop

    New-Item -ItemType File `
        -Path $LogPath -ErrorAction Stop | Out-Null

    Get-ChildItem -LiteralPath $ArchivePath `
        -Filter "${baseName}_*.log" -File |
        Sort-Object Name -Descending |
        Select-Object -Skip $MaxArchives |
        Remove-Item -ErrorAction Stop
}