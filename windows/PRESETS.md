# Mac 项目全部预设的 Windows 移植

来源为 `Sources/MiRemote/Mapping/Presets.swift`，基线提交 `5c7e037314a6b22284456bf98a24f89229163ce9`。17 项原始数据保存在 `miremote_windows/data/mac_presets.json`，由 `tools/export_mac_presets.py` 从 Swift 文件提取。测试会把导出数据与当前源文件重新比对，检查每个预设、按键和动作槽，避免手抄遗漏。

| 分类 | 原预设 | Windows 目标或模板用途 |
| --- | --- | --- |
| 工作与聊天 | Ghostty · Codex / Claude Code | 保留模板，可选择 WindowsTerminal.exe 等终端 |
| 工作与聊天 | Codex 桌面版 | Codex.exe |
| 工作与聊天 | ChatGPT 桌面版 | ChatGPT.exe |
| 工作与聊天 | Google Chrome | chrome.exe |
| 工作与聊天 | Safari | 保留模板，可选择 msedge.exe 等浏览器 |
| 工作与聊天 | Claude 桌面版 | Claude.exe |
| 工作与聊天 | 微信 | Weixin.exe / WeChat.exe |
| 功能模式 | 效率层绑定 | 全局，含快捷控制／App 导航模式 |
| 功能模式 | App 控制模式 · AI 批准（通用） | 全局 |
| 功能模式 | 多 agent 定位批准 | 全局 |
| 媒体与演示 | IINA 播放器 | 保留模板，可选择 mpv.exe |
| 媒体与演示 | VLC 播放器 | vlc.exe |
| 媒体与演示 | Keynote 演示 | 保留模板，可选择 POWERPNT.EXE |
| 媒体与演示 | PowerPoint 演示 | POWERPNT.EXE |
| 会议 | Zoom 会议 | Zoom.exe |
| 会议 | 腾讯会议 | wemeetapp.exe |
| 会议 | 飞书 | Feishu.exe / Lark.exe |

## 套用与配置保护

预设库包含全部、工作与聊天、功能模式、媒体与演示、会议五个分类入口。每项可查看原 Mac 说明、Windows 转换说明、目标进程和逐槽预览；已有值与预设冲突时，预览行标黄。

“仅填空位”逐个短按／长按／双击／手势方向／功能模式合并，保护已有自定义和显式“不执行”。“全部覆盖”只覆盖该预设声明的动作槽，其余槽不动。最近一次套用可以撤销，恢复套用前配置。

首次升级只给 Windows 可用预设补空位，不自动套用四个 Mac 专用模板。模板仍完整保存在库中，用户选择 Windows 目标后可套用适配版本。自动迁移在内存中进行，用户保存设置后才写回文件；配置带迁移标记后不会在重启时重新添加用户删除的场景。

## Windows 转换

通用转换为 Command→Ctrl、Option→Alt，切标签使用 Ctrl+Tab / Ctrl+Shift+Tab；应用标识转换为 `.exe`。源说明完整保留，包含原项目中的“待实测”标注。浏览器后退转换为 Alt+←。

Zoom 的静音与视频键分别转换为 Alt+A、Alt+V，依据 [Zoom 官方快捷键说明](https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0067050)。飞书会议静音改为 Windows 的 Ctrl+Shift+D，依据 [飞书官方快捷键说明](https://www.feishu.cn/hc/en-US/articles/894529368028-use-shortcuts-in-the-feishu-desktop-app)。腾讯会议建议在客户端把麦克风快捷键设为 Alt+A，或修改模板匹配已有设置；设置入口见 [腾讯会议官方帮助](https://meeting.tencent.com/support-version-detail/320/index.html)。

PowerPoint／Keynote 替代模板使用 F5 开始放映、B 黑屏，依据 [Microsoft 官方说明](https://support.microsoft.com/en-us/accessibility/powerpoint/use-a-screen-reader-to-show-your-presentation-with-powerpoint)。VLC 全屏改为 F、字幕循环改为 V，跳转改为 Windows Alt+方向，依据 [VideoLAN 默认键位源码](https://videolan.videolan.me/vlc-3.0/libvlc-module_8c.html) 和 [官方热键说明](https://docs.videolan.me/vlc-user/desktop/3.0/en/basic/hotkeys.html)。IINA 替代模板建议用于 mpv，字幕循环改为 J，依据 [mpv 官方手册](https://mpv.io/manual/master/)。

基础态方向／删除和全局确认键继续执行原项目的文字编辑保护规则，不能用套用预设绕过。会议预设按原版设计可覆盖 TV 短按为静音；Zoom 的双击窗口会给 TV 短按引入相应等待。

这些是源预设的数据移植和键位转换；当前没有连接目标遥控器，也未在每款目标应用中逐项执行。应用版本、自定义热键和真实输入链路仍需实测，不能把预设校验通过当作操作效果通过。
