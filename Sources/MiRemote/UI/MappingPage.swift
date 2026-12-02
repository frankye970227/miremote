import SwiftUI

// MARK: - 通用卡片组件（复刻 macOS 系统设置分组外观）

struct SettingsGroup<Content: View>: View {
    let title: String
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(.secondary)
                .padding(.leading, 4)
            VStack(spacing: 0) { content }
                .background(Color(nsColor: .controlBackgroundColor))
                .clipShape(RoundedRectangle(cornerRadius: Radius.card))
                .overlay(RoundedRectangle(cornerRadius: Radius.card)
                    .stroke(Color(nsColor: .separatorColor).opacity(0.6), lineWidth: 1))
        }
    }
}

struct SettingsRow<Trailing: View>: View {
    var icon: String
    var iconColor: Color = .accentColor
    var title: String
    var subtitle: String?
    @ViewBuilder var trailing: Trailing

    var body: some View {
        HStack(spacing: Spacing.intra) {
            Image(systemName: icon)
                .foregroundStyle(iconColor)
                .frame(width: 20)
            VStack(alignment: .leading, spacing: 1) {
                Text(title).font(.body)
                if let subtitle {
                    Text(subtitle).font(.caption).foregroundStyle(.secondary)
                }
            }
            Spacer()
            trailing
        }
        .padding(.horizontal, Spacing.rowH)
        .padding(.vertical, Spacing.rowV)
        .frame(minHeight: Spacing.rowMinHeight)
    }
}

struct RowDivider: View {
    var body: some View {
        Divider().padding(.leading, 44)
    }
}

// MARK: - 映射页

