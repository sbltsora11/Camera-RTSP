$ErrorActionPreference = 'Stop'
$project = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location -LiteralPath $project
& (Join-Path $project '.venv\Scripts\python.exe') -m camera_guard --config (Join-Path $project 'config\config.yaml')
exit $LASTEXITCODE
