MiRemote Windows 开发预览版与安装 Skill

将本页的 `SKILL.md` 或 `miremote-windows-installer.zip` 交给能在目标 Windows 电脑执行命令、联网下载的 AI 助手，并说：

> 请使用这个 Skill，帮我下载并安装 Windows 版小米遥控器应用，然后引导首次使用。

- `MiRemote-Windows-x64.zip`：编译好的应用，包含说明、许可及依赖声明；无需 Python、Git 或编译器。
- `miremote-windows-installer.zip`：完整 Skill，包含安装器和按需读取的排错说明。
- `SKILL.md`：可单独交给 AI 的安装入口，固定安装器校验值。
- `install.ps1`：每用户安装脚本，核验同版 ZIP 的 SHA256、解压路径、x64 程序和内置逻辑自检；保留配置与旧版本。
- `MiRemote-Windows-source.zip`：本次公开源码，供审查或按需开发。
- `SHA256SUMS`：上述全部文件的 SHA256。

支持 Windows 11 x64，目标遥控器为 RC003 / RC003-MS。应用打开后自动监听，包含按键映射、鼠标模式、场景配置及移植自 Mac 的 17 项预设。

**这是开发预览版，实体遥控器配对、全部按键及语音出字尚未完成本机验收。** Windows 驱动可能丢失部分返回／音量事件；安装与逻辑自检通过不代表物理遥控器已可用。应用尚未配置代码签名，若 Windows 安全机制提示，用户应核对来源后自行处理，安装器不会关闭系统安全检查。蓝牙配对和实体按键由用户操作；可选虚拟声卡、驱动或语音工具另按用户需求配置。

默认安装于 `%LOCALAPPDATA%\Programs\MiRemote`，配置位于 `%APPDATA%\MiRemoteWindows\config.json`。Windows 发布使用独立的 `windows-v` 版本前缀，不改变现有 Mac 正式版的下载入口。
