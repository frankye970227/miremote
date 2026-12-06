# Windows 移植说明

基于用户仓库 `frankye970227/miremote`，默认分支 `main`，完整基线提交：

`5c7e037314a6b22284456bf98a24f89229163ce9`

原 Mac 代码保留。Windows 代码位于本目录，继续遵守仓库 MIT 许可。未复制其他 Windows 项目的 GPL 代码，没有安装驱动、注入进程或改动系统蓝牙服务。

## 源码对应

| Mac 源码 | Windows 实现 |
| --- | --- |
| `App/Contracts.swift` / `AppServices.defaultConfig` | `config.py`：13 键、动作 JSON、默认心智模型 |
| `Mapping/MappingEngine.swift` | `engine.py`：单击／双击／长按、OK 方向手势、场景按槽继承、锁定／临时功能层、空闲复位 |
| `Actions/MouseModeState.swift` | `engine.MouseState`：单击左键、双击全选、长按锁定拖选、TV 复制／粘贴、退出释放左键 |
| `Bluetooth/ATVVBridge.swift` | `protocol.py` / `voice.py`：UUID、GET_CAPS、两种能力布局、版本化开关麦、流内音频、同步及重连 |
| `Bluetooth/ADPCMDecoder.swift` | `protocol.Decoder/Postprocessor`：高半字节优先的 IMA ADPCM、三点平滑、增益 |
| `HIDEngine` / `KeyRemapper` | `rawinput.py` / `input_gate.py`：Raw Input 识别设备，兼容钩子缓冲并分类原生按键 |
| `ActionRunner` / `WorkspaceActions` | `win32.py` / `controller.py`：SendInput、系统操作、应用窗口、宏、PowerShell 动作 |
| `FocusInput` / `CodexQueuedMessage` | `win32.py`：Windows UI Automation；仅在找到唯一目标时执行 |
| `AudioBridge` / `VoiceTrigger` | `voice.py`：PortAudio 虚拟声卡转发、按应用的快捷键规则、转发取消和释放按键 |
| `UI/RootView.swift` / `DesignSystem.swift` | `source_ui.py`：同名四页导航、24px 页面留白、分组卡片、蓝色强调；Windows 控件替代 SwiftUI |
| `UI/MappingPage.swift` / `RemoteDiagram.swift` | `source_ui.py` / `widgets.SourceRemoteWidget`：直接移植 180×480 逻辑坐标与 hit-test；点选按键、三种触发方式编辑、第二功能折叠区 |
| `UI/ProfilePage.swift` | `source_ui.py`：全局及应用覆盖分组、详情表、运行中应用选择、预设与 JSON 导入导出 |
| `UI/VoicePage.swift` / `GeneralPage.swift` | `source_ui.py`：输入模式、按应用触发、链路体检、电平、启动与显示／阈值／关于分组；BlackHole 换为 Windows 虚拟声卡 |
| SwiftUI 浮层、菜单栏 | 窗口／应用选择器、教程与系统功能浮层、系统托盘 |
| `EventListener` | 仅监听本机的 HTTP 提醒接口，不执行命令或自动批准 |
| `--preflight` / `--self-test` | 对应的 Windows CLI；不以自检代替硬件验收 |

## 平台差异与验收边界

- Mac 的 Command 默认改为 Windows Ctrl，Option 改为 Alt；切标签使用 Ctrl+Tab。应用场景以 `.exe` 名匹配，不以 bundle ID 匹配。
- Mission Control 改为 Windows 任务视图；桌面切换使用 Win+Ctrl+方向。Mac 的全部 17 项预设与原说明均已保留；Ghostty、Safari、IINA、Keynote 为需指定 Windows 目标的模板，其余预设按 Windows 程序名补齐空位，详见 [PRESETS.md](PRESETS.md)。
- BlackHole 改为用户指定的 Windows 虚拟声卡。默认候选为 CABLE Input；输入法应使用它对应的 CABLE Output。没有自动切换系统默认麦克风或输入法。
- 外接麦克风模式直接触发语音工具，不经过 PortAudio 录音或虚拟声卡；与源项目的 Mac／外接麦克风模式职责一致。Windows 的输入法选择目前手动完成，不把尚未实现的自动切换显示为可用。
- 原项目的帧头偏移同样含有固件相关假设。移植保留该协议行为，仍需 RC003 实机抓包和音质验证。
- 返回键 `usage 0xF1` 及音量 `0x80/0x81` 在部分 Windows HID 驱动中会丢失。此实现能处理 Windows 实际交付的键，不承诺恢复驱动丢弃的数据。若目标机器出现缺键，需要后续专项适配；没有把假事件或 UI 模拟当作已修复。
- 兼容捕获使用低级键盘钩子与 Raw Input 事件关联。普通键盘相应事件会被恢复，无法关联时在 50ms 后放行。并发设备、游戏、反注入应用、高权限窗口需实机确认；可关闭捕获退回监听模式，监听时不同映射可能伴随原生键副作用。
- Windows UIA 对不同应用的可见输入框支持不同。聚焦只在找到唯一可用输入框时执行；Codex 引导只对前台唯一可见的“引导／Steer”按钮执行，无快捷键或坐标兜底。辅助功能耗时可能影响使用体验。
- Shell 动作使用用户明确配置的 PowerShell 命令，隐藏控制台，60 秒后终止主进程；不要用它启动需长期运行的后台进程。宏在焦点切换后取消余下步骤。
- 语音识别交给输入法等外部工具，输入法的联网与隐私行为由该工具决定。缓冲音频仅保留在内存，不自动保存录音。Windows 上的实时转发是否能出字取决于固件及输入法；优先验收松手后转发。

截至本次开发，用户确认目标遥控器尚未连接。代码与界面检查可以在本机完成，实体按键、音质及最终出字不可宣称通过。
