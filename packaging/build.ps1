$ErrorActionPreference = 'Stop'

$buildPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $buildPython -PathType Leaf)) {
    throw 'Run packaging\setup.ps1 before building the backend.'
}

& $buildPython -m PyInstaller --noconfirm --clean `
    --distpath (Join-Path $PSScriptRoot 'dist') `
    --workpath (Join-Path $PSScriptRoot 'build') `
    (Join-Path $PSScriptRoot 'jarvis_backend.spec')
if ($LASTEXITCODE -ne 0) {
    throw 'PyInstaller failed to build the one-folder backend.'
}

$backendExecutable = Join-Path $PSScriptRoot 'dist\backend\jarvis-backend.exe'
if (-not (Test-Path -LiteralPath $backendExecutable -PathType Leaf)) {
    throw 'The expected backend executable was not produced.'
}

Write-Output "Built one-folder backend: $backendExecutable"
