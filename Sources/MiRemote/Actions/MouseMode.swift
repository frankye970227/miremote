import AppKit
import CoreGraphics
import os

/// 方向移动；OK 单击左击/双击全选/长按锁定拖选；菜单右击；TV 复制/粘贴；返回删除。
/// 电源长按仍通过 MappingEngine 的 mouse_mode 动作切换，其余键沿用原映射。
final class MouseMode: @unchecked Sendable {
    static let shared = MouseMode()
    static let baseSpeed = 4.0
    static let maxSpeed = 40.0
    static let rampSeconds = 1.5
    static let idleSeconds = 20

    static func speed(afterSeconds t: Double) -> Double {
        if t <= 0 { return baseSpeed }
        if t >= rampSeconds { return maxSpeed }
        return baseSpeed + (maxSpeed - baseSpeed) * (t / rampSeconds)
    }

    static func delta(dirs: Set<RemoteKey>, speed: Double) -> (dx: Double, dy: Double) {
        var dx = 0.0, dy = 0.0
        if dirs.contains(.left) { dx -= 1 }
        if dirs.contains(.right) { dx += 1 }
        if dirs.contains(.up) { dy -= 1 }
        if dirs.contains(.down) { dy += 1 }
        return (dx * speed, dy * speed)
    }

    private let q = DispatchQueue(label: "com.miremote.mousemode")
    private var active = false
    private var timer: DispatchSourceTimer?
    private var state = MouseModeState()
    private var suppressedReleases: Set<RemoteKey> = []
    private var lastActivityMs: Int64 = 0
    private var clickPosition = CGPoint.zero
    private let source = CGEventSource(stateID: .combinedSessionState)
    // TapEngine 热路径不跨队列同步；UI 同时读取选择态。
    private let flags = OSAllocatedUnfairLock(initialState: (active: false, selecting: false))
    var isActive: Bool { flags.withLock { $0.active } }
    var isSelecting: Bool { flags.withLock { $0.selecting } }
    private var nowMs: Int64 { Int64(DispatchTime.now().uptimeNanoseconds / 1_000_000) }

    func toggle() {
        q.sync { active ? deactivateLocked() : activateLocked() }
    }

    func deactivate() {
        q.sync { deactivateLocked() }
    }

    /// 设备断连、睡眠、浮层接管等可能截走 keyUp 的路径：释放拖拽并取消在途动作。
    /// 保留模式开关，避免打开浮层后鼠标模式自行改变。
    func resetInputState() {
        q.sync { resetLocked() }
    }

    func handle(key: RemoteKey, isDown: Bool) -> Bool {
        q.sync {
            // 模式关闭时仍吞掉此前已接管按压的松开，避免进入普通映射产生孤儿事件。
            if suppressedReleases.contains(key) {
                suppressedReleases.remove(key)
                if !isDown { return true }
            }
            guard active else { return false }
            let now = nowMs
            lastActivityMs = now
            guard MouseModeState.capturedKeys.contains(key) else {
                // Home/电源等仍走原映射，但不能把按住的鼠标左键带入调度中心或其他操作。
                if isDown { resetLocked() }
                return false
            }
            // 先结算到期的旧点击，再记录新按压位置，避免窗口边界处点击错位。
            emit(state.advance(to: now))
            if key == .ok, isDown, state.pressed[.ok] == nil,
               !state.isSelecting, state.pendingClickDeadline == nil {
                clickPosition = CGEvent(source: nil)?.location ?? .zero
            }
            emit(state.handle(key, isDown: isDown, now: now))
            publishFlags()
            return true
        }
    }

    private func activateLocked() {
        resetLocked()
        active = true
        lastActivityMs = nowMs
        publishFlags()
        let t = DispatchSource.makeTimerSource(queue: q)
        t.schedule(deadline: .now(), repeating: .milliseconds(16), leeway: .milliseconds(2))
        t.setEventHandler { [weak self] in self?.tick() }
        t.resume()
        timer = t
        NSLog("[MouseMode] 进入鼠标模式")
    }

    private func resetLocked() {
        suppressedReleases.formUnion(state.pressed.keys)
        emit(state.reset())
        lastActivityMs = nowMs
        publishFlags()
    }

    private func deactivateLocked() {
        let wasActive = active
        resetLocked()
        active = false
        timer?.cancel()
        timer = nil
        publishFlags()
        if wasActive { NSLog("[MouseMode] 退出鼠标模式") }
    }

    private func publishFlags() {
        flags.withLock { $0 = (active, state.isSelecting) }
    }

    private func tick() {
        guard active else { return }
        let now = nowMs
        emit(state.advance(to: now))
        publishFlags()
        if state.isBusy { lastActivityMs = now }
        else if now - lastActivityMs >= Int64(Self.idleSeconds * 1000) {
            deactivateLocked()
            return
        }
        guard let start = state.movementStartMs, !state.directions.isEmpty else { return }
        let elapsed = Double(now - start) / 1000
        // 选区精调使用较慢速度，避免按住后跨过整段文字。
        let speed = state.isSelecting ? min(8, 2 + max(0, elapsed) * 4) : Self.speed(afterSeconds: elapsed)
        let (dx, dy) = Self.delta(dirs: state.directions, speed: speed)
        guard dx != 0 || dy != 0 else { return }
        let cur = CGEvent(source: nil)?.location ?? .zero
        let bounds = CGDisplayBounds(CGMainDisplayID())
        let p = CGPoint(x: min(max(cur.x + dx, bounds.minX), bounds.maxX - 1),
                        y: min(max(cur.y + dy, bounds.minY), bounds.maxY - 1))
        CGWarpMouseCursorPosition(p)
        postMouse(state.isSelecting ? .leftMouseDragged : .mouseMoved, at: p)
    }

    private func emit(_ outputs: [MouseModeState.Output]) {
        for output in outputs {
            switch output {
            case .leftClick:
                postMouse(.leftMouseDown, at: clickPosition)
                postMouse(.leftMouseUp, at: clickPosition)
            case .rightClick:
                let p = CGEvent(source: nil)?.location ?? .zero
                postMouse(.rightMouseDown, at: p)
                postMouse(.rightMouseUp, at: p)
            case .leftDown: postMouse(.leftMouseDown)
            case .leftUp: postMouse(.leftMouseUp)
            case .selectAll: postKey(0, command: true)
            case .copy: postKey(8, command: true)
            case .paste: postKey(9, command: true)
            case .deleteBackward: postKey(51, command: false)
            }
        }
    }

    private func postMouse(_ type: CGEventType, at position: CGPoint? = nil) {
        let p = position ?? CGEvent(source: nil)?.location ?? .zero
        let button: CGMouseButton = (type == .rightMouseDown || type == .rightMouseUp) ? .right : .left
        guard let event = CGEvent(mouseEventSource: source, mouseType: type,
                                  mouseCursorPosition: p, mouseButton: button) else { return }
        // 遥控器双击被解释为全选，系统鼠标事件始终为单次点击/一次拖拽。
        event.setIntegerValueField(.mouseEventClickState, value: 1)
        event.post(tap: .cghidEventTap)
    }

    private func postKey(_ code: CGKeyCode, command: Bool) {
        guard let down = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: true),
              let up = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: false) else { return }
        if command {
            let flags = CGEventFlags(rawValue: CGEventFlags.maskCommand.rawValue | 0x08)
            down.flags = flags
            up.flags = flags
        }
        down.post(tap: .cghidEventTap)
        up.post(tap: .cghidEventTap)
    }
}
