param([switch]$SkipInstall)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonExe = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw '创建虚拟环境失败' }
}
if (-not $SkipInstall) {
    & $pythonExe -m pip install -e '.[dev]'
    if ($LASTEXITCODE -ne 0) { throw '依赖安装失败' }
}
& $pythonExe -m pytest -q
if ($LASTEXITCODE -ne 0) { throw '逻辑测试失败' }
& $pythonExe -m miremote_windows --self-test --diagnostics-json artifacts\self-test.json
if ($LASTEXITCODE -ne 0) { throw '自检失败' }
& $pythonExe -m miremote_windows --smoke-test artifacts\screenshots
if ($LASTEXITCODE -ne 0) { throw '界面检查失败' }
& $pythonExe tools\make_icon.py
if ($LASTEXITCODE -ne 0) { throw 'App icon conversion failed' }
& $pythonExe -m PyInstaller --noconfirm --clean --onefile --windowed --name MiRemote-Windows --icon artifacts\AppIcon.ico --paths . --add-data 'miremote_windows\data\app-icon.png;miremote_windows/data' --add-data 'miremote_windows\data\mac_presets.json;miremote_windows/data' --collect-all bleak --collect-submodules winrt --collect-all sounddevice --collect-submodules pywinauto launcher.py
if ($LASTEXITCODE -ne 0) { throw '打包失败' }
$exe = Join-Path $PSScriptRoot 'dist\MiRemote-Windows.exe'
$process = Start-Process -FilePath $exe -ArgumentList @('--self-test', '--diagnostics-json', 'artifacts\packaged-self-test.json') -WindowStyle Hidden -Wait -PassThru
if ($process.ExitCode -ne 0) { throw '成品自检进程失败' }
$packagedReport = Get-Content -LiteralPath artifacts\packaged-self-test.json -Raw | ConvertFrom-Json
if (-not $packagedReport.success) { throw '成品自检失败' }
$process = Start-Process -FilePath $exe -ArgumentList @('--smoke-test', 'artifacts\packaged-screenshots') -WindowStyle Hidden -Wait -PassThru
if ($process.ExitCode -ne 0) { throw '成品界面检查失败' }
Copy-Item -LiteralPath ..\LICENSE -Destination dist\LICENSE.txt -Force
Copy-Item -LiteralPath README.md -Destination dist\使用说明.md -Force
Copy-Item -LiteralPath PORTING.md -Destination dist\PORTING.md -Force
Copy-Item -LiteralPath TESTING.md -Destination dist\TESTING.md -Force
Copy-Item -LiteralPath PRESETS.md -Destination dist\PRESETS.md -Force
& $pythonExe tools\distribution_notices.py
if ($LASTEXITCODE -ne 0) { throw '依赖声明收集失败' }
Get-FileHash -Algorithm SHA256 -LiteralPath $exe | ForEach-Object { "$($_.Hash.ToLower())  MiRemote-Windows.exe" } | Set-Content -LiteralPath dist\SHA256SUMS -Encoding ascii
Write-Output "Windows 应用已生成：$exe"
