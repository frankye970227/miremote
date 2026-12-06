# MiRemote · 小米遥控器 for Mac

Windows 移植开发版位于 [`windows/`](windows/README.md)，保留此 Mac 实现。Windows 版的运行、打包及尚待硬件验收的限制见该目录说明。

Windows 用户可将独立的 [Windows 安装 Skill](https://github.com/frankye970227/miremote/releases/download/windows-v0.1.0-preview.1/miremote-windows-installer.zip) 或 [Windows SKILL.md](https://github.com/frankye970227/miremote/releases/download/windows-v0.1.0-preview.1/SKILL.md) 交给本机 AI 助手，完成成品下载、校验、安装和首次使用引导。

把小米蓝牙遥控器 2 Pro 变成 Mac 的按键、鼠标和语音输入控制器。

支持 **Apple Silicon Mac（M 系列芯片）、macOS 14 及以上**。其他遥控器型号、Intel Mac 和 Windows 暂未纳入本发行版的兼容范围。

## 让 AI 帮你安装

下载 [安装 Skill](https://github.com/frankye970227/miremote/releases/download/skill-v1.2.0/miremote-installer.zip)，交给可以联网、执行你本机命令的 AI 助手，然后说：

> 请使用这个 Skill，帮我下载并安装小米遥控器，检查环境，再引导我连接遥控器。

也可以直接把 [SKILL.md](https://github.com/frankye970227/miremote/releases/download/skill-v1.2.0/SKILL.md) 文件交给 AI。它会获取经过校验的安装脚本，并完成下载、安装和检查。应用安装无需 Xcode、Homebrew 或创建签名证书。

Skill 每次安装或升级都会查询最新稳定应用发行版，再固定本次版本下载并校验；后续普通应用更新无需更新 Skill。用户明确指定版本时才使用指定版本。查询失败或缺少安装附件时会停止，不会悄悄安装旧版。

普通请求默认下载并安装成品应用；明确需要源码时，Skill 可获取仓库当次默认分支的最新代码，或在 Git 已可用时克隆仓库。源码下载无需先安装开发工具，也不会自动开始构建。应用与源码分别跟随各自的最新入口，无需随普通应用或源码更新而修改 Skill。

AI 在远端电脑或纯网页中运行时，需要将安装命令交给你在目标 Mac 上执行；它不能从远端为你的 Mac 授权或连接蓝牙。

## 安装后需要你做什么

1. 首次打开如被系统拦截，尝试启动后前往「系统设置 → 隐私与安全性 → 仍要打开」，确认来源后打开。当前为临时签名的社区发行版，尚未做 Apple 公证。安装器不会关闭 Gatekeeper 或移除隔离属性。
2. 按应用向导开启「辅助功能」「输入监控」；使用遥控器麦克风时另需蓝牙访问权限。
3. 按遥控器说明进入配对模式，在 Mac 蓝牙设置中连接，再按向导检查按键。
4. 需要语音输入时，在应用中选择麦克风和语音工具，核对工具的快捷键与麦克风。遥控器麦克风需要 BlackHole 2ch 虚拟声卡；只用按键、鼠标或 Mac 麦克风时无需安装它。

这些系统授权和实体配对需要你在本机完成，AI 会提示当前缺少哪一项。升级后如权限失效，按向导重新核对。

## 功能

- 自定义按键的单击、长按、双击和应用场景映射。
- 按键模式与鼠标模式、窗口选择器、应用切换。
- 遥控器麦克风经虚拟声卡交给微信输入法或其他语音工具。
- 独立的准备模式、只读环境检查与内置逻辑自检。

语音识别由用户选择的输入法或听写工具完成，其联网和隐私行为以该工具为准。默认配置从源码生成，不包含开发者的个人键位、证书或日志。

## 手动安装与检查

从 [最新应用正式版](https://github.com/frankye970227/miremote/releases/latest) 下载 `MiRemote-macos-arm64.zip`，校对同版 `SHA256SUMS` 后解压，将 `MiRemote.app` 放到 `~/Applications` 或「应用程序」。自动安装器同样从版本化 Release 下载并核对 SHA256。

```sh
"$HOME/Applications/MiRemote.app/Contents/MacOS/miremote" --preflight
```

`--preflight` 只读检查配置、权限、设备和可选声卡。退出码 0 表示当前进程的按键权限已具备，1 表示权限待处理，2 表示配置或参数错误；都不能替代真实按键和语音测试。`--doctor` 包含系统映射修复，排查前应先阅读输出并保留配置。

用户配置位于 `~/Library/Application Support/MiRemote/config.json`，正常更新不删除它。分享配置前请检查其中的应用路径、宏与 Shell 动作。

## 从源码构建

开发者需 Swift 6 工具链。使用以下命令直接生成公开发行包，无需开发者账号或本机签名证书：

```sh
./scripts/package-public.sh v0.2.1
```

产物位置由脚本输出；构建中会运行内置自检。日常终端开发也可使用 `./build.sh` 和 `.build/miremote --self-test`。源代码的逻辑自检不代表每种硬件和输入法都已验收。

## 来源与许可

本项目基于 [godarrenw/mi_remote_control](https://github.com/godarrenw/mi_remote_control)，基线提交为 `c2c92899e6a8ecf9dbd85212a1ee2842b0343ec0`，并包含后续按键、语音路由、配置界面和安装流程改进。保留原有 [MIT 许可证](LICENSE)；与小米官方无隶属关系。
