param(
    [int]$Port = 8781
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $here '..\backend\.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $python)) {
    throw "未找到现成后端环境：$python"
}

# 真人模特生成已接入并默认开启：只有点击“生成真人试穿图”才调用一次模型。
# 已经成功缓存的样张直接读取，不会重新生成。需要临时停用时设置：
#   $env:YIDA_DEMO_ENABLE_REALISTIC = '0'
if (-not $env:YIDA_DEMO_ENABLE_REALISTIC) {
    $env:YIDA_DEMO_ENABLE_REALISTIC = '1'
}

Write-Host ''
Write-Host '  衣搭 YIDA · 独立推荐演示'
Write-Host "  打开：http://127.0.0.1:$Port/"
Write-Host "  风格优先新推荐样例：http://127.0.0.1:$Port/?run=20261220_164028_f9baf5"
Write-Host "  真人模特新生成：$(if ($env:YIDA_DEMO_ENABLE_REALISTIC -eq '1') { '开启（会产生图像费用）' } else { '已暂停（只复用缓存样张）' })"
Write-Host '  按 Ctrl+C 停止。'
Write-Host ''

Set-Location -LiteralPath $here
& $python -m uvicorn server:app --host 127.0.0.1 --port $Port
