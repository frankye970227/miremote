# MiRemote · 小米遥控器 for Windows

用户 Mac 项目的 Windows 移植开发版。支持 Windows 11 x64；目标遥控器为小米蓝牙遥控器 2 Pro（RC003）。**尚待实体遥控器验收，当前不是“全部按键和语音已验证”的正式发行版。**

## 让 AI 帮你安装

将 [Windows 安装 Skill](https://github.com/frankye970227/miremote/releases/download/windows-v0.1.0-preview.1/miremote-windows-installer.zip) 或 [单文件 SKILL.md](https://github.com/frankye970227/miremote/releases/download/windows-v0.1.0-preview.1/SKILL.md) 交给能在本机执行命令并联网的 AI 助手，说：“请使用这个 Skill，帮我下载并安装 Windows 版小米遥控器应用，然后引导首次使用。”

它会检查 Windows 11 x64、下载 Windows 成品、校验 SHA256 并运行逻辑自检，安装到当前用户目录后创建开始菜单入口并打开应用。保留现有配置，不要求用户安装 Python 或编译器。蓝牙配对、实体按键和可选语音仍需在用户电脑实测。完整 Skill 源文件位于 [`../skills/miremote-windows-installer`](../skills/miremote-windows-installer/SKILL.md)。

## 手动使用

1. 双击 `dist/MiRemote-Windows.exe`，打开“通用与体检”。
2. 首次连接 RC003：打开 Windows 蓝牙设置，同时长按遥控器的「主页键」和「菜单键」，直到遥控器出现在蓝牙列表中，再选择该设备完成配对。以后短按任意实体键唤醒重连，然后刷新体检。其他型号的配对键以硬件说明书为准。
3. 应用打开后自动监听遥控器，无需手动启动服务。先在空白文本框测试方向、OK、返回和长按。与 Mac 版一样，点击界面遥控器只选择要编辑的键，不执行映射动作。
4. 在“按键映射”中选择全局或应用场景，点击遥控器，再在右侧的短按／长按／双击卡片编辑。第二功能动作在“第二功能模式（高级）”中设置，改动自动保存。场景按 `.exe` 名自动切换。
5. 关闭窗口后仍在托盘运行。彻底退出请使用托盘菜单“退出”。开机运行需要自行勾选，不会默认开启。

默认键位沿用 Mac 版：方向和 OK 编辑内容，返回删除；Home 打开任务视图、长按看教程；菜单选窗口、长按开系统菜单；TV 进出 App 控制模式、长按切应用；电源长按切鼠标模式，单击关闭显示器。

## 预设库

Mac 源码中的 17 项预设已全部移植，分类、原说明、短按／长按／双击／手势／功能模式槽位均保留。点击“预设库”可按工作与聊天、功能模式、媒体与演示、会议分类查看，预览冲突后选择“仅填空位”或“全部覆盖”，并可撤销本次套用。

首次升级自动补齐 Windows 可用预设的空位，已有绑定（包括明确设置的“不执行”）保留。Ghostty、Safari、IINA、Keynote 的原模板也在库中，需要先选择 Windows 目标应用后套用，不会写入无效的 Mac bundle ID。完整列表和 Windows 键位转换见 [PRESETS.md](PRESETS.md)。

鼠标模式：方向移动、OK 单击左击／双击全选／长按锁定拖选，松开 OK 后再按方向调选区，再按 OK 结束；菜单右击；TV 单击复制／长按粘贴；20 秒空闲退出。

Windows 驱动可能丢掉返回键和部分音量键。如果日志没有收到某键，不能通过修改动作解决。参见 [移植与限制](PORTING.md)。

## 语音

在“语音”页选择遥控器麦克风、Windows／外接麦克风或关闭。遥控器模式按语音键后通过 ATVV 开麦；外接麦克风模式与 Mac 版相同，只向语音工具发送触发快捷键，由工具使用当前麦克风收音，不由本程序另行录制或转发电脑麦克风。

遥控器麦克风模式使用用户自行安装的虚拟声卡，例如 VB-CABLE：程序输出选择 CABLE Input；微信输入法或其他识别工具的麦克风选择 CABLE Output。两边语音快捷键必须一致，程序初始配置为 Ctrl+Alt+V（按住识别）；需要在语音工具中手动设置成同一组合。语音快捷键也可按应用覆盖。Windows 版暂不自动切换系统输入法，界面中会明确标注手动切换。

优先测试“松手后转发”：按住录音，松开后将整段音频交给工具，工具负责出字。转发过程中保持目标输入框的前台焦点，焦点改变会取消。实时模式依赖输入法兼容性，尚未实测。无需使用语音时关闭此功能即可。

**只有在目标文本框完成“按住说话 → 松开 → 出字”，语音才算完整通过。** 配对、ATVV 连接成功和电平变化分别只代表对应环节。

## 配置与开发

配置：`%APPDATA%/MiRemoteWindows/config.json`。首次保存时生成，不改动 Mac 配置。不自动导入 Mac bundle ID 或 Shell 命令；通过导入／导出管理 Windows 配置。配置错误会报告并保留原文件。

源码运行（Python 3.12 x64 或更新）：

```powershell
cd windows
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e '.[dev]'
.venv/Scripts/python.exe -m miremote_windows
```

只读检查及测试：

```powershell
.venv/Scripts/python.exe -m miremote_windows --preflight
.venv/Scripts/python.exe -m miremote_windows --self-test
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m miremote_windows --smoke-test artifacts/screenshots
.venv/Scripts/python.exe -m miremote_windows --native-smoke-test
.venv/Scripts/python.exe -m miremote_windows --scan 5
```

`--preflight` 返回 0 代表配置可读且识别到目标设备，1 代表缺目标设备，2 代表配置错误。均不表示硬件功能验收通过。成品 `.exe` 同样支持这些参数，使用 `--diagnostics-json 文件路径` 保存结果。

从此源码构建的版本中，`--scan` 只列出匿名候选和设备计数。实际名称和地址可在本机语音设置中查看。「导出诊断」只保存系统版本、设备计数和功能状态等，不附带原始日志。「导出 JSON」是完整的配置备份，可能含命令、文本、设备地址和本机路径，请勿公开。

打包：`powershell -NoProfile -File build.ps1`。会先运行逻辑与界面测试，再生成 exe、SHA256SUMS 和说明。成品为未签名的开发版。

## 本机 AI 提醒接口

应用运行时，本机工具可 POST 到 `http://127.0.0.1:39497/notify`，发送 JSON：`{"app":"Claude Code","event":"approval"}`。事件可选 `approval`、`complete`、`error`。这里只展示提醒，不自动批准、不发送聊天消息、不执行请求内容。CLI hook 的注册由用户自行配置。

## 来源和许可

基线：[frankye970227/miremote](https://github.com/frankye970227/miremote)，提交 `5c7e037314a6b22284456bf98a24f89229163ce9`，保留根目录 MIT 许可及 NOTICE。Windows 底层适配为本次新增；PySide6/Qt、Bleak、PortAudio、pywinauto 等依赖使用各自许可证。分发正式产品前需按依赖许可证附上声明。实际移植范围见 [PORTING.md](PORTING.md)。
