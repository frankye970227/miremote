import Foundation
import AppKit
import CoreBluetooth

/// 到货前检查：只读查询，不能复用会清理 hidutil 的 --doctor。
/// 不构造 AppServices/CBCentralManager，不申请权限，不创建或迁移配置。
enum Preflight {
    enum ConfigurationState {
        case defaults
        case valid
        case invalid
    }

    struct Snapshot {
        var customConfig: Bool
        var configuration: ConfigurationState
        var accessibility: EnvCheckState
        var inputMonitoring: EnvCheckState
        var remoteConnected: Bool
        var vendorID: Int
        var productID: Int
        var bluetoothAuthorization: CBManagerAuthorization
        var voiceDeviceName: String
        var voiceOutputAvailable: Bool
        var voiceInputAvailable: Bool
        var codexInstalled: Bool
        var codexProfileConfigured: Bool

        /// 退出码只反映配置和按键权限；未到货、可选语音不算故障。
        var exitCode: Int32 {
            if case .invalid = configuration { return 2 }
            return accessibility == .granted && inputMonitoring == .granted ? 0 : 1
        }

        func lines() -> [String] {
            var result = [
                "MiRemote 到货前检查（只读）",
                "设备：小米蓝牙遥控器 2 Pro · VID \(vendorID) / PID \(productID)",
                "",
                "配置与 AI 编程",
            ]
            switch configuration {
            case .defaults:
                result.append("[待创建] 配置文件尚不存在，将使用内置默认；本次未创建文件")
            case .valid:
                result.append("[正常] 配置文件可解析；本次未迁移、保存或启用配置")
            case .invalid:
                result.append("[需处理] 配置不可读取、格式无效或版本不受支持；请检查文件，本次未覆盖")
            }
            result.append(customConfig ? "配置来源：指定文件" : "配置来源：默认位置")
            result.append(codexInstalled
                ? "[正常] 已找到 Codex 应用（com.openai.codex）"
                : "[提示] 未找到 Codex 应用（com.openai.codex），不影响其他应用的按键映射")
            if codexProfileConfigured, case .defaults = configuration {
                result.append("[内置] 默认配置包含 Codex 专属键位；尚未写入或启用，实际效果仍需验证")
            } else {
                result.append(codexProfileConfigured
                    ? "[已配置] 存在 Codex 专属键位；实际焦点与快捷键效果仍需验证"
                    : "[提示] 未配置 Codex 专属键位，将继承全局映射")
            }

            result += ["", "按键所需权限（当前检查进程）"]
            result.append(permissionLine("辅助功能", state: accessibility))
            result.append(permissionLine("输入监控", state: inputMonitoring))
            result.append("权限属于当前二进制；打包后的 App 需在系统设置中单独核对。")

            result += ["", "遥控器与待实测项目"]
            result.append(remoteConnected
                ? "[已检测到] 匹配的 HID 设备已连接；尚不能据此证明每个按键或麦克风正常"
                : "[待到货/连接] 未检测到匹配的 HID 设备；到货前属于正常待验证状态")
            result.append("[待实测] 蓝牙配对、13 键与长按、断线重连、退出后键位恢复")

            result += ["", "可选：遥控器语音输入"]
            switch bluetoothAuthorization {
            case .allowedAlways:
                result.append("[已授权] 蓝牙访问；本次未扫描或连接")
            case .denied, .restricted:
                result.append("[待授权] 蓝牙访问尚不可用；只影响本工具的遥控器语音通道")
            case .notDetermined:
                result.append("[待授权] 蓝牙权限尚未请求；本次未触发授权弹窗")
            @unknown default:
                result.append("[待核对] 系统未返回可识别的蓝牙权限状态")
            }
            let voiceDeviceAvailable = voiceOutputAvailable && voiceInputAvailable
            result.append(voiceDeviceAvailable
                ? "[正常] 指定的虚拟声卡同时存在输入与输出通道"
                : "[可选待准备] 指定的虚拟声卡缺少\(missingAudioChannels)；按键功能不受影响")
            result.append("[待实测] 遥控器麦克风 → 虚拟声卡 → 输入法/听写工具 → Codex 输入框")
            result.append("本次未安装驱动、切换默认麦克风、发送按键或修改 hidutil 映射。")

            result.append("")
            switch exitCode {
            case 2:
                result.append("结果：请先处理配置文件；硬件与语音仍需到货后验证。")
            case 1:
                result.append("结果：按键权限待准备；硬件未到不计为故障，语音为可选项。")
            default:
                result.append("结果：当前按键权限已具备；完整可用性仍需到货后实测。")
            }
            return result
        }

        private var missingAudioChannels: String {
            if !voiceOutputAvailable && !voiceInputAvailable { return "输入与输出通道" }
            return voiceOutputAvailable ? "输入通道" : "输出通道"
        }

        private func permissionLine(_ name: String, state: EnvCheckState) -> String {
            switch state {
            case .granted: return "[已授权] \(name)"
            case .denied: return "[待授权] \(name)：系统设置 → 隐私与安全性 → \(name)"
            case .unknown: return "[待授权] \(name)：系统尚未记录授权，本次未请求"
            }
        }
    }

