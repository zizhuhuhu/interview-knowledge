$ErrorActionPreference = 'Stop'
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot '.cache\uv'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $PSScriptRoot '.runtime\python'
Push-Location (Join-Path $PSScriptRoot 'backend')
try {
    uv python install 3.12 --no-bin --no-registry
    if ($LASTEXITCODE -ne 0) { throw 'Python installation failed' }
    uv sync --locked --python 3.12 --managed-python
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
} finally {
    Pop-Location
}
