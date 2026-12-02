import Foundation

/// 编辑页按动作位展示继承关系，并应用基础按键保护；不修改配置或运行中的模式。
enum MappingPresentation {
    enum Slot: Equatable {
        case tap, hold, double, layer(Int)
    }

    struct Value {
        var action: Action?
        var sourceLabel: String
        var isEditable = true
        var explanation: String? = nil
        /// 仅指当前 App 在这个动作位声明了值；显式 Action.none 也算覆盖。
        var hasOverride = false
        var allowsOnlyLayerToggle = false
    }

    static func resolve(in config: MappingConfig, profile: String,
                        key: RemoteKey, slot: Slot) -> Value {
        if slot == .layer(0) { return resolve(in: config, profile: profile, key: key, slot: .tap) }
        let isGlobal = profile == "global"
        let declared = action(in: config.profiles[profile]?[key.rawValue], slot: slot)
        let merged = MappingDetailResolver.binding(in: config, profile: profile, key: key)
        var value = Value(action: action(in: merged, slot: slot),
                          sourceLabel: isGlobal ? "全局默认" : (declared != nil ? "App 专属" : "继承全局"),
                          hasOverride: !isGlobal && declared != nil)

        func fixed(_ action: Action?, _ explanation: String) -> Value {
            var result = value
            result.action = action
            result.sourceLabel = "基础模式固定"
            result.isEditable = false
            result.explanation = explanation
            return result
        }

        // 功能模式中缺少专用动作时，实际引擎使用合并后的原始 tap，
        // 不经过基础模式的方向、Delete 或 Return 保护。
        if case .layer = slot {
            if value.action == nil {
                value.action = merged?.tap
                value.sourceLabel = "沿用短按"
                value.explanation = "此功能模式未单独设置，沿用该 App 合并后的短按动作。"
            }
            return value
        }

        let arrow = arrowName(for: key)
        switch slot {
        case .tap:
            if let arrow {
                return fixed(.keyStroke(key: arrow, mods: []), "基础模式下方向键移动文字光标；可在第二功能模式中设置其他动作。")
            }
            if key == .back {
                return fixed(.keyStroke(key: "delete", mods: []), "基础模式下返回键用于删除文字。")
            }
            if key == .ok {
                if isGlobal {
                    return fixed(.keyStroke(key: "return", mods: []), "全局确认键固定为 Return；可为具体 App 单独设置。")
                }
                // OK 的基础短按只接受 App 的显式覆盖，global.tap 不参与回退。
                value.action = declared ?? .keyStroke(key: "return", mods: [])
                if declared == nil {
                    value.sourceLabel = "默认确认"
                    value.explanation = "未设置 App 专属动作时使用 Return。"
                }
            }
        case .hold:
            if let arrow {
                return fixed(.keyStroke(key: arrow, mods: []), "按住方向键连续移动文字光标，重复速度跟随系统键盘设置。")
            }
            if key == .back {
                let delete: Action = .keyStroke(key: "delete", mods: [])
                let deleteAll: Action = .macro(steps: [
                    .action(.keyStroke(key: "a", mods: ["left_cmd"])), .action(delete),
                ])
                return fixed(config.settings.deleteAllOnHold == true ? deleteAll : delete,
                             "长按删除行为由「通用」中的长按删除全部设置控制。")
            }
        case .double:
            if arrow != nil || key == .back {
                return fixed(nil, "基础模式不使用双击动作，连续按两次会执行两次短按。")
            }
            if key == .ok {
                value.allowsOnlyLayerToggle = true
                value.explanation = "确认键的双击只支持切换功能模式；其他动作在基础模式中不生效。"
                if case .layerToggle = value.action {} else { value.action = nil }
            }
            if config.settings.doubleMs <= 0 {
                value.action = nil
                value.isEditable = false
                value.explanation = "双击识别已关闭；请先在「通用」中设置双击间隔。"
            }
        case .layer:
            break
        }
        return value
    }

    /// 返回清除这个 App 动作位后的真实结果，供「恢复默认」菜单预览。
    static func inherited(in config: MappingConfig, profile: String,
                          key: RemoteKey, slot: Slot) -> Value {
        guard profile != "global" else { return resolve(in: config, profile: profile, key: key, slot: slot) }
        var inheritedConfig = config
        var binding = inheritedConfig.profiles[profile]?[key.rawValue] ?? KeyBinding()
        set(nil, slot: slot, in: &binding)
        inheritedConfig.profiles[profile, default: [:]][key.rawValue] = binding
        return resolve(in: inheritedConfig, profile: profile, key: key, slot: slot)
    }

    /// nil 删除单项覆盖、重新继承；.some(.none) 明确禁止这个动作，不能混用。
    static func set(_ action: Action?, slot: Slot, in binding: inout KeyBinding) {
        switch slot {
        case .tap, .layer(0): binding.tap = action
        case .hold: binding.hold = action
        case .double: binding.double = action
        case .layer(let layer):
            var layers = binding.layers ?? [:]
            layers[String(layer)] = action
            binding.layers = layers.isEmpty ? nil : layers
        }
    }

    private static func action(in binding: KeyBinding?, slot: Slot) -> Action? {
        switch slot {
        case .tap, .layer(0): return binding?.tap
        case .hold: return binding?.hold
        case .double: return binding?.double
        case .layer(let layer): return binding?.layers?[String(layer)]
        }
    }

    private static func arrowName(for key: RemoteKey) -> String? {
        switch key {
        case .up: return "up_arrow"
        case .down: return "down_arrow"
        case .left: return "left_arrow"
        case .right: return "right_arrow"
        default: return nil
        }
    }

