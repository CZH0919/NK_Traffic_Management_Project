param([Parameter(Mandatory=$true)][Guid]$RestoreRun,[ValidateRange(1024,65535)][int]$Port = 8000)
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'start_local.ps1') -Port $Port -RestoreRun $RestoreRun
exit $LASTEXITCODE
