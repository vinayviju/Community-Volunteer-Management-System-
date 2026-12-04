$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot 'venv\Scripts\python.exe'
$logDirectory = Join-Path $projectRoot 'instance\logs'
$logFile = Join-Path $logDirectory 'expire-invitations.log'

New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
$startedAt = Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'
Add-Content -Path $logFile -Encoding UTF8 -Value "[$startedAt] Starting expire-invitations."

$exitCode = 0
Push-Location $projectRoot
try {
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw "Project virtual-environment Python not found: $python"
    }

    & $python -m flask --app app expire-invitations *>> $logFile
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        $failedAt = Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'
        Add-Content -Path $logFile -Encoding UTF8 -Value "[$failedAt] ERROR: expire-invitations exited with code $exitCode."
    }
}
catch {
    $exitCode = 1
    $failedAt = Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'
    Add-Content -Path $logFile -Encoding UTF8 -Value "[$failedAt] ERROR: $($_.Exception.Message)"
}
finally {
    Pop-Location
}

if ($exitCode -eq 0) {
    $completedAt = Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'
    Add-Content -Path $logFile -Encoding UTF8 -Value "[$completedAt] expire-invitations completed successfully."
}

exit $exitCode