    /// 与真实 MappingEngine 的无副作用演练交叉验证，而非只重复解析算法。
    @MainActor
    static func selfCheck() -> Bool {
        let app = "test.mapping-presentation"
        let globalTap: Action = .system("volume_up")
        let appTap: Action = .keyStroke(key: "return", mods: ["left_cmd"])
        let inheritedHold: Action = .system("mute")
        var config = MappingConfig()
        config.settings.holdMs = 100
        config.settings.doubleMs = 80
        config.profiles["global"] = [
            "power": KeyBinding(tap: globalTap, hold: inheritedHold, double: .system("volume_down"),
                                layers: ["2": .system("play_pause")]),
            "ok": KeyBinding(tap: .shell("must-not-run"), double: .layerToggle(2)),
            "tv": KeyBinding(tap: .layerToggle(2)),
            "left": KeyBinding(tap: .shell("must-not-run"), hold: .shell("must-not-run")),
            "back": KeyBinding(tap: .shell("must-not-run"), hold: .shell("must-not-run")),
        ]
        config.profiles[app] = ["power": KeyBinding(hold: Action.none), "ok": KeyBinding()]
        let simulation = RemoteSimulation(config: config, profile: app)
        func observed(_ key: RemoteKey, _ trigger: RemoteSimulation.Trigger,
                      profile: String = "test.mapping-presentation", layer: Int = 0) -> [Action] {
            simulation.reset(config: config, profile: profile)
            if layer != 0 { simulation.simulate(key: .tv, trigger: .tap) }
            simulation.simulate(key: key, trigger: trigger)
            return simulation.entries.first?.actions ?? []
        }
        func value(_ key: RemoteKey, _ slot: Slot, profile: String = "test.mapping-presentation") -> Value {
            resolve(in: config, profile: profile, key: key, slot: slot)
        }

        let inheritedTap = value(.power, .tap)
        guard inheritedTap.action == globalTap, inheritedTap.sourceLabel == "继承全局",
              !inheritedTap.hasOverride, observed(.power, .tap) == [globalTap],
              value(.power, .hold).action == Action.none,
              value(.power, .hold).hasOverride, observed(.power, .hold) == [Action.none],
              inherited(in: config, profile: app, key: .power, slot: .hold).action == inheritedHold
        else { return false }
        var binding = config.profiles[app]!["power"]!
        set(nil, slot: .hold, in: &binding)
        config.profiles[app]?["power"] = binding
        guard binding.hold == nil, value(.power, .hold).action == inheritedHold,
              observed(.power, .hold) == [inheritedHold] else { return false }

        // 全局 OK 自定义被保护；App 清除覆盖后也不能错误显示全局 OK 的值。
        let enter: Action = .keyStroke(key: "return", mods: [])
        guard value(.ok, .tap, profile: "global").action == enter,
              !value(.ok, .tap, profile: "global").isEditable,
              observed(.ok, .tap, profile: "global") == [enter],
              value(.ok, .tap).action == enter, observed(.ok, .tap) == [enter] else { return false }
        config.profiles[app]?["ok"]?.tap = appTap
        guard value(.ok, .tap).action == appTap, observed(.ok, .tap) == [appTap] else { return false }
        config.profiles[app]?["ok"]?.tap = Action.none
        guard value(.ok, .tap).action == Action.none, observed(.ok, .tap) == [Action.none],
              inherited(in: config, profile: app, key: .ok, slot: .tap).action == enter else { return false }

        for key in [RemoteKey.up, .down, .left, .right, .back] {
            config.profiles[app]?[key.rawValue] = KeyBinding(tap: appTap, double: .system("mute"))
            let actual = value(key, .tap)
            guard !actual.isEditable, let action = actual.action,
                  observed(key, .tap) == [action], value(key, .double).action == nil,
                  observed(key, .double) == [action, action] else { return false }
        }
        config.settings.deleteAllOnHold = true
        guard let deleteAll = value(.back, .hold).action,
              !value(.back, .hold).isEditable, observed(.back, .hold) == [deleteAll] else { return false }
        guard value(.ok, .double).allowsOnlyLayerToggle,
              value(.ok, .double).action == .layerToggle(2) else { return false }
        simulation.reset(config: config, profile: app)
        simulation.simulate(key: .ok, trigger: .double)
        guard simulation.activeLayer == 2 else { return false }
        config.profiles[app]?["ok"]?.double = .system("mute")
        guard value(.ok, .double).action == nil else { return false }

        guard value(.power, .layer(2)).action == .system("play_pause"),
              observed(.power, .tap, layer: 2) == [.system("play_pause")] else { return false }
        config.profiles[app]?["power"]?.layers = ["2": Action.none]
        guard value(.power, .layer(2)).action == Action.none,
              observed(.power, .tap, layer: 2) == [Action.none] else { return false }
        config.profiles["global"]?["power"]?.layers = nil
        binding = config.profiles[app]!["power"]!
        set(nil, slot: .layer(2), in: &binding)
        config.profiles[app]?["power"] = binding
        guard binding.layers == nil, value(.power, .layer(2)).action == globalTap,
              value(.power, .layer(2)).sourceLabel == "沿用短按",
              observed(.power, .tap, layer: 2) == [globalTap] else { return false }

        // 实机基础方向长按由原生改写保留 autorepeat，不进入映射 hold。
        final class Recorder: ActionRunning { func run(_ action: Action) {} }
        let engine = MappingEngine.simulation(config: config, runner: Recorder(), delegate: nil,
                                              scheduleAfter: { _, _ in })
        engine.setActiveProfile(app)
        for key in [RemoteKey.up, .down, .left, .right] {
            guard !value(key, .hold).isEditable,
                  case .rewrite = KeyRemapper.directionVerdict(key: key, isRepeat: true, route: engine.tapRoute)
            else { return false }
        }
        return true
    }
}
