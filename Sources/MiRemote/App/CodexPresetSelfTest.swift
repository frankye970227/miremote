import Foundation

/// 在真实 MappingEngine 中验证 Codex 的应用覆盖层；记录动作，不发送系统按键。
enum CodexPresetSelfTest {
    private final class Recorder: ActionRunning {
        private let condition = NSCondition()
        private var recorded: [Action] = []

        func run(_ action: Action) {
            condition.lock()
            recorded.append(action)
            condition.broadcast()
            condition.unlock()
        }

        func waitForActions(_ count: Int) -> [Action] {
            condition.lock()
            defer { condition.unlock() }
            let deadline = Date().addingTimeInterval(2)
            while recorded.count < count {
                if !condition.wait(until: deadline) { break }
            }
            return recorded
        }
    }

    private static func key(_ name: String, _ mods: [String] = []) -> Action {
        .keyStroke(key: name, mods: mods)
    }

    private static func actions(profile: String?, keys: [RemoteKey], expectedCount: Int,
                                config: MappingConfig = defaultConfig()) -> [Action] {
        let recorder = Recorder()
        let engine = MappingEngine(config: config, runner: recorder, delegate: nil)
        engine.setActiveProfile(profile)
        for button in keys {
            engine.handle(ButtonEvent(key: button, isDown: true, timeNs: 0))
            engine.handle(ButtonEvent(key: button, isDown: false, timeNs: 0))
        }
        return recorder.waitForActions(expectedCount)
    }

    /// 虚拟时钟只推进长按，不发真实事件；同时验证松开不会补发 Return。
    private static func heldOKActions(profile: String?, config: MappingConfig = defaultConfig()) -> [Action] {
        final class HoldRecorder: ActionRunning {
            var actions: [Action] = []
            func run(_ action: Action) { actions.append(action) }
        }
        let recorder = HoldRecorder()
        var timers: [(Int, () -> Void)] = []
        let engine = MappingEngine.simulation(config: config, runner: recorder, delegate: nil,
                                               scheduleAfter: { ms, work in timers.append((ms, work)) })
        engine.setActiveProfile(profile)
        engine.handle(ButtonEvent(key: .ok, isDown: true, timeNs: 0))
        let due = timers.filter { $0.0 <= config.settings.holdMs }
        timers.removeAll { $0.0 <= config.settings.holdMs }
        due.forEach { $0.1() }
        engine.handle(ButtonEvent(key: .ok, isDown: false,
                                  timeNs: UInt64(config.settings.holdMs) * 1_000_000))
        // 已消费的长按不应在其余定时器里再发普通发送动作。
        timers.forEach { $0.1() }
        return recorder.actions
    }

    static func run() -> Bool {
        var passed = true
        func check(_ result: Bool, _ title: String) {
            print("  \(result ? "ok  " : "FAIL") Codex · \(title)")
            passed = passed && result
        }

        let bundle = "com.openai.codex"
        let config = defaultConfig()
        check(Presets.codexDesktop.bundleID == bundle,
              "应用标识匹配桌面版")

        check(actions(profile: bundle, keys: [.left, .right, .back, .ok], expectedCount: 4)
              == [key("left_arrow"), key("right_arrow"), key("delete"), key("return")],
              "基础态保留光标、删除与确认")

        check(heldOKActions(profile: bundle) == [.system(CodexQueuedMessage.actionName)],
              "长按 OK 仅引导一次，松开不补发普通发送")
        check(heldOKActions(profile: "com.tencent.xinWeChat").isEmpty
              && heldOKActions(profile: nil).isEmpty
              && config.profiles["global"]?["ok"]?.hold == nil,
              "Codex 长按覆盖不改微信与全局")
        let steer = Action.system(CodexQueuedMessage.actionName)
        check((try? JSONEncoder().encode(steer)).flatMap { try? JSONDecoder().decode(Action.self, from: $0) } == steer
              && ActionSummary.describe(steer) == "Codex · 引导排队消息",
              "引导动作保存后可还原，场景配置显示中文名称")

        check(actions(profile: bundle,
                      keys: [.tv, .left, .right, .volDown, .volUp, .up, .down, .ok, .back],
                      expectedCount: 8)
              == [.tabJump(dir: -1, index: nil), .tabJump(dir: 1, index: nil),
                  .tabJump(dir: -1, index: nil), .tabJump(dir: 1, index: nil),
                  key("up_arrow"), key("down_arrow"), key("return"), key("escape")],
              "控制模式切会话、选择和审批按键")

        check(actions(profile: bundle, keys: [.tv, .menu, .home, .power], expectedCount: 3)
              == [key("p", ["left_cmd", "left_shift"]), .focusInput,
                  key("a", ["left_cmd", "left_option"])],
              "覆盖终端通用动作，打开命令菜单与待处理会话")

        check(actions(profile: bundle, keys: [.tv, .tv, .left, .back], expectedCount: 2)
              == [key("left_arrow"), key("delete")],
              "再次按 TV 回到文字输入态")

        check(actions(profile: "example.unconfigured", keys: [.tv, .menu, .home], expectedCount: 2)
              == [key("tab", ["left_shift"]), key("c", ["left_ctrl"])],
              "其他应用保留原有通用控制层")

        let baseKeys = ["home", "menu", "tv"]
        check(baseKeys.allSatisfy { name in
            guard let binding = Presets.codexDesktop.bindings[name] else { return true }
            return binding.tap == nil && binding.hold == nil && binding.double == nil
        } && config.profiles["global"]?["tv"]?.tap == .layerToggle(2),
              "保留全局系统导航和 TV 模式入口")

        var custom = config
        custom.profiles[bundle]?["menu"] = KeyBinding(layers: ["2": key("f13")])
        custom.profiles[bundle]?["ok"]?.hold = .system("mute")
        Presets.apply(Presets.codexDesktop, to: &custom)
        check(actions(profile: bundle, keys: [.tv, .menu], expectedCount: 1, config: custom)
              == [key("f13")],
              "再次导入预设保留用户自定义槽位")
        check(heldOKActions(profile: bundle, config: custom) == [.system("mute")],
              "再次导入预设保留用户自定义长按 OK")

        return passed
    }
}
