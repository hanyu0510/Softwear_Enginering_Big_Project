param(
    [int]$Port = 8781,
    # Public path prefix when an Nginx/gateway proxies /outfit-demo/ here (strips prefix).
    [string]$BasePath = '',
    # Production-safe switches: keep paid image generation / Qwen intent calls off.
    [switch]$DisableRealistic,
    [switch]$DisableLLM
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $here '..\backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw "未找到后端环境：$python"
}

# Defaults are for local demo use. A deployed service should pass -DisableRealistic
# (and normally -DisableLLM unless the gateway has auth/quota protection).
if (-not $env:YIDA_DEMO_ENABLE_REALISTIC) { $env:YIDA_DEMO_ENABLE_REALISTIC = '1' }
if (-not $env:YIDA_DEMO_ENABLE_LLM) { $env:YIDA_DEMO_ENABLE_LLM = '1' }
if ($DisableRealistic) { $env:YIDA_DEMO_ENABLE_REALISTIC = '0' }
if ($DisableLLM) { $env:YIDA_DEMO_ENABLE_LLM = '0' }
if ($BasePath) {
    $env:YIDA_DEMO_BASE_PATH = $BasePath
    $public = '/' + $BasePath.Trim('/') + '/'
} else {
    Remove-Item Env:YIDA_DEMO_BASE_PATH -ErrorAction SilentlyContinue
    $public = '/'
}

Write-Host ''
Write-Host '  衣搭 YIDA · 独立推荐演示'
Write-Host "  内部监听：http://127.0.0.1:$Port/"
if ($BasePath) {
    Write-Host "  公开前缀：$public（由同源反向代理去除前缀后转发到内部监听）"
    Write-Host "  风格优先新推荐样例：${public}?run=20261220_164028_f9baf5"
} else {
    Write-Host "  风格优先新推荐样例：http://127.0.0.1:$Port/?run=20261220_164028_f9baf5"
}
Write-Host "  真人模特新生成：$(if ($env:YIDA_DEMO_ENABLE_REALISTIC -eq '1') { '开启（会产生图像费用）' } else { '已暂停（只复用缓存样张，接口不发新图）' })"
Write-Host "  在线Qwen意图解析：$(if ($env:YIDA_DEMO_ENABLE_LLM -eq '1') { '开启（新场景会产生小额文本调用）' } else { '已关闭（本地规则，0模型调用）' })"
Write-Host '  按 Ctrl+C 停止。'
Write-Host ''

Set-Location -LiteralPath $here
& $python -m uvicorn server:app --host 127.0.0.1 --port $Port
