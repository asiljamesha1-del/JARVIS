$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $PSScriptRoot
$bootstrapPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
$buildEnvironment = Join-Path $PSScriptRoot '.venv'
$buildPython = Join-Path $buildEnvironment 'Scripts\python.exe'
$buildLock = Join-Path $PSScriptRoot 'requirements-build.lock'

if (-not (Test-Path -LiteralPath $bootstrapPython -PathType Leaf)) {
    throw 'Create the project Python 3.12 environment first (see README.md).'
}

$pythonInfo = & $bootstrapPython -c "import sys; print(sys.version_info.major, sys.version_info.minor, sys.maxsize > 2**32)"
if ($LASTEXITCODE -ne 0 -or $pythonInfo -ne '3 12 True') {
    throw "Packaging requires CPython 3.12 x64; found '$pythonInfo'."
}

if (-not (Test-Path -LiteralPath $buildPython -PathType Leaf)) {
    & $bootstrapPython -m venv $buildEnvironment
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not create the isolated packaging virtual environment.'
    }
}

& $buildPython -m pip install --disable-pip-version-check --no-deps `
    -r (Join-Path $PSScriptRoot 'requirements-core.lock') `
    -r (Join-Path $PSScriptRoot 'requirements-voice.lock')
if ($LASTEXITCODE -ne 0) {
    throw 'Could not install the pinned backend runtime dependency groups.'
}

if (Test-Path -LiteralPath $buildLock -PathType Leaf) {
    & $buildPython -m pip install --disable-pip-version-check --no-deps -r $buildLock
} else {
    & $buildPython -m pip install --disable-pip-version-check `
        -r (Join-Path $PSScriptRoot 'requirements-build.in')
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not install the pinned PyInstaller build dependency.'
    }
    & $buildPython -m pip freeze --all |
        Set-Content -LiteralPath $buildLock -Encoding ascii
}

if ($LASTEXITCODE -ne 0) {
    throw 'Could not provision the isolated packaging environment.'
}

& $buildPython -m pip check
if ($LASTEXITCODE -ne 0) {
    throw 'The isolated packaging environment has inconsistent dependencies.'
}
