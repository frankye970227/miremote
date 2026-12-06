$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonExe = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw '创建虚拟环境失败' }
    & $pythonExe -m pip install -e .
    if ($LASTEXITCODE -ne 0) { throw '依赖安装失败' }
}
& $pythonExe -m miremote_windows
