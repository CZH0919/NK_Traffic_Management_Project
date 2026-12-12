[CmdletBinding(DefaultParameterSetName='Start')]
param(
    [ValidateRange(1024,65535)][int]$Port = 8000,
    [Parameter(Mandatory,ParameterSetName='Restore')][Guid]$RestoreRun,
    [Parameter(Mandatory,ParameterSetName='Stop')][switch]$Stop
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$localPython = Join-Path $projectRoot 'Traffic_Venv\Scripts\python.exe'
$projectPython = if ($env:VIRTUAL_ENV) {
    Join-Path $env:VIRTUAL_ENV 'Scripts\python.exe'
} elseif (Test-Path -LiteralPath $localPython -PathType Leaf) {
    $localPython
} else {
    (Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1).Source
}
if (-not $projectPython -or -not (Test-Path -LiteralPath $projectPython -PathType Leaf)) {
    throw 'Activate a Python 3.11 environment with the project dependencies installed.'
}
$launcherArgs = @('--port', $Port)
if ($Stop) {
    $launcherArgs += '--stop'
} elseif ($PSCmdlet.ParameterSetName -eq 'Restore') {
    $launcherArgs += @('--restore-run', $RestoreRun.ToString())
}
Push-Location -LiteralPath $projectRoot
try {
    & $projectPython scripts/run_local.py @launcherArgs
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
