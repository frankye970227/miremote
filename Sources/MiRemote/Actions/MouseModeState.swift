import Foundation

/// 鼠标模式的纯状态机。只产出意图，不访问鼠标、剪贴板或真实时钟。
/// 实机不能上报 OK + 方向同按，因此长按 OK 锁定选择，松手后再用方向键拖选。
struct MouseModeState {
    enum Output: Equatable {
        case leftClick, rightClick, leftDown, leftUp
        case selectAll, copy, paste, deleteBackward
    }

    static let holdMs: Int64 = 500
    static let doubleMs: Int64 = 250
    static let directionKeys: Set<RemoteKey> = [.up, .down, .left, .right]
    static let capturedKeys = directionKeys.union([.ok, .menu, .tv, .back])

    private(set) var pressed: [RemoteKey: Int64] = [:]
    private(set) var isSelecting = false
    private(set) var movementStartMs: Int64?
    private(set) var pendingClickDeadline: Int64?
    private var okConsumed = false
    private var okIsSecondClick = false
    private var tvHoldFired = false

    var directions: Set<RemoteKey> { Set(pressed.keys).intersection(Self.directionKeys) }
    var isBusy: Bool { !pressed.isEmpty || isSelecting }

    mutating func handle(_ key: RemoteKey, isDown: Bool, now: Int64) -> [Output] {
        var outputs = advance(to: now)
        guard Self.capturedKeys.contains(key) else { return outputs }
        if isDown {
            guard pressed[key] == nil else { return outputs } // 忽略重复 down
            if key != .ok { flushClick(into: &outputs) }
            if Self.directionKeys.contains(key), directions.isEmpty { movementStartMs = now }
            pressed[key] = now
            switch key {
            case .ok:
                okConsumed = false
                okIsSecondClick = false
                if isSelecting {
                    finishSelection(into: &outputs)
                    okConsumed = true // 本次只松开鼠标左键，绝不追加一次左击
                } else if pendingClickDeadline != nil {
                    pendingClickDeadline = nil
                    okIsSecondClick = true
                }
            case .tv:
                finishSelection(into: &outputs)
                tvHoldFired = false
            case .menu:
                finishSelection(into: &outputs)
                outputs.append(.rightClick)
            case .back:
                finishSelection(into: &outputs)
                outputs.append(.deleteBackward)
            default: break
            }
        } else {
            guard pressed.removeValue(forKey: key) != nil else { return outputs }
            switch key {
            case .ok:
                if !okConsumed {
                    if okIsSecondClick { outputs.append(.selectAll) }
                    else { pendingClickDeadline = now + Self.doubleMs }
                }
                okConsumed = false
                okIsSecondClick = false
            case .tv:
                if !tvHoldFired { outputs.append(.copy) }
                tvHoldFired = false
            default: break
            }
            if directions.isEmpty { movementStartMs = nil }
        }
        return outputs
    }

    /// 生产端每帧调用；handle 也先补跑，避免定时器稍迟时把长按误判成短按。
    mutating func advance(to now: Int64) -> [Output] {
        var outputs: [Output] = []
        if let deadline = pendingClickDeadline, now >= deadline {
            pendingClickDeadline = nil
            outputs.append(.leftClick)
        }
        if let start = pressed[.ok], !okConsumed, now - start >= Self.holdMs {
            pendingClickDeadline = nil
            okIsSecondClick = false
            okConsumed = true
            isSelecting = true
            movementStartMs = directions.isEmpty ? nil : now
            outputs.append(.leftDown)
        }
        if let start = pressed[.tv], !tvHoldFired, now - start >= Self.holdMs {
            tvHoldFired = true
            outputs.append(.paste)
        }
        return outputs
    }

    /// 断连、浮层接管、暂停或退出均清除待执行动作，并至多释放一次左键。
    mutating func reset() -> [Output] {
        let outputs: [Output] = isSelecting ? [.leftUp] : []
        self = Self()
        return outputs
    }

    private mutating func flushClick(into outputs: inout [Output]) {
        if pendingClickDeadline != nil {
            pendingClickDeadline = nil
            outputs.append(.leftClick)
        }
    }

    private mutating func finishSelection(into outputs: inout [Output]) {
        guard isSelecting else { return }
        isSelecting = false
        // 结束后停在选区末端，旧的方向按压不能继续移动。
        for key in Self.directionKeys { pressed.removeValue(forKey: key) }
        movementStartMs = nil
        outputs.append(.leftUp)
    }
}

