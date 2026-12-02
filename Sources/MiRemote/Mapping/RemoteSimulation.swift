import Foundation
import Combine

/// 到货前的按键演练：驱动真实 MappingEngine，所有动作只进入记录器。
/// 不实例化 AppServices / ActionRunner，也不创建蓝牙、HID、事件监听或音频链路。
@MainActor
final class RemoteSimulation: ObservableObject {
    enum Trigger: String, CaseIterable, Identifiable {
        case tap, hold, double
        var id: String { rawValue }
        var title: String {
            switch self {
            case .tap: return "短按"
            case .hold: return "长按"
            case .double: return "双击"
            }
        }
    }

    struct Entry: Identifiable {
        let id = UUID()
        let key: RemoteKey
        let trigger: Trigger
        let actions: [Action]
        let layer: Int
        let summary: String
    }

    @Published private(set) var entries: [Entry] = []
    @Published private(set) var activeLayer = 0
    @Published private(set) var isPressing = false
    @Published var selectedProfile: String {
        didSet {
            if oldValue != selectedProfile { rebuild() }
        }
    }

    private var config: MappingConfig
    private var fingerprint: Data?
    private var engine: MappingEngine!
    private var recorder = SimulationRecorder()
    private var clock = SimulationClock()

    init(config: MappingConfig = defaultConfig(), profile: String = "com.openai.codex") {
        self.config = config
        self.selectedProfile = profile
        self.fingerprint = Self.encode(config)
        rebuild()
    }

    /// 配置或场景改变才重建；同一页面的重复刷新不会重置演练模式。
    func update(config: MappingConfig, profile: String) {
        let next = Self.encode(config)
        guard next != fingerprint || profile != selectedProfile else { return }
        reset(config: config, profile: profile)
    }

    func reset(config: MappingConfig, profile: String) {
        self.config = config
        fingerprint = Self.encode(config)
        if profile != selectedProfile {
            selectedProfile = profile
        } else {
            rebuild()
        }
    }

    /// 清除记录并回到基础层；不改写配置或任何系统状态。
    func clear() { rebuild() }

    func simulate(key: RemoteKey, trigger: Trigger) {
        guard !isPressing else { return }
        isPressing = true
        defer { isPressing = false }
        recorder.actions.removeAll(keepingCapacity: true)
        recorder.layers.removeAll(keepingCapacity: true)

        // 采用虚拟时间，一次点击即走完整个触发窗口，无真实等待。
        let holdMs = max(0, config.settings.holdMs)
        let doubleMs = max(0, config.settings.doubleMs)
        let shortMs = min(10, max(0, holdMs - 1))
        func down() { engine.handle(ButtonEvent(key: key, isDown: true, timeNs: clock.timeNs)) }
        func up() { engine.handle(ButtonEvent(key: key, isDown: false, timeNs: clock.timeNs)) }

        down()
        switch trigger {
        case .tap:
            clock.advance(shortMs)
            up()
            clock.advance(doubleMs)
        case .hold:
            clock.advance(holdMs)
            up()
            clock.advance(doubleMs)
        case .double:
            clock.advance(shortMs)
            up()
            // 无双击绑定的键会如实输出两次短按；基础方向键也遵守真实保护规则。
            clock.advance(min(20, max(0, doubleMs - 1)))
            down()
            clock.advance(shortMs)
            up()
            clock.advance(doubleMs)
        }

        activeLayer = recorder.layer
        let actions = recorder.actions
        var descriptions = actions.map { action in
            action == .voice ? "语音输入（仅记录，未连接麦克风）" : ActionSummary.describe(action)
        }
        descriptions.append(contentsOf: recorder.layers.map { layer in
            layer == 0 ? "回到基础模式" : "进入\(modeDisplayName(layer))"
        })
        if descriptions.isEmpty { descriptions = ["此触发未绑定动作"] }
        entries.insert(Entry(key: key, trigger: trigger, actions: actions,
                             layer: activeLayer, summary: descriptions.joined(separator: "；")), at: 0)
        if entries.count > 30 { entries.removeLast(entries.count - 30) }
    }

    private func rebuild() {
        // 丢弃旧时钟及其待触发闭包，旧引擎不会延迟回调到新演练。
        engine = nil
        clock = SimulationClock()
        recorder = SimulationRecorder()
        let currentClock = clock
        engine = MappingEngine.simulation(config: config, runner: recorder, delegate: recorder,
                                          scheduleAfter: { ms, work in currentClock.schedule(ms, work) })
        engine.setActiveProfile(selectedProfile == "global" ? nil : selectedProfile)
        activeLayer = 0
        entries.removeAll()
    }

    private static func encode(_ config: MappingConfig) -> Data? {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        return try? encoder.encode(config)
    }

