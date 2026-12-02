import AppKit
import ApplicationServices

/// 只按下当前 Codex 窗口中唯一可见的排队消息「引导」按钮。
/// 不读取消息正文，不切换窗口，不用发送快捷键或坐标点击代替 AXPress。
enum CodexQueuedMessage {
    static let actionName = "codex_steer_queued"
    private static let maxNodes = 2500
    private static let maxDepth = 14

    static func isCodex(bundleID: String?) -> Bool {
        bundleID == "com.openai.codex"
    }

    static func matchesButton(role: String?, title: String?, description: String?) -> Bool {
        guard role == "AXButton" else { return false }
        let labels: [String] = [title, description].compactMap { $0 }
        return labels.contains("引导") || labels.contains("Steer")
    }

    static func isVisible(hidden: Bool?, visible: Bool?, frame: CGRect?, windowFrame: CGRect?) -> Bool {
        guard hidden != true, visible != false, let frame, let windowFrame,
              frame.width > 0, frame.height > 0,
              windowFrame.width > 0, windowFrame.height > 0,
              [frame.minX, frame.minY, frame.maxX, frame.maxY,
               windowFrame.minX, windowFrame.minY, windowFrame.maxX, windowFrame.maxY]
                .allSatisfy({ $0.isFinite }) else { return false }
        return windowFrame.intersects(frame)
    }

    /// 可见同名按钮不止一个时，不替用户选择哪条排队消息；未知启用状态也拒绝。
    static func canPress(candidateCount: Int, enabled: Bool?) -> Bool {
        candidateCount == 1 && enabled == true
    }

    static func perform() {
        guard AXIsProcessTrusted(),
              let frontmost = NSWorkspace.shared.frontmostApplication,
              isCodex(bundleID: frontmost.bundleIdentifier) else {
            log("引导未执行：需要 Codex 位于前台并已授予辅助功能权限。")
            return
        }
        let pid = frontmost.processIdentifier
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.15)
        AXUIElementSetAttributeValue(app, "AXManualAccessibility" as CFString, kCFBooleanTrue)
        AXUIElementSetAttributeValue(app, "AXEnhancedUserInterface" as CFString, kCFBooleanTrue)
        guard let window = elementAttribute(app, kAXFocusedWindowAttribute as CFString),
              boolAttribute(window, kAXMinimizedAttribute as CFString) != true,
              let windowFrame = frame(of: window),
              let button = findUniqueButton(in: window, windowFrame: windowFrame) else {
            log("引导未执行：未找到唯一可见的排队消息引导按钮。")
            return
        }