extension MouseModeState {
    static func selfCheck() -> Bool {
        var passed = true
        func expect(_ value: Bool, _ name: String) {
            if !value { passed = false; print("[MouseModeState] FAIL: \(name)") }
        }
        do {
            var s = Self()
            expect(s.handle(.ok, isDown: true, now: 0).isEmpty, "按下不预先点击")
            expect(s.handle(.ok, isDown: false, now: 30).isEmpty, "等待双击")
            expect(s.advance(to: 279).isEmpty, "双击窗口前不点击")
            expect(s.advance(to: 280) == [.leftClick], "单击只执行一次")
            expect(s.advance(to: 1000).isEmpty, "单击不重复")
        }
        do {
            var s = Self()
            _ = s.handle(.ok, isDown: true, now: 0)
            _ = s.handle(.ok, isDown: false, now: 20)
            expect(s.handle(.ok, isDown: true, now: 150).isEmpty, "第二次按下等待短按完成")
            expect(s.handle(.ok, isDown: false, now: 180) == [.selectAll], "双击只有全选")
            expect(s.advance(to: 2000).isEmpty, "双击没有额外点击")
        }
        do {
            var s = Self()
            _ = s.handle(.ok, isDown: true, now: 0)
            expect(s.advance(to: 499).isEmpty, "长按前不触发")
            expect(s.advance(to: 500) == [.leftDown] && s.isSelecting, "长按进入选择")
            expect(s.advance(to: 900).isEmpty, "左键只按下一次")
            expect(s.handle(.ok, isDown: false, now: 1000).isEmpty && s.isSelecting, "松手后保持选择")
            _ = s.handle(.right, isDown: true, now: 1100)
            expect(s.directions == [.right] && s.movementStartMs == 1100, "独立方向拖选")
            _ = s.handle(.right, isDown: false, now: 1200)
            expect(s.directions.isEmpty && s.isSelecting, "松方向暂停但保留拖选")
            _ = s.handle(.left, isDown: true, now: 1300)
            expect(s.directions == [.left], "可反向调整")
            expect(s.handle(.ok, isDown: true, now: 1400) == [.leftUp], "OK完成只有左键松开")
            expect(!s.isSelecting && s.directions.isEmpty, "完成后停止移动")
            expect(s.handle(.ok, isDown: false, now: 1450).isEmpty, "完成松手不再左击")
            expect(s.advance(to: 2000).isEmpty, "完成无延迟全选或点击")
            _ = s.handle(.ok, isDown: true, now: 2100)
            _ = s.handle(.ok, isDown: false, now: 2150)
            expect(s.advance(to: 2400) == [.leftClick], "下次OK恢复左击")
        }
        do {
            var s = Self()
            _ = s.handle(.ok, isDown: true, now: 0)
            expect(s.handle(.ok, isDown: false, now: 600) == [.leftDown], "定时器晚到仍按长按处理")
            expect(s.handle(.tv, isDown: true, now: 700) == [.leftUp], "复制前先完成选择")
            expect(s.handle(.tv, isDown: false, now: 750) == [.copy], "短按TV复制")
            _ = s.handle(.tv, isDown: true, now: 1000)
            expect(s.advance(to: 1499).isEmpty, "长按TV前不复制")
            expect(s.advance(to: 1500) == [.paste], "TV长按粘贴一次")
            expect(s.handle(.tv, isDown: true, now: 1600).isEmpty, "重复down不重复粘贴")
            expect(s.advance(to: 3000).isEmpty, "一直按住不重复粘贴")
            expect(s.handle(.tv, isDown: false, now: 3100).isEmpty, "粘贴后松手不复制")
        }
        do {
            var s = Self()
            expect(s.handle(.back, isDown: true, now: 0) == [.deleteBackward], "返回只删除")
            expect(s.advance(to: 2000).isEmpty, "返回长按不全选删除")
            _ = s.handle(.back, isDown: false, now: 2100)
            expect(s.handle(.menu, isDown: true, now: 2200) == [.rightClick], "菜单右击")
            expect(s.advance(to: 5000).isEmpty, "菜单长按不触发其他动作")
        }
        do {
            var s = Self()
            _ = s.handle(.ok, isDown: true, now: 0)
            _ = s.advance(to: 500)
            expect(s.reset() == [.leftUp], "重置释放拖拽")
            expect(s.reset().isEmpty, "重复重置不重复释放")
            expect(s.handle(.ok, isDown: false, now: 700).isEmpty, "孤儿松开无动作")
            expect(s.advance(to: 10000).isEmpty, "重置作废定时动作")
            _ = s.handle(.ok, isDown: true, now: 11000)
            _ = s.handle(.ok, isDown: false, now: 11020)
            _ = s.reset()
            expect(s.advance(to: 12000).isEmpty, "退出取消待执行点击")
            _ = s.handle(.tv, isDown: true, now: 13000)
            _ = s.reset()
            expect(s.advance(to: 14000).isEmpty, "退出取消待执行粘贴")
        }
        if passed { print("[MouseModeState] passed") }
        return passed
    }
}
