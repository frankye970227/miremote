import Foundation

/// 体检的按键通道判定只使用对应健康源；蓝牙和权限另有检查项。
enum HealthCheckAssessment {
    enum ChannelState: Equatable {
        case notRunning, disabled, suspended, unavailable
        case mappingUnknown, mappingMissing, ready
    }

    static func channel(started: Bool, sources: HealthSources?) -> ChannelState {
        guard started, let sources else { return .notRunning }
        guard sources.keysEnabled else { return .disabled }
        if sources.suspended { return .suspended }
        guard sources.tapAlive else { return .unavailable }
        if sources.mappingQueryFailed { return .mappingUnknown }
        return sources.mappingInstalled ? .ready : .mappingMissing
    }

    /// 回归：整体降级不能被误写成通道断开，主动暂停也不是故障。
    static func selfCheck() -> Bool {
        var sources = HealthSources()
        guard channel(started: false, sources: sources) == .notRunning,
              channel(started: true, sources: nil) == .notRunning,
              channel(started: true, sources: sources) == .disabled else { return false }
        sources.keysEnabled = true
        guard channel(started: true, sources: sources) == .unavailable else { return false }
        sources.suspended = true
        guard channel(started: true, sources: sources) == .suspended else { return false }
        sources.suspended = false
        sources.tapAlive = true
        guard channel(started: true, sources: sources) == .mappingMissing else { return false }
        sources.mappingQueryFailed = true
        guard channel(started: true, sources: sources) == .mappingUnknown else { return false }
        sources.mappingQueryFailed = false
        sources.mappingInstalled = true
        // 这些故障分别在权限/连接项呈现，不能推断 tap 已断开。
        sources.bleConnected = false
        sources.accessibilityGranted = false
        sources.inputMonitoringGranted = false
        return channel(started: true, sources: sources) == .ready
    }
}
