$ErrorActionPreference = 'Stop'
$nodeDir = Join-Path $PSScriptRoot '.runtime\node'
if (-not (Test-Path -LiteralPath (Join-Path $nodeDir 'node.exe'))) { throw 'Project Node runtime is missing.' }
$previousPath = $env:Path
$previousCache = $env:npm_config_cache
$env:Path = $nodeDir + ';' + $env:Path
$env:npm_config_cache = Join-Path $PSScriptRoot '.cache\npm'
Push-Location (Join-Path $PSScriptRoot 'frontend')
try {
    & (Join-Path $nodeDir 'npm.cmd') ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed' }
} finally {
    Pop-Location
    $env:Path = $previousPath
    $env:npm_config_cache = $previousCache
}