        // 遍历期间可发生窗口切换或按钮变成不可用；按下之前重新检查所有目标条件。
        guard currentWindowMatches(app: app, window: window, pid: pid),
              matchesButton(role: stringAttribute(button, kAXRoleAttribute as CFString),
                            title: stringAttribute(button, kAXTitleAttribute as CFString),
                            description: stringAttribute(button, kAXDescriptionAttribute as CFString)),
              canPress(candidateCount: 1,
                       enabled: boolAttribute(button, kAXEnabledAttribute as CFString)),
              isVisible(hidden: boolAttribute(button, "AXHidden" as CFString),
                        visible: boolAttribute(button, "AXVisible" as CFString),
                        frame: frame(of: button), windowFrame: frame(of: window)),
              currentWindowMatches(app: app, window: window, pid: pid) else {
            log("引导未执行：前台窗口、按钮或启用状态已改变。")
            return
        }
        let result = AXUIElementPerformAction(button, kAXPressAction as CFString)
        log(result == .success ? "已按下 Codex 排队消息引导按钮。" : "引导未执行：按钮不支持本次辅助功能操作。")
    }

    private static func currentWindowMatches(app: AXUIElement, window: AXUIElement, pid: pid_t) -> Bool {
        guard let current = NSWorkspace.shared.frontmostApplication,
              isCodex(bundleID: current.bundleIdentifier), current.processIdentifier == pid,
              let focusedWindow = elementAttribute(app, kAXFocusedWindowAttribute as CFString),
              boolAttribute(window, kAXMinimizedAttribute as CFString) != true else { return false }
        return CFEqual(window, focusedWindow)
    }

    private static func findUniqueButton(in window: AXUIElement, windowFrame: CGRect) -> AXUIElement? {
        var queue: [(AXUIElement, Int)] = [(window, 0)]
        var head = 0
        var candidates: [AXUIElement] = []
        let deadline = Date().addingTimeInterval(2)
        while head < queue.count {
            // 超出边界即拒绝，不能在尚未完整搜索时宣称候选唯一。
            guard head < maxNodes, Date() < deadline else { return nil }
            let (element, depth) = queue[head]
            head += 1
            AXUIElementSetMessagingTimeout(element, 0.15)
            let hidden = boolAttribute(element, "AXHidden" as CFString)
            let visible = boolAttribute(element, "AXVisible" as CFString)
            if hidden == true || visible == false { continue }

            // 非按钮只读取结构、角色与可见性，不读取文本值、标题或描述。
            if stringAttribute(element, kAXRoleAttribute as CFString) == "AXButton",
               matchesButton(role: "AXButton",
                             title: stringAttribute(element, kAXTitleAttribute as CFString),
                             description: stringAttribute(element, kAXDescriptionAttribute as CFString)),
               isVisible(hidden: hidden, visible: visible,
                         frame: frame(of: element), windowFrame: windowFrame) {
                // 同名但 disabled 的按钮也计入歧义，避免替用户挑选其中一条。
                candidates.append(element)
                if candidates.count > 1 { return nil }
            }

            var childrenRef: CFTypeRef?
            let result = AXUIElementCopyAttributeValue(element, kAXChildrenAttribute as CFString, &childrenRef)
            if result == .attributeUnsupported || result == .noValue { continue }
            guard result == .success, let children = childrenRef as? [AXUIElement] else { return nil }
            guard children.isEmpty || depth < maxDepth,
                  queue.count + children.count <= maxNodes else { return nil }
            for child in children { queue.append((child, depth + 1)) }
        }
        guard Date() < deadline, let button = candidates.first,
              canPress(candidateCount: candidates.count,
                       enabled: boolAttribute(button, kAXEnabledAttribute as CFString)) else { return nil }
        return button
    }

    private static func elementAttribute(_ element: AXUIElement, _ name: CFString) -> AXUIElement? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, name, &value) == .success,
              let value, CFGetTypeID(value) == AXUIElementGetTypeID() else { return nil }
        return (value as! AXUIElement)
    }

    private static func stringAttribute(_ element: AXUIElement, _ name: CFString) -> String? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, name, &value) == .success else { return nil }
        return value as? String
    }

    private static func boolAttribute(_ element: AXUIElement, _ name: CFString) -> Bool? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, name, &value) == .success,
              let value, CFGetTypeID(value) == CFBooleanGetTypeID() else { return nil }
        return CFBooleanGetValue((value as! CFBoolean))
    }

    private static func frame(of element: AXUIElement) -> CGRect? {
        var positionRef: CFTypeRef?, sizeRef: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, kAXPositionAttribute as CFString, &positionRef) == .success,
              AXUIElementCopyAttributeValue(element, kAXSizeAttribute as CFString, &sizeRef) == .success,
              let positionRef, CFGetTypeID(positionRef) == AXValueGetTypeID(),
              let sizeRef, CFGetTypeID(sizeRef) == AXValueGetTypeID() else { return nil }
        var position = CGPoint.zero
        var size = CGSize.zero
        guard AXValueGetValue(positionRef as! AXValue, .cgPoint, &position),
              AXValueGetValue(sizeRef as! AXValue, .cgSize, &size) else { return nil }
        return CGRect(origin: position, size: size)
    }

    /// 纯判断自测：不连接辅助功能、不读取应用、不按按钮。
    static func selfCheck() -> Bool {
        let window = CGRect(x: 100, y: 100, width: 800, height: 600)
        let button = CGRect(x: 700, y: 600, width: 60, height: 24)
        return isCodex(bundleID: "com.openai.codex")
            && !isCodex(bundleID: nil)
            && !isCodex(bundleID: "com.tencent.xinWeChat")
            && !isCodex(bundleID: "com.openai.codex.helper")
            && matchesButton(role: "AXButton", title: "引导", description: nil)
            && matchesButton(role: "AXButton", title: nil, description: "Steer")
            && !matchesButton(role: "AXTextArea", title: "引导", description: nil)
            && !matchesButton(role: "AXButton", title: "引导全部", description: nil)
            && !matchesButton(role: "AXButton", title: "Steer ", description: nil)
            && !matchesButton(role: "AXButton", title: "steer", description: nil)
            && !matchesButton(role: "AXButton", title: "发送", description: "Submit without interrupting the model")
            && canPress(candidateCount: 1, enabled: true)
            && !canPress(candidateCount: 0, enabled: true)
            && !canPress(candidateCount: 2, enabled: true)
            && !canPress(candidateCount: 1, enabled: false)
            && !canPress(candidateCount: 1, enabled: nil)
            && isVisible(hidden: nil, visible: nil, frame: button, windowFrame: window)
            && !isVisible(hidden: true, visible: true, frame: button, windowFrame: window)
            && !isVisible(hidden: false, visible: false, frame: button, windowFrame: window)
            && !isVisible(hidden: nil, visible: nil, frame: .zero, windowFrame: window)
            && !isVisible(hidden: nil, visible: nil, frame: button, windowFrame: nil)
            && !isVisible(hidden: nil, visible: nil,
                          frame: CGRect(x: 1000, y: 100, width: 60, height: 24), windowFrame: window)
    }
}
