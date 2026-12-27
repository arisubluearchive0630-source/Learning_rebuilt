#Requires -Version 7.0
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)

$Root = $PSScriptRoot
$Py = Join-Path $Root "IndexTTS2\.venv\Scripts\python.exe"
$Script = Join-Path $Root "语音工作台.py"

if (-not (Test-Path -LiteralPath $Py)) {
    Write-Host "[错误] 未找到 IndexTTS2 Python 环境：$Py" -ForegroundColor Red
    Read-Host "按回车键关闭"
    exit 1
}

if ($args.Count -eq 0) {
    Write-Host "用法示例：" -ForegroundColor Cyan
    Write-Host '  pwsh -File ".\启动语音工作台.ps1" --course ".\课程\示例课\示例课.json"'
    Write-Host '  pwsh -File ".\启动语音工作台.ps1" --course "课1.json" "课2.json"   # 多课连跑，只预热一次'
    Write-Host '  pwsh -File ".\启动语音工作台.ps1" --interactive                     # 常驻待命，后续课程 0 秒预热'
    Write-Host ""
    $Target = (Read-Host "请拖入课程 JSON 文件路径后按回车（直接按回车进入常驻模式）").Trim().Trim('"')
    if ([string]::IsNullOrWhiteSpace($Target)) {
        & $Py -u $Script --interactive
    } else {
        & $Py -u $Script --course $Target --interactive
    }
    exit $LASTEXITCODE
}

& $Py -u $Script @args
$ec = $LASTEXITCODE
if ($ec -ne 0) {
    Write-Host ""
    Write-Host "[错误] 工作台异常退出，退出码：$ec" -ForegroundColor Red
    Read-Host "按回车键关闭"
}
exit $ec
