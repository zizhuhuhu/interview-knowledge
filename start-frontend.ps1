$ErrorActionPreference = 'Stop'
$nodePath = Join-Path $PSScriptRoot '.runtime\node\node.exe'
$frontendDir = Join-Path $PSScriptRoot 'frontend'
if (-not (Test-Path -LiteralPath $nodePath)) { throw 'Project Node runtime is missing.' }
if (-not (Test-Path -LiteralPath (Join-Path $frontendDir 'node_modules\vite\bin\vite.js'))) {
    throw 'Run .\setup-frontend.ps1 first.'
}
Push-Location $frontendDir
try {
    & $nodePath 'node_modules\vite\bin\vite.js' --host 127.0.0.1 --port 5173 --strictPort
    if ($LASTEXITCODE -ne 0) { throw 'Frontend exited with an error' }
} finally {
    Pop-Location
}
