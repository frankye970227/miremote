import Foundation

/// 只验证微信语音配置、继承与模式隔离，不切输入法、不发快捷键、不访问麦克风。
enum WeChatVoiceSelfTest {
    static func selfCheck() -> Bool {
        let preset = VoiceTriggerConfig.weChatPTT
        guard preset.keyName == "left_ctrl", preset.mode == .hold, preset.isWeChat,
              VoiceTriggerConfig.keyTable[preset.keyName] != nil,
              VoiceTriggerConfig() == preset,
              VoiceTriggerRouting.resolve(nil, bundleID: nil) == preset,
              VoiceTriggerRouting.resolve(defaultConfig().voiceProfiles, bundleID: "com.openai.codex") == preset
        else { return false }

        let rule = VoiceTriggerRule(keyName: preset.keyName, mode: preset.mode.rawValue,
                                    imeBundlePrefix: preset.imeBundlePrefix)
        guard let encoded = try? JSONEncoder().encode(rule),
              let decoded = try? JSONDecoder().decode(VoiceTriggerRule.self, from: encoded),
              decoded == rule else { return false }

        let standalone = VoiceTriggerRule(keyName: "f13", mode: "tap", imeBundlePrefix: nil)
        let rules = ["global": decoded, "com.example.writer": standalone]
        guard VoiceTriggerRouting.resolve(rules, bundleID: "com.openai.codex") == preset,
              VoiceTriggerRouting.resolve(rules, bundleID: nil) == preset,
              VoiceTriggerRouting.resolve(rules, bundleID: "com.example.writer")
                == VoiceTriggerConfig(keyName: "f13", mode: .tap, imeBundlePrefix: nil)
        else { return false }

        let legacy = Data(#"{"keyName":"right_option","mode":"hold","imeBundlePrefix":"com.bytedance.inputmethod"}"#.utf8)
        guard let oldRule = try? JSONDecoder().decode(VoiceTriggerRule.self, from: legacy),
              VoiceTriggerRouting.resolve(["global": oldRule], bundleID: nil)
                == VoiceTriggerConfig(keyName: "right_option", mode: .hold,
                                      imeBundlePrefix: "com.bytedance.inputmethod") else { return false }

        let remote = VoiceBridgeApp.sessionPlan(forwardRemoteAudio: true, switchInput: true, trigger: true)
        let mac = VoiceBridgeApp.sessionPlan(forwardRemoteAudio: false, switchInput: false, trigger: true)
        let off = VoiceBridgeApp.sessionPlan(forwardRemoteAudio: false, switchInput: false, trigger: false)
        guard remote.forwardRemoteAudio, remote.switchInput, remote.trigger,
              !mac.forwardRemoteAudio, !mac.switchInput, mac.trigger,
              !off.forwardRemoteAudio, !off.switchInput, !off.trigger else { return false }
        // 防止未来复用调用漏改 switchInput：禁用遥控音频时不得把系统输入切到 BlackHole。
        let noForward = VoiceBridgeApp.sessionPlan(forwardRemoteAudio: false, switchInput: true, trigger: true)
        guard !noForward.switchInput, noForward.trigger else { return false }
        // CLI --no-switch-input 和不触发识别的纯音频监听仍转发遥控音频。
        let cliMonitor = VoiceBridgeApp.sessionPlan(switchInput: false, trigger: false)
        let cliTrigger = VoiceBridgeApp.sessionPlan(switchInput: false, trigger: true)
        guard cliMonitor.forwardRemoteAudio, !cliMonitor.switchInput, !cliMonitor.trigger,
              cliTrigger.forwardRemoteAudio, !cliTrigger.switchInput, cliTrigger.trigger else { return false }
        // 即使旧还原任务已开始执行，锁内代际检查也必须拒绝它影响新会话。
        var restoreGeneration = DefaultInput.RestoreGeneration()
        let oldSession = restoreGeneration.advance()
        guard restoreGeneration.accepts(oldSession) else { return false }
        let newSession = restoreGeneration.advance()
        guard !restoreGeneration.accepts(oldSession), restoreGeneration.accepts(newSession) else { return false }
        _ = restoreGeneration.advance()
        guard !restoreGeneration.accepts(newSession) else { return false }
        return true
    }
}