    /// 确定性回归，不发真实按键，不访问或改写配置文件。
    static func selfCheck() -> Bool {
        var config = MappingConfig()
        config.settings.holdMs = 100
        config.settings.doubleMs = 80
        config.profiles["global"] = [
            "tv": KeyBinding(tap: .layerToggle(2)),
            "left": KeyBinding(tap: .keyStroke(key: "left_arrow", mods: [])),
            "back": KeyBinding(tap: .keyStroke(key: "escape", mods: [])),
            "voice": KeyBinding(tap: .voice),
            "power": KeyBinding(tap: .shell("must-only-be-recorded"), hold: .mouseMode),
            "volUp": KeyBinding(tap: .system("volume_up"), hold: .system("volume_down"),
                                double: .system("mute")),
        ]
        config.profiles["com.openai.codex"] = [
            "left": KeyBinding(tap: .tabJump(dir: -1, index: nil),
                               layers: ["2": .tabJump(dir: -1, index: nil)]),
        ]
        let model = RemoteSimulation(config: config)
        func latest(_ actions: [Action]) -> Bool { model.entries.first?.actions == actions }
        model.simulate(key: .left, trigger: .tap)
        guard latest([.keyStroke(key: "left_arrow", mods: [])]) else { return false }
        model.simulate(key: .back, trigger: .tap)
        guard latest([.keyStroke(key: "delete", mods: [])]) else { return false }
        model.simulate(key: .tv, trigger: .tap)
        guard model.activeLayer == 2 else { return false }
        model.simulate(key: .left, trigger: .tap)
        guard latest([.tabJump(dir: -1, index: nil)]) else { return false }
        model.simulate(key: .tv, trigger: .tap)
        guard model.activeLayer == 0 else { return false }
        model.simulate(key: .tv, trigger: .double)
        guard model.activeLayer == 0, latest([]),
              model.entries.first?.summary == "进入App 控制模式；回到基础模式" else { return false }
        model.simulate(key: .power, trigger: .tap)
        guard latest([.shell("must-only-be-recorded")]) else { return false }
        model.simulate(key: .power, trigger: .hold)
        guard latest([.mouseMode]) else { return false }
        model.simulate(key: .voice, trigger: .tap)
        guard latest([.voice]), model.entries.first?.summary.contains("仅记录") == true else { return false }
        model.simulate(key: .volUp, trigger: .double)
        guard latest([.system("mute")]) else { return false }
        model.simulate(key: .volUp, trigger: .tap)
        guard latest([.system("volume_up")]) else { return false }
        model.simulate(key: .volUp, trigger: .hold)
        guard latest([.system("volume_down")]) else { return false }
        for _ in 0..<35 { model.simulate(key: .back, trigger: .tap) }
        guard model.entries.count == 30, !model.isPressing else { return false }
        model.selectedProfile = "global"
        guard model.entries.isEmpty, model.activeLayer == 0 else { return false }
        model.simulate(key: .tv, trigger: .tap)
        model.update(config: config, profile: "global")
        guard model.activeLayer == 2 else { return false } // 相同配置不抹掉模式。
        model.clear()
        guard model.entries.isEmpty && model.activeLayer == 0 else { return false }
        // 超过旧的 1.5s 阈值也只记录配置的菜单长按，不能重置模拟层或操作真实浮层。
        config.settings.holdMs = 1_600
        config.profiles["global"]?["menu"] = KeyBinding(hold: .overlay("system_menu"))
        model.reset(config: config, profile: "global")
        model.simulate(key: .tv, trigger: .tap)
        guard model.activeLayer == 2 else { return false }
        model.simulate(key: .menu, trigger: .hold)
        guard model.activeLayer == 2, latest([.overlay("system_menu")]),
              model.entries.first?.layer == 2 else { return false }
        // 保持功能层时，电源长按仍只记录鼠标开关；后续按键不混入菜单的延迟动作。
        model.simulate(key: .power, trigger: .hold)
        guard model.activeLayer == 2 && latest([.mouseMode]) else { return false }
        model.simulate(key: .tv, trigger: .tap)
        return model.activeLayer == 0 && latest([])
    }
}

/// 记录器不持有真实 ActionRunner，宏、Shell、鼠标、语音全部只作为数据保存。
private final class SimulationRecorder: ActionRunning, MappingEngineDelegate {
    var actions: [Action] = []
    var layer = 0
    var layers: [Int] = []
    func run(_ action: Action) { actions.append(action) }
    func layerChanged(_ layer: Int) {
        self.layer = layer
        layers.append(layer)
    }
    func mappingLog(_ message: String) {}
}

private final class SimulationClock {
    private var now = 0
    private var sequence = 0
    private var pending: [(at: Int, sequence: Int, work: () -> Void)] = []
    var timeNs: UInt64 { UInt64(max(0, now)).multipliedReportingOverflow(by: 1_000_000).partialValue }

    func schedule(_ ms: Int, _ work: @escaping () -> Void) {
        sequence &+= 1
        pending.append((saturatingAdd(now, max(0, ms)), sequence, work))
    }

    func advance(_ ms: Int) {
        let target = saturatingAdd(now, max(0, ms))
        while let index = pending.indices.filter({ pending[$0].at <= target }).min(by: {
            if pending[$0].at == pending[$1].at { return pending[$0].sequence < pending[$1].sequence }
            return pending[$0].at < pending[$1].at
        }) {
            let item = pending.remove(at: index)
            now = item.at
            item.work()
        }
        now = target
    }

    private func saturatingAdd(_ lhs: Int, _ rhs: Int) -> Int {
        let sum = lhs.addingReportingOverflow(rhs)
        return sum.overflow ? Int.max : sum.partialValue
    }
}
