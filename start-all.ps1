#requires -Version 7.0
<#
  一键启动：数据库容器 → 后端 API → 前端开发服务器。

  可以重复执行：已经在监听的端口不会被再次启动，只会报告状态。
  用法：在项目根目录执行 .\start-all.ps1
#>
[CmdletBinding()]
param(
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$backendDir = Join-Path $root 'backend'
$frontendDir = Join-Path $root 'frontend'
$python = Join-Path $backendDir '.venv\Scripts\python.exe'
$node = Join-Path $root '.runtime\node\node.exe'

function Test-Port([int]$Port) {
    $client = [System.Net.Sockets.TcpClient]::new()
    try {
        return $client.ConnectAsync('127.0.0.1', $Port).Wait(800)
    }
    catch { return $false }
    finally { $client.Close() }
}

function Wait-Port([int]$Port, [int]$TimeoutSeconds = 60) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Port $Port) { return $true }
        Start-Sleep -Milliseconds 700
    }
    return $false
}

function Resolve-Docker {
    $command = Get-Command docker -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    $fallback = 'C:\Users\hp\AppData\Local\Programs\DockerDesktop\resources\bin\docker.exe'
    if (Test-Path -LiteralPath $fallback) { return $fallback }
    return $null
}

Write-Host '[1/4] Docker 引擎' -ForegroundColor Cyan
$docker = Resolve-Docker
if (-not $docker) { throw '未找到 docker 命令，请确认已安装 Docker Desktop。' }

& $docker info --format '{{.ServerVersion}}' *> $null
if ($LASTEXITCODE -ne 0) {
    $desktop = 'C:\Users\hp\AppData\Local\Programs\DockerDesktop\Docker Desktop.exe'
    if (-not (Test-Path -LiteralPath $desktop)) { throw '未找到 Docker Desktop，无法启动引擎。' }
    Write-Host '      引擎未运行，正在启动 Docker Desktop…'
    Start-Process -FilePath $desktop | Out-Null
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 3
        & $docker info --format '{{.ServerVersion}}' *> $null
        if ($LASTEXITCODE -eq 0) { break }
    }
    if ($LASTEXITCODE -ne 0) { throw 'Docker 引擎在 180 秒内没有就绪。' }
}
Write-Host "      引擎就绪" -ForegroundColor DarkGray

Write-Host '[2/4] 数据库容器' -ForegroundColor Cyan
Push-Location $root
try {
    & $docker compose up -d --wait --wait-timeout 240
    if ($LASTEXITCODE -ne 0) { throw '数据库容器启动失败，请查看 docker compose logs。' }
}
finally { Pop-Location }
if (-not (Test-Port 3307)) { throw 'MySQL 3307 未监听。' }
if (-not (Test-Port 19000)) { throw "MinIO 19000 is not listening." }
if (-not (Test-Port 7687)) { throw 'Neo4j 7687 未监听。' }
Write-Host '      MySQL / Neo4j 均健康' -ForegroundColor DarkGray

Write-Host '[3/4] 后端 API' -ForegroundColor Cyan
if ((Test-Port 8000) -and -not $Force) {
    Write-Host '      已在运行，跳过' -ForegroundColor DarkGray
}
else {
    if (-not (Test-Path -LiteralPath $python)) { throw '缺少 backend\.venv，请先运行 .\setup-backend.ps1。' }
    Start-Process -FilePath $python `
        -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000', '--reload', '--reload-dir', 'app') `
        -WorkingDirectory $backendDir -WindowStyle Hidden
    if (-not (Wait-Port 8000 60)) { throw '后端在 60 秒内没有监听 8000。' }
    Write-Host '      已启动' -ForegroundColor DarkGray
}

Write-Host '[4/4] 前端开发服务器' -ForegroundColor Cyan
if ((Test-Port 5173) -and -not $Force) {
    Write-Host '      已在运行，跳过' -ForegroundColor DarkGray
}
else {
    if (-not (Test-Path -LiteralPath (Join-Path $frontendDir 'node_modules\vite\bin\vite.js'))) {
        throw '缺少 frontend\node_modules，请先运行 .\setup-frontend.ps1。'
    }
    Start-Process -FilePath $node `
        -ArgumentList @('node_modules\vite\bin\vite.js', '--host', '127.0.0.1', '--port', '5173', '--strictPort') `
        -WorkingDirectory $frontendDir -WindowStyle Hidden
    if (-not (Wait-Port 5173 60)) { throw '前端在 60 秒内没有监听 5173。' }
    Write-Host '      已启动' -ForegroundColor DarkGray
}

Write-Host ''
try {
    $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 10
    Write-Host "后端 $($health.status) · mysql=$($health.checks.mysql) · neo4j=$($health.checks.neo4j) · minio=$($health.checks.minio)" -ForegroundColor Green
}
catch {
    Write-Host '后端健康检查失败，请查看 backend 控制台输出。' -ForegroundColor Yellow
}
Write-Host '前端 http://127.0.0.1:5173/login  接口文档 http://127.0.0.1:8000/docs' -ForegroundColor Green