    /// 与 ConfigStore.defaultURL 不同，这里仅拼路径，不创建目录。
    static func defaultConfigURL() -> URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/MiRemote/config.json")
    }

    static func capture(configPath: String? = nil) -> Snapshot {
        let url = configPath.map { URL(fileURLWithPath: $0) } ?? defaultConfigURL()
        let config: MappingConfig?
        let configuration: ConfigurationState
        if FileManager.default.fileExists(atPath: url.path) {
            config = (try? Data(contentsOf: url)).flatMap(decodeConfiguration)
            configuration = config == nil ? .invalid : .valid
        } else {
            // 显式指定的配置缺失应报告错误，不能冒充已使用该文件。
            configuration = configPath == nil ? .defaults : .invalid
            config = configPath == nil ? defaultConfig() : nil
        }
        let vendorID = config?.settings.remoteVendorID ?? RemoteIdentity.defaultVendorID
        let productID = config?.settings.remoteProductID ?? RemoteIdentity.defaultProductID
        let voiceDeviceName = config?.settings.voiceOutputDevice ?? "BlackHole 2ch"
        return Snapshot(
            customConfig: configPath != nil,
            configuration: configuration,
            accessibility: EnvironmentCheck.accessibility().state,
            inputMonitoring: EnvironmentCheck.inputMonitoring().state,
            remoteConnected: EnvironmentCheck.remoteConnected(vendorID: vendorID, productID: productID).state == .granted,
            vendorID: vendorID,
            productID: productID,
            bluetoothAuthorization: CBManager.authorization,
            voiceDeviceName: voiceDeviceName,
            voiceOutputAvailable: !voiceDeviceName.isEmpty && AudioBridge.listOutputDevices().contains { $0.hasPrefix(voiceDeviceName) },
            voiceInputAvailable: !voiceDeviceName.isEmpty && DefaultInput.findInputDevice(named: voiceDeviceName) != nil,
            codexInstalled: NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.openai.codex") != nil,
            codexProfileConfigured: config?.profiles["com.openai.codex"] != nil)
    }

    private static func decodeConfiguration(_ data: Data) -> MappingConfig? {
        guard let config = try? JSONDecoder().decode(MappingConfig.self, from: data),
              (1...MappingConfig.currentVersion).contains(config.version) else { return nil }
        return config
    }

    @discardableResult
    static func run(configPath: String? = nil) -> Int32 {
        let report = capture(configPath: configPath)
        report.lines().forEach { print($0) }
        return report.exitCode
    }

    /// 纯报告/判定测试，不读真实权限，不扫描硬件，不写配置。
    static func selfCheck() -> Bool {
        var ready = Snapshot(
            customConfig: true, configuration: .valid,
            accessibility: .granted, inputMonitoring: .granted,
            remoteConnected: false,
            vendorID: RemoteIdentity.defaultVendorID, productID: RemoteIdentity.defaultProductID,
            bluetoothAuthorization: .notDetermined,
            voiceDeviceName: "BlackHole 2ch", voiceOutputAvailable: false, voiceInputAvailable: false,
            codexInstalled: true, codexProfileConfigured: false)
        let pendingHardware = ready.lines().joined(separator: "\n")
        guard ready.exitCode == 0,
              pendingHardware.contains("配置来源：指定文件"),
              pendingHardware.contains("待到货/连接"),
              pendingHardware.contains("完整可用性仍需到货后实测"),
              pendingHardware.contains("可选待准备"),
              !pendingHardware.contains(ready.voiceDeviceName),
              !pendingHardware.contains("全部检查通过") else { return false }
        ready.remoteConnected = true
        guard ready.lines().contains(where: { $0.contains("尚不能据此证明每个按键或麦克风正常") }) else { return false }
        ready.inputMonitoring = .unknown
        guard ready.exitCode == 1 else { return false }
        ready.accessibility = .denied
        guard ready.exitCode == 1 else { return false }
        ready.configuration = .invalid
        guard ready.exitCode == 2 else { return false }
        guard decodeConfiguration(Data("not json".utf8)) == nil,
              let encoded = try? JSONEncoder().encode(MappingConfig()),
              decodeConfiguration(encoded) != nil else { return false }
        var unsupported = MappingConfig()
        unsupported.version = MappingConfig.currentVersion + 1
        guard let futureData = try? JSONEncoder().encode(unsupported),
              decodeConfiguration(futureData) == nil else { return false }
        ready.configuration = .defaults
        ready.codexProfileConfigured = true
        guard ready.lines().contains(where: { $0.contains("本次未创建文件") }),
              ready.lines().contains(where: { $0.contains("默认配置包含 Codex 专属键位") }) else { return false }
        ready.voiceInputAvailable = true
        guard ready.lines().contains(where: { $0.contains("缺少输出通道") }) else { return false }
        ready.voiceOutputAvailable = true
        guard ready.lines().contains(where: { $0.contains("同时存在输入与输出通道") }) else { return false }
        return true
    }
}
