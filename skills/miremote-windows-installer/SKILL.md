---
name: miremote-windows-installer
description: 通过大模型下载、校验、安装或更新 Windows 版 MiRemote 小米遥控器应用，并引导首次蓝牙配对与按键检查。适用于 Windows 11 x64 成品安装，不用于 Mac 安装或源码开发。
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "需要能在目标 Windows 11 x64 电脑执行 PowerShell 并联网的 AI 客户端。"
  source: "https://github.com/frankye970227/miremote"
  installer-sha256: "7bc5d57dc513b87cb2d67c5a3acb1c69776167b1cc2391f684be6f1f5fa49907"
---

# MiRemote Windows 安装助手

帮助用户取得并使用 Windows 版小米遥控器应用。默认下载编译好的成品，用户不需要 Python、Git、编译器或管理员权限。当前 Windows 版仍为开发预览：实体按键、蓝牙配对及语音链路需要在接收方电脑验收，不能把安装成功说成遥控器已经可用。

## 在用户的 Windows 上安装

先确认命令运行在用户要安装的电脑上。只有网页对话或远端环境时，给出下载文件和本机命令，不把远端下载描述为已装到用户电脑。Mac 用户应使用独立的 Mac 安装 Skill。

有完整 Skill 文件夹时，读取 `scripts/install.ps1`，计算 SHA256，并与本文件 `metadata.installer-sha256` 核对。只有单独的 `SKILL.md` 时，从下列固定地址下载同一份安装器到本地，读取并核对相同 SHA256 后再运行：

[经校验的 Windows 安装器](https://github.com/frankye970227/miremote/releases/download/windows-v0.1.0-preview.1/install.ps1)

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "<已读取并核验的 install.ps1 实际路径>"
```

该启动参数只作用于本次 PowerShell 进程；不更改持久执行策略。禁止网络下载直接管道执行。遇到安全拦截，说明具体提示并由用户确认，不解除系统安全标记、不关闭 SmartScreen 或防护软件。

安装器默认从 `frankye970227/miremote` 查询带 `windows-v` 前缀且含 `MiRemote-Windows-x64.zip` 的发布版本，优先 Windows 正式版；尚无正式版时使用明确标注的 Windows 预览版。它不会调用仓库 `/releases/latest`，因为那里可能是 Mac 应用。用户明确指定版本时才加 `-Version windows-v...`。查询、附件或校验失败时停止并报告，不悄悄下载 Mac 包、第三方镜像或转为源码编译。

安装器将本次版本固定后下载同版 ZIP 和 `SHA256SUMS`，校验 SHA256、解压路径及 x64 程序，并运行无硬件逻辑自检。成功后安装到 `%LOCALAPPDATA%\Programs\MiRemote\versions\<版本及包标识>\MiRemote-Windows.exe`，创建当前用户开始菜单快捷方式并打开应用。正常完成后输出 JSON，使用其中实际 `exe`、`tag` 等字段报告结果。无须把应用安装到当前工作区。

默认保留旧版目录和 `%APPDATA%\MiRemoteWindows\config.json`。用户当前运行着 MiRemote 时，先从应用托盘正常退出后再继续，不强制终止其交互进程。安装中校验或自检失败时保留旧安装与配置；不要通过删除配置来修复安装。仅下载、暂不打开时可用 `-SkipLaunch`，不创建快捷方式时用 `-SkipShortcut`，用户要求其他位置时用 `-InstallRoot`。

## 首次使用

先检查安装结果，再做只读环境检查：

```powershell
& "<安装器报告的 exe 实际路径>" --preflight --diagnostics-json "<本机诊断输出文件>"
```

`--preflight` 返回 0 表示配置可读且发现匹配按键设备，1 表示尚缺目标设备，2 表示配置或参数有误。安装内置自检通过不代表物理遥控器已经连接，配对成功也不代表语音已经出字。

- 目标为 RC003 / RC003-MS（小米蓝牙遥控器 2 Pro），其他型号先核对兼容性。Windows 蓝牙设置中选“添加设备 → 蓝牙”；首次配对同时长按实体“主页（房子）＋菜单／更多（三横线）”，待遥控器重新出现后选择。
- 常见名称包含 `MI RC`、“小米蓝牙语音遥控器”等。名称不同或存在多个候选时，核对蓝牙地址或通过受控开关机观察确认归属；不单凭名称断言是用户手里的设备。
- 应用打开后自动监听，不需要“启动服务”。先在空白文本框验证方向、OK、返回及长按；点击界面里的遥控器仅选择要编辑的按键，不会触发真实蓝牙配对或执行动作。
- 保留已有配置和 17 项预设；不为了测试发送聊天消息、批准其他任务或覆盖用户绑定。返回键、音量键等可能受 Windows 驱动限制；没有收到原始事件时不能承诺改绑定即可解决。
- 语音可选。需要遥控器语音时，阅读 [可选语音与配对排错](references/first-use.md)，按用户选择配置工具；不自动安装虚拟声卡、驱动或修改输入法。

遇到首次配对报错、未识别设备或语音异常时再读 `references/first-use.md`。排错时分开报告“程序安装”“系统配对”“按键实测”“语音出字”，避免循环要求用户重复同一按键组合。

完成后给出实际版本、安装位置、SHA256 校验和逻辑自检结果，并明确物理按键及语音目前验证到了哪一步。用户尚需完成的实体操作或系统确认要具体说明。
