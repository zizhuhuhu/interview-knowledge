param([switch]$Reload)
$ErrorActionPreference = 'Stop'
$backendDir = Join-Path $PSScriptRoot 'backend'
$pythonPath = Join-Path $backendDir '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Run .\setup-backend.ps1 first.'
}
Push-Location $backendDir
try {
    $serverArgs = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000')
    if ($Reload) { $serverArgs += @('--reload', '--reload-dir', 'app') }
    & $pythonPath @serverArgs
    if ($LASTEXITCODE -ne 0) { throw 'Backend exited with an error' }
} finally {
    Pop-Location
}
