# 公开源码与安装包

公开仓库：<https://github.com/frankye970227/miremote>。

本项目基于 [godarrenw/mi_remote_control](https://github.com/godarrenw/mi_remote_control)
的 `c2c92899e6a8ecf9dbd85212a1ee2842b0343ec0` 修改，保留原 MIT 许可证和版权声明。
这是社区项目，与小米官方无关联。

## 源码导出

在维护工作区执行：

```sh
./scripts/export-public.sh .build/public-source
```

输出目录必须尚不存在。导出脚本按明确的文件清单复制当前 Swift 源码、四个通用资源文件、
构建与安装脚本、许可证、公开说明和公开发布工作流。`docs/PUBLIC-README.md` 成为公开
仓库的 `README.md`；在公开仓库再次导出时复用根目录的 `README.md`。
完整安装 Skill 与单文件 `SKILL.md` 通过 GitHub Release 提供下载，链接在 README 中；
业务仓库不维护 Skill 的副本。

导出不会复制原 Git 历史、本机配置、签名身份、证书、私钥、运行日志、音频、内部验收
记录、设计草稿、截图或构建产物。复制文本前还检查常见私人主目录路径和凭据格式；
这些检查不能替代人工审阅。新增需要公开的文件时，先审阅其内容，再补充白名单。

## 生成公开安装包

在导出的源码目录或公开仓库中，使用 Apple silicon Mac 与 Xcode Command Line Tools：

```sh
./scripts/package-public.sh v1.0.0
```

版本参数要求 `v主版本.次版本.修订版本`，输出目录默认是
`.build/public-release/v1.0.0/`，也可以通过第二个参数指定尚不存在的目录。
发布包只支持 macOS 14 或更高版本的 Apple silicon Mac。

公开打包流程直接编译全部应用源码，执行内置自检，生成 `MiRemote.app`、
`MiRemote-macos-arm64.zip` 和 `SHA256SUMS`，并验证 ZIP 解包后的签名和二进制一致。
应用资源中包含原许可证和来源声明。用户配置由应用首次启动时在当前用户目录生成，
安装包不预置维护者的个人按键配置。

这个流程只使用 ad-hoc 签名，不查询、导出、创建或修改钥匙串中的签名身份，
不读取本机固定签名记录，不覆盖日常使用的 App 或原有 `dist/` 目录。
维护者本地固定签名的 `build.sh`、`package.sh` 与公开打包入口分别使用。

## 安装体验与权限

用户可以让能执行本机命令的 AI 助手读取公开 Skill，由助手检查系统、下载指定发行版、
核对校验和、安装应用并运行预检。Skill 不包含运行时密钥，也不能替用户完成系统授权。

公开 ZIP 目前为 ad-hoc 签名，未做 Apple 公证。首次运行可能需要用户在系统设置中
确认来源；蓝牙配对、输入监控和辅助功能授权需要用户本人确认。
不同 ad-hoc 版本的签名身份会改变，更新后可能需要重新授权。
语音输入还需要用户安装并配置兼容的虚拟声卡与语音输入工具。

Skill 不会安装用户的遥控器硬件，也不会代替蓝牙配对。只读聊天网页中的模型无法直接
安装本机应用；它需要能够访问用户 Mac 的本地执行环境。

## 应用与 Skill 独立更新

安装 Skill 默认运行随包的已校验安装器，不传固定应用版本。安装器每次查询应用的最新稳定 Release，核对非草稿、非预发布及必需附件，再用当次解析出的固定 tag 下载并验证。只有用户明确指定版本时才使用 `--version`。

后续应用正式版继续提供 `MiRemote-macos-arm64.zip` 与同版 `SHA256SUMS`，并将应用发行版设为仓库 latest，即可让已有 Skill 安装新应用，无需同步修改 Skill。查询、附件或校验失败必须停止，不能静默回退到旧应用。

Skill 自身需要更新时使用独立的 `skill-v...` 标签；创建和发布该 Release 都显式设置 `make_latest=false`，不得占用应用的 latest 入口。单文件 Skill 的 bootstrap 安装器固定到审阅过的不可变源码提交及 SHA256；这是安装器的信任锚，不是应用版本。仅安装协议或兼容范围变化时才需再次更新安装器和 Skill。
