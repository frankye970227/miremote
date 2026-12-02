import AppKit
import SwiftUI
import UniformTypeIdentifiers

/// 独立的到货准备入口：不创建 AppServices、蓝牙连接、事件监听或系统映射。
@MainActor
enum PreparationApp {
    static func run(configPath: String?) -> Never {
        let config: MappingConfig
        if let configPath {
            guard let loaded = ConfigStore.load(from: URL(fileURLWithPath: configPath)),
                  (1...MappingConfig.currentVersion).contains(loaded.version) else {
                FileHandle.standardError.write(Data("准备配置无法读取、解析或版本不受支持：\(configPath)\n".utf8))
                exit(2)
            }
            config = migrateConfigIfNeeded(loaded) // 仅内存迁移，不写回来源。
        } else {
            config = defaultConfig()
        }
        let app = NSApplication.shared
        let delegate = PreparationDelegate(config: config, configPath: configPath)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
        exit(0)
    }
}

@MainActor
private final class PreparationDelegate: NSObject, NSApplicationDelegate {
    let config: MappingConfig
    let configPath: String?
    private var window: NSWindow?

    init(config: MappingConfig, configPath: String?) {
        self.config = config
        self.configPath = configPath
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        let mainMenu = NSMenu()
        let root = NSMenuItem()
        let appMenu = NSMenu(title: "MiRemote 到货准备")
        appMenu.addItem(withTitle: "退出到货准备", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        root.submenu = appMenu
        mainMenu.addItem(root)
        let editRoot = NSMenuItem()
        let edit = NSMenu(title: "编辑")
        edit.addItem(withTitle: "拷贝", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editRoot.submenu = edit
        mainMenu.addItem(editRoot)
        let windowRoot = NSMenuItem()
        let windowMenu = NSMenu(title: "窗口")
        windowMenu.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        windowRoot.submenu = windowMenu
        mainMenu.addItem(windowRoot)
        NSApp.mainMenu = mainMenu
        NSApp.windowsMenu = windowMenu

        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 960, height: 720),
                         styleMask: [.titled, .closable, .miniaturizable, .resizable],
                         backing: .buffered, defer: false)
        w.title = "MiRemote · 到货准备"
        w.minSize = NSSize(width: 820, height: 720)
        w.contentView = NSHostingView(rootView: PreparationView(config: config, configPath: configPath))
        w.setContentSize(NSSize(width: 960, height: 720))
        w.center()
        w.isReleasedWhenClosed = false
        window = w
        w.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

@MainActor
private struct PreparationView: View {
    @StateObject private var simulation: RemoteSimulation
    @State private var config: MappingConfig
    @State private var selectedKey: RemoteKey = .tv
    @State private var trigger: RemoteSimulation.Trigger = .tap
    @State private var tab = 0
    @State private var report: Preflight.Snapshot
    @State private var notice: String?
    @State private var exportError: String?
    let configPath: String?

    init(config: MappingConfig, configPath: String?) {
        _config = State(initialValue: config)
        _simulation = StateObject(wrappedValue: RemoteSimulation(config: config))
        _report = State(initialValue: Preflight.capture(configPath: configPath))
        self.configPath = configPath
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.section) {
            HStack(alignment: .top) {
                PageHeader(title: "把 Codex 遥控先准备好", subtitle: "小米蓝牙遥控器 2 Pro · 现在就能练习，到货后再连接")
                Spacer(minLength: 12)
                Button("导出配置…", action: exportConfig)
                    .help("保存一份 JSON；到货后可在正式应用中导入")
            }
            Picker("准备内容", selection: $tab) {
                Text("按键练习").tag(0)
                Text("到货检查").tag(1)
            }
            .pickerStyle(.segmented)
            .frame(width: 240)

            if tab == 0 { rehearsal } else { readiness }

            Divider()
            HStack(spacing: 8) {
                Image(systemName: "hand.raised")
                Text(notice ?? "练习仅显示动作，不会向 Codex 发消息、批准请求或操作这台 Mac。")
                    .textSelection(.enabled)
                Spacer(minLength: 0)
            }
            .font(.caption)
            .foregroundStyle(.secondary)
        }
        .padding(Spacing.page)
        .background(Color(nsColor: .windowBackgroundColor))
        .alert("配置未能导出", isPresented: Binding(get: { exportError != nil }, set: { if !$0 { exportError = nil } })) {
            Button("好", role: .cancel) { exportError = nil }
        } message: { Text(exportError ?? "请换一个可写入的位置后重试。") }
    }

    private var rehearsal: some View {
        HStack(alignment: .top, spacing: 32) {
            VStack(spacing: 8) {
                RemoteDiagram(selected: $selectedKey, connected: false)
                    .frame(width: 180, height: 480)
                    .accessibilityLabel("遥控器示意图，请使用右侧按键选择器进行键盘操作")
                Text("点选遥控器上的键").font(.caption).foregroundStyle(.secondary)
            }
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    Picker("场景", selection: $simulation.selectedProfile) {
                        Text("Codex / AI 编程").tag("com.openai.codex")
                        Text("全局基础操作").tag("global")
                    }
                    .frame(maxWidth: 280)
                    Spacer(minLength: 0)
                    Label(simulation.activeLayer == 0 ? "基础状态" : modeDisplayName(simulation.activeLayer),
                          systemImage: simulation.activeLayer == 0 ? "keyboard" : "dpad")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(simulation.activeLayer == 0 ? Color.secondary : Color.accentColor)
                }
                Text("先短按 TV 进入 App 控制模式，再试左右切换聊天。再按一次 TV 回到基础状态。")
                    .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                HStack(spacing: 12) {
                    Picker("按键", selection: $selectedKey) {
                        ForEach(RemoteKey.allCases, id: \.rawValue) { key in
                            Text(keyName(key)).tag(key)
                        }
                    }
                    .frame(maxWidth: 200)
                    Picker("触发", selection: $trigger) {
                        ForEach(RemoteSimulation.Trigger.allCases) { t in Text(t.title).tag(t) }
                    }
                    .pickerStyle(.segmented)
                    .labelsHidden()
                }
                HStack {
                    Button("模拟\(trigger.title) · \(keyName(selectedKey))") {
                        simulation.simulate(key: selectedKey, trigger: trigger)
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(simulation.isPressing)
                    Spacer()
                    Button("重置练习") { simulation.reset(config: config, profile: simulation.selectedProfile) }
                }
                Divider()
                HStack {
                    Text("动作记录").font(.headline)
                    Spacer()
                    Text("仅预演").font(.caption).foregroundStyle(.secondary)
                }
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 12) {
                        if simulation.entries.isEmpty {
                            VStack(alignment: .leading, spacing: 8) {
                                Text("还没有模拟按键").font(.body.weight(.medium))
                                Text("选一个键，再点“模拟短按”。这里会显示真实映射引擎解析出的动作。")
                                    .font(.callout).foregroundStyle(.secondary)
                                Text("语音键可检查触发映射；遥控器收音、识别和输入框聚焦需到货后验证。")
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                            .padding(.vertical, 12)
                        } else {
                            ForEach(simulation.entries) { entry in
                                VStack(alignment: .leading, spacing: 4) {
                                    Text("\(keyName(entry.key)) · \(entry.trigger.title)").font(.callout.weight(.medium))
                                    Text(entry.summary).font(.callout).textSelection(.enabled)
                                    Text(entry.layer == 0 ? "基础状态" : modeDisplayName(entry.layer))
                                        .font(.caption).foregroundStyle(.secondary)
                                }
                                .frame(maxWidth: .infinity, alignment: .leading)
                                Divider()
                            }
                        }
                    }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                Text(configPath == nil ? "使用内置默认配置，已含 Codex 场景；尚未写入或启用。" : "已在内存中载入指定配置；来源文件保持原样。")
                    .font(.caption).foregroundStyle(.secondary)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
        .frame(maxHeight: .infinity)
    }

    private var readiness: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text("这台 Mac 的准备情况").font(.headline)
                Spacer()
                Button("重新检查") { report = Preflight.capture(configPath: configPath) }
            }
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    checkSection("Codex 与按键", rows: [
                        ("Codex 应用", report.codexInstalled ? "已找到" : "未检测到，可先练习"),
                        ("辅助功能", permissionName(report.accessibility)),
                        ("输入监控", permissionName(report.inputMonitoring)),
                        ("遥控器", report.remoteConnected ? "已检测到 HID 设备，按键仍待实测" : "待到货 / 连接，当前可先练习"),
                    ])
                    Text("按键权限属于实际运行的应用。到货后在“系统设置 → 隐私与安全性”核对正式 MiRemote 的辅助功能与输入监控。")
                        .font(.callout).foregroundStyle(.secondary)
                    checkSection("可选：遥控器语音输入", rows: [
                        ("虚拟声卡", report.voiceOutputAvailable && report.voiceInputAvailable ? "已找到输入与输出通道" : "待安装或配置 \(report.voiceDeviceName)"),
                        ("收音与出字", "待到货后验证，按键操作可独立使用"),
                    ])
                    Text("语音还需要输入法或听写工具。到货后逐段验证遥控器麦克风、虚拟声卡、语音识别和 Codex 输入框。")
                        .font(.callout).foregroundStyle(.secondary)
                    VStack(alignment: .leading, spacing: 8) {
                        Text("到货后按这个顺序").font(.headline)
                        Text("配对遥控器 → 核对权限 → 试 13 个键 → 切 Codex 控制模式 → 测试语音与断线重连。")
                            .font(.callout)
                        Text("本页的设备检测不能证明蓝牙重连、每个实体键和麦克风均可用。")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    DisclosureGroup("查看完整只读报告") {
                        Text(report.lines().joined(separator: "\n"))
                            .font(.callout).textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading).padding(.top, 8)
                    }
                }
            }
        }
        .frame(maxHeight: .infinity)
    }

    private func checkSection(_ title: String, rows: [(String, String)]) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title).font(.headline)
            ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                HStack(alignment: .firstTextBaseline) {
                    Text(row.0).frame(width: 100, alignment: .leading)
                    Text(row.1).foregroundStyle(.secondary).textSelection(.enabled)
                    Spacer(minLength: 0)
                }
                .font(.callout)
                Divider()
            }
        }
    }

    private func permissionName(_ value: EnvCheckState) -> String {
        value == .granted ? "当前准备应用已授权" : "待在正式应用中授权"
    }

    private func exportConfig() {
        let panel = NSSavePanel()
        panel.title = "导出到货后使用的配置"
        panel.nameFieldStringValue = "MiRemote-Codex.json"
        panel.allowedContentTypes = [.json]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        // 准备模式不能借导出覆盖正在使用的正式配置。
        let live = Preflight.defaultConfigURL().resolvingSymlinksInPath().standardizedFileURL
        let target = url.resolvingSymlinksInPath().standardizedFileURL
        let source = configPath.map { URL(fileURLWithPath: $0).resolvingSymlinksInPath().standardizedFileURL }
        guard target != live, target != source else {
            exportError = "请选择其他位置保存，保留来源与正式配置。到货后可通过 MiRemote 设置页导入。"
            return
        }
        guard ConfigStore.save(config, to: url) else {
            exportError = "无法写入所选位置，请检查文件夹权限后重试。"
            return
        }
        notice = "已导出 \(url.lastPathComponent)；到货后在正式应用的场景配置页导入。"
    }

    private func keyName(_ key: RemoteKey) -> String {
        switch key {
        case .power: return "电源"
        case .voice: return "语音"
        case .up: return "上"
        case .down: return "下"
        case .left: return "左"
        case .right: return "右"
        case .ok: return "OK"
        case .back: return "返回"
        case .home: return "主页"
        case .menu: return "菜单"
        case .tv: return "TV"
        case .volUp: return "音量 +"
        case .volDown: return "音量 −"
        }
    }
}