@MainActor
struct MappingPage: View {
    @EnvironmentObject var model: AppModel
    var onManageProfiles: () -> Void = {}
    @State private var showKeyLearn = false
    @State private var showSaved = false
    @State private var showPresets = false
    @State private var showAddApp = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.section) {
                header
                controlBar
                HStack(alignment: .top, spacing: 28) {
                    remotePanel
                    if model.mouseModeActive {
                        mouseGuide
                    } else {
                        keyEditor.id(model.currentProfile)
                    }
                }
            }
            .padding(Spacing.page)
            .frame(maxWidth: 920, alignment: .leading)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .sheet(isPresented: $showKeyLearn) { KeyLearnSheet() }
        .sheet(isPresented: $showPresets) { PresetLibrarySheet() }
        .sheet(isPresented: $showAddApp) { AddRunningAppSheet() }
        .onChange(of: model.savedTick) {
            withAnimation(Motion.quickFade) { showSaved = true }
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) {
                withAnimation(Motion.toastFade) { showSaved = false }
            }
        }
    }

    private var header: some View {
        HStack(alignment: .top) {
            PageHeader(title: "按键映射",
                       subtitle: "选择控制模式和 App，再点击遥控器上的按键。改动自动保存。")
            Spacer()
            if showSaved {
                Label("已保存", systemImage: "checkmark.circle.fill")
                    .font(.caption)
                    .foregroundStyle(.green)
                    .transition(.opacity)
            }
            Button {
                showKeyLearn = true
            } label: {
                Label("识别按键", systemImage: "dot.radiowaves.left.and.right")
            }
            .help("按一下遥控器上的键，识别它是哪个键")
        }
    }

    private var profiles: [String] {
        ["global"] + model.config.profiles.keys.filter { $0 != "global" }.sorted {
            profileDisplayName($0).localizedStandardCompare(profileDisplayName($1)) == .orderedAscending
        }
    }

    private var controlBar: some View {
        VStack(alignment: .leading, spacing: 8) {
            SettingsGroup(title: "控制与配置") {
                SettingsRow(icon: model.mouseModeActive ? "computermouse" : "dpad",
                            title: "运行模式", subtitle: modeSubtitle) {
                    Picker("运行模式", selection: Binding(
                        get: { model.mouseModeActive }, set: { model.setMouseMode($0) })) {
                        Text("按键模式").tag(false)
                        Text("鼠标模式").tag(true)
                    }
                    .pickerStyle(.segmented)
                    .labelsHidden()
                    .frame(width: 220)
                    .disabled(model.remoteSuspended || model.services?.started != true)
                    .help("也可长按电源键开启或关闭鼠标模式；空闲 20 秒后自动退出，正在选择或按住按键时不会退出")
                }
                RowDivider()
                SettingsRow(icon: model.currentProfile == "global" ? "globe" : "app",
                            title: "编辑 App", subtitle: model.currentProfile == "global"
                            ? "未单独配置的 App 使用全局默认"
                            : "仅修改这个 App 的专属按键") {
                    HStack(spacing: 12) {
                        Picker("编辑 App", selection: $model.currentProfile) {
                            ForEach(profiles, id: \.self) { profile in
                                Text(profileDisplayName(profile)).tag(profile)
                            }
                        }
                        .labelsHidden()
                        .frame(width: 220)
                        Button {
                            showAddApp = true
                        } label: {
                            Image(systemName: "plus")
                        }
                        .buttonStyle(.borderless)
                        .help("添加运行中的 App")
                        .accessibilityLabel("添加 App")
                    }
                }
            }
            HStack(spacing: 12) {
                Label(model.controlledAppBundleID.map { bundle in
                    model.config.profiles[bundle] == nil
                        ? "当前生效配置：全局默认（\(profileDisplayName(bundle))）"
                        : "当前生效配置：\(profileDisplayName(bundle))"
                }
                      ?? "前台 App 就绪后自动使用对应配置", systemImage: "macwindow")
                    .lineLimit(1)
                Spacer(minLength: 8)
                Button("管理 App", action: onManageProfiles)
                Button("预设库") { showPresets = true }
            }
            .font(.caption)
            .foregroundStyle(.secondary)
            .buttonStyle(.link)
            .padding(.horizontal, 4)
        }
    }

    private var modeSubtitle: String {
        if model.remoteSuspended { return "遥控已暂停，可在菜单栏恢复" }
        if model.mouseSelecting { return "正在选择 · OK 完成" }
        if model.mouseModeActive { return "方向键移动鼠标，长按电源键关闭" }
        return model.activeLayer == 0 ? "当前为基础按键操作" : "当前为\(modeDisplayName(model.activeLayer))"
    }

    private var mouseGuide: some View {
        VStack(alignment: .leading, spacing: Spacing.section) {
            Label("鼠标模式", systemImage: "computermouse")
                .font(.title3.weight(.semibold))
            if model.mouseSelecting {
                VStack(alignment: .leading, spacing: 4) {
                    Label("正在选择 · OK 完成", systemImage: "cursorarrow")
                        .font(.headline)
                        .foregroundStyle(Color.accentColor)
                    Text("方向键调整选区；单击 OK 只完成选择，不会再次点击。也可直接短按 TV 完成并复制。")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            SettingsGroup(title: "所有 App 通用") {
                SettingsRow(icon: "power", title: "长按电源键",
                            subtitle: "单击仍沿用原有功能") { Text("开启／关闭鼠标") }
                RowDivider()
                SettingsRow(icon: "arrow.up.and.down.and.arrow.left.and.right", title: "方向键",
                            subtitle: "按住连续移动；正在选择时调整选区") { Text("移动指针") }
                RowDivider()
                SettingsRow(icon: "cursorarrow.click", title: "单击 OK",
                            subtitle: "正在选择时只完成选择，保留选区") { Text("鼠标左击") }
                RowDivider()
                SettingsRow(icon: "selection.pin.in.out", title: "双击 OK",
                            subtitle: "全选当前聚焦的输入框、页面或列表") { Text("全选") }
                RowDivider()
                SettingsRow(icon: "cursorarrow", title: "长按 OK 后松手",
                            subtitle: "用方向键拖选，再单击 OK 完成") { Text("开始选择") }
                RowDivider()
                SettingsRow(icon: "tv", title: "短按 TV／屏幕键",
                            subtitle: "正在选择时先完成拖选，再复制") { Text("复制") }
                RowDivider()
                SettingsRow(icon: "tv", title: "长按 TV／屏幕键",
                            subtitle: "只粘贴一次，松手不再复制") { Text("粘贴") }
                RowDivider()
                SettingsRow(icon: "line.3.horizontal", title: "单击菜单键") { Text("鼠标右击") }
                RowDivider()
                SettingsRow(icon: "delete.left", title: "返回键",
                            subtitle: "删除文字光标前的字符") { Text("删除文字") }
            }
            Text("主页、音量、语音和电源单击继续使用当前 App 的原有配置。鼠标模式空闲 20 秒后自动回到按键模式；正在选择或按住按键时不会自动退出。")
                .font(.callout).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Button("返回按键模式编辑") { model.setMouseMode(false) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var remotePanel: some View {
        VStack(spacing: Spacing.intra) {
            RemoteDiagram(selected: $model.selectedKey,
                          flashing: model.lastPressedKey,
                          connected: model.connected)
                .frame(width: 190)
            Text("深色圆键为遥控器实体按键位置示意，选中的按键以强调色描边高亮")
                .font(.footnote)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .frame(width: 190)
        }
        .padding(.vertical, 16)
        .padding(.horizontal, Spacing.rowH)
        .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: Radius.hud))
    }

    // MARK: KeyEditor

    private var keyEditor: some View {
        let key = model.selectedKey
        let binding = model.binding(for: key)
        return VStack(alignment: .leading, spacing: Spacing.section) {
            // 头部
            HStack(spacing: Spacing.intra) {
                Text(KeyDisplay.badge(key))
                    .font(.system(size: 12, weight: .bold))
                    .foregroundStyle(.white)
                    .frame(width: 30, height: 30)
                    .background(Color.accentColor)
                    .clipShape(RoundedRectangle(cornerRadius: Radius.badge))
                VStack(alignment: .leading, spacing: 1) {
                    Text(KeyDisplay.name(key)).font(.title3.weight(.semibold))
                    Text(profileDisplayName(model.currentProfile))
                        .font(.subheadline).foregroundStyle(.secondary)
                }
            }
            .animation(Motion.select, value: key)

            // 分组 A：触发方式
            SettingsGroup(title: "触发方式") {
                SettingsRow(icon: "checkmark", iconColor: .blue, title: "短按", subtitle: "松开时立即触发") {
                    actionEditor(.tap, for: key)
                }
                RowDivider()
                SettingsRow(icon: "clock", iconColor: .orange, title: "长按",
                            subtitle: "超过 \(model.config.settings.holdMs) ms 触发") {
                    actionEditor(.hold, for: key)
                }
                RowDivider()
                SettingsRow(icon: "ellipsis", iconColor: .purple, title: "双击",
                            subtitle: model.config.settings.doubleMs > 0
                                ? "\(model.config.settings.doubleMs)ms 窗口内连按两次；配了双击后此键短按需等窗口确认"
                                : "已关闭（在通用页开启）") {
                    actionEditor(.double, for: key)
                }
            }

            // 分组 B：手势（仅 OK；零同按原则——默认配置无同按手势时不展示此组，
            // 配置里有绑定才显示，高级用户可经 config.json 自配后在此编辑）
            if key == .ok, binding.gesture?.isEmpty == false {
                SettingsGroup(title: "手势（按住 OK + 方向键）") {
                    ForEach(Array(zip(["up", "down", "left", "right"],
                                      ["arrow.up", "arrow.down", "arrow.left", "arrow.right"])), id: \.0) { dir, sym in
                        if dir != "up" { RowDivider() }
                        SettingsRow(icon: sym, iconColor: .teal, title: gestureTitle(dir)) {
                            ActionPicker(action: binding.gesture?[dir]) { new in
                                model.updateBinding(for: key) { b in
                                    var g = b.gesture ?? [:]
                                    if let new { g[dir] = new } else { g.removeValue(forKey: dir) }
                                    b.gesture = g.isEmpty ? nil : g
                                }
                            }
                        }
                    }
                }
            }

            // 分组 C：第二功能模式（底层仍沿用 layer 配置格式，UI 不暴露术语）
            DisclosureGroup {
                Text("功能模式可为同一个按键设置另一组动作。进入方式由按键绑定决定；模式开启后，屏幕提示会显示当前键位。未单独设置的动作沿用短按。")
                    .font(.caption).foregroundStyle(.secondary).padding(.bottom, 4)
                SettingsGroup(title: "模式开启时，这个键执行") {
                    ForEach(1...3, id: \.self) { layer in
                        if layer != 1 { RowDivider() }
                        SettingsRow(icon: "switch.2", iconColor: .blue, title: modeDisplayName(layer)) {
                            actionEditor(.layer(layer), for: key)
                        }
                    }
                }
                .padding(.top, 6)
            } label: {
                Text("第二功能模式（高级）").font(.callout)
            }

            Text("绑定组合键可点击「录制快捷键」。各按键按当前配置执行，可在上方查看短按、长按和双击动作。")
                .font(.footnote)
                .foregroundStyle(.secondary)
            DisclosureGroup("按键详情") {
                Text(KeyDisplay.usage(key)).font(.caption).foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, alignment: .leading).padding(.top, 4)
            }
            .font(.caption)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func gestureTitle(_ dir: String) -> String {
        ["up": "上", "down": "下", "left": "左", "right": "右"][dir].map { "OK + \($0)" } ?? dir
    }

    private func actionEditor(_ slot: MappingPresentation.Slot, for key: RemoteKey) -> some View {
        let value = MappingPresentation.resolve(in: model.config, profile: model.currentProfile, key: key, slot: slot)
        let isGlobal = model.currentProfile == "global"
        let isLayer: Bool = { if case .layer = slot { return true }; return false }()
        let inheritedAction = isGlobal && isLayer ? model.binding(for: key).tap : MappingPresentation.inherited(
            in: model.config, profile: model.currentProfile, key: key, slot: slot).action
        let restore: (() -> Void)? = isGlobal && !isLayer ? nil : {
            model.updateBinding(for: key) { MappingPresentation.set(nil, slot: slot, in: &$0) }
        }
        return VStack(alignment: .trailing, spacing: 3) {
            if !value.isEditable {
                Text(ActionSummary.describe(value.action)).foregroundStyle(.secondary)
            } else if value.allowsOnlyLayerToggle {
                Menu {
                    if let restore { Button("恢复默认 · \(ActionSummary.describe(inheritedAction))", action: restore) }
                    Button("无") {
                        model.updateBinding(for: key) { MappingPresentation.set(isGlobal ? nil : Action.none, slot: slot, in: &$0) }
                    }
                    ForEach(1...3, id: \.self) { layer in
                        Button("开关\(modeDisplayName(layer))") {
                            model.updateBinding(for: key) {
                                MappingPresentation.set(.layerToggle(layer), slot: slot, in: &$0)
                            }
                        }
                    }
                } label: { Text(ActionSummary.describe(value.action)) }
                .menuStyle(.borderlessButton).fixedSize()
            } else {
                ActionPicker(action: value.action, noneIsExplicit: !isGlobal || isLayer,
                             inheritedAction: inheritedAction,
                             inheritLabel: isGlobal ? "沿用短按" : "恢复默认",
                             allowsMomentary: slot == .hold, onInherit: restore) { new in
                    model.updateBinding(for: key) { MappingPresentation.set(new, slot: slot, in: &$0) }
                }
            }
            Text(value.sourceLabel)
                .font(.caption2)
                .foregroundStyle(value.hasOverride && value.isEditable ? Color.accentColor : .secondary)
        }
        .help(value.explanation ?? "修改后自动保存；App 未设置的项目继承全局")
    }
}

func profileDisplayName(_ bundleID: String) -> String {
    if bundleID == "global" { return "全局默认" }
    if bundleID == "com.openai.codex" { return "Codex（ChatGPT）" }
    if bundleID == "com.tencent.xinWeChat" { return "微信" }
    if let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundleID) {
        return (FileManager.default.displayName(atPath: url.path) as NSString).deletingPathExtension
    }
    if let preset = Presets.all.first(where: { $0.bundleID == bundleID }) { return preset.displayName }
    return bundleID
}

// MARK: - 识别按键 sheet（学习模式：显示下一个按下的遥控键）

@MainActor
struct KeyLearnSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) private var dismiss
    @State private var learned: RemoteKey?

    var body: some View {
        VStack(spacing: 14) {
            HStack {
                Text("识别按键").font(.headline)
                Spacer()
                Button { dismiss() } label: {
                    Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                }
                .buttonStyle(.plain)
                .keyboardShortcut(.cancelAction)
            }
            if let key = learned {
                VStack(spacing: 6) {
                    Text(KeyDisplay.badge(key))
                        .font(.title.bold())
                        .foregroundStyle(.white)
                        .frame(width: 44, height: 44)
                        .background(Color.accentColor)
                        .clipShape(RoundedRectangle(cornerRadius: Radius.card))
                    Text(KeyDisplay.name(key)).font(.title3.weight(.semibold))
                    Text(KeyDisplay.usage(key)).font(.caption).foregroundStyle(.secondary)
                }
                HStack {
                    Button("再识别一个") { learned = nil }
                    Button("编辑此键") {
                        model.selectedKey = key
                        dismiss()
                    }
                    .keyboardShortcut(.defaultAction)
                }
            } else if model.connected || model.services?.started == true {
                ProgressView().controlSize(.small)
                Text("请按一下遥控器上的任意键…")
                    .font(.callout)
                Text("识别期间按键不触发映射之外的额外动作")
                    .font(.caption).foregroundStyle(.secondary)
            } else {
                Image(systemName: "antenna.radiowaves.left.and.right.slash")
                    .font(.title)
                    .foregroundStyle(.secondary)
                Text("引擎未运行（预览模式或遥控器未连接），无法识别").font(.callout)
            }
        }
        .padding(20)
        .frame(width: 320)
        .onChange(of: model.lastPressedKey) { _, new in
            if let new, learned == nil { learned = new }
        }
    }
}
