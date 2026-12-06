"""Windows view port of RootView, MappingPage, ProfilePage, VoicePage and GeneralPage.

The parent Swift sources are the layout specification. Shared Win32/service and
configuration wiring lives in app.MainWindow; no SwiftUI runtime exists on Windows.
"""
from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QPushButton, QComboBox, QScrollArea, QFrame, QToolButton, QButtonGroup, QRadioButton, QCheckBox, QPlainTextEdit, QTableWidget, QTableWidgetItem, QHeaderView, QDialog, QLineEdit, QSpinBox, QDoubleSpinBox, QProgressBar, QListWidget, QMessageBox, QInputDialog, QApplication)
from .app import RuntimeWindow, button, note
from .widgets import SourceRemoteWidget, RemoteConnectionHint, ActionDialog, OverlayDialog, SidebarItemDelegate
from .config import KEYS, LABELS, binding_for, describe, action, stroke, default_config
from .rawinput import NATIVE
from . import __version__, win32 as w

STYLE = """
QWidget { font-family: 'Microsoft YaHei UI', 'Segoe UI'; font-size: 13px; color: #242426; }
QMainWindow, QDialog { background: #f5f5f7; }
QScrollArea, QScrollArea > QWidget > QWidget { background: #f5f5f7; border: none; }
QLabel#pageTitle { font-size: 22px; font-weight: 600; color: #202024; }
QLabel#brandTitle { font-size: 15px; font-weight: 600; }
QLabel#muted, QLabel#groupTitle { color: #77777e; font-size: 11px; }
QLabel#groupTitle { font-size: 12px; font-weight: 600; padding: 1px 4px; }
QListWidget#sidebar { background: #ededf0; border: none; outline: 0; padding: 4px; }
QListWidget#sidebar::item { padding: 10px 12px; margin: 2px 0; border: none; border-radius: 6px; }
QListWidget#sidebar::item:selected { background: #dce7f5; color: #125ca8; }
QFrame#settingsCard { background: white; border: 1px solid #dddddf; border-radius: 10px; }
QWidget#settingsRow { background: transparent; }
QFrame#divider { background: #e6e6e9; border: none; max-height: 1px; margin-left: 40px; }
QPushButton { background: white; border: 1px solid #d2d2d7; border-radius: 6px; padding: 5px 10px; min-height: 19px; }
QPushButton:hover { background: #f0f4fb; }
QPushButton#primary { background: #087ff5; color: white; border-color: #087ff5; }
QPushButton#link { border: none; background: transparent; color: #0876dc; padding: 2px 6px; }
QPushButton#actionPicker { color: #1479d8; border: none; background: transparent; text-align: right; }
QPushButton:disabled { color: #909096; }
QPushButton#segment { border-radius: 5px; padding: 3px 12px; background: #e9e9ec; border: none; }
QPushButton#segment:checked { background: white; border: 1px solid #d5d5da; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: white; border: 1px solid #d4d4da; border-radius: 5px; padding: 4px 6px; }
QTableWidget, QPlainTextEdit, QListWidget { background: white; border: 1px solid #dadade; border-radius: 8px; selection-background-color: #dceaff; selection-color: #202024; }
QHeaderView::section { background: #f0f0f3; color: #72727a; border: none; padding: 8px; }
QProgressBar { background: #e9e9ec; border: none; min-height: 16px; border-radius: 4px; }
QProgressBar::chunk { background: #1684f6; border-radius: 4px; }
QToolButton { border: none; background: transparent; padding: 5px 0; text-align: left; }
"""

DISPLAY = {"global": "全局默认", "chrome.exe": "Google Chrome", "msedge.exe": "Microsoft Edge", "windowsterminal.exe": "Windows Terminal", "code.exe": "Visual Studio Code", "codex.exe": "Codex（ChatGPT）", "chatgpt.exe":"ChatGPT 桌面版", "claude.exe":"Claude 桌面版", "weixin.exe":"微信（Weixin）", "wechat.exe":"微信（WeChat）", "zoom.exe":"Zoom 会议", "wemeetapp.exe":"腾讯会议", "feishu.exe":"飞书", "lark.exe":"Lark", "powerpnt.exe": "PowerPoint", "vlc.exe": "VLC 播放器"}
MODES = {1: "快捷控制模式", 2: "App 控制模式", 3: "App 导航模式"}


def display(profile):
    return DISPLAY.get(profile.lower(), profile.removesuffix(".exe"))


def group(title, rows):
    wrapper = QWidget()
    layout = QVBoxLayout(wrapper)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    label = QLabel(title)
    label.setObjectName("groupTitle")
    layout.addWidget(label)
    card = QFrame()
    card.setObjectName("settingsCard")
    inside = QVBoxLayout(card)
    inside.setContentsMargins(0, 0, 0, 0)
    inside.setSpacing(0)
    for i, row in enumerate(rows):
        if i:
            line = QFrame()
            line.setObjectName("divider")
            line.setFixedHeight(1)
            inside.addWidget(line)
        inside.addWidget(row)
    layout.addWidget(card)
    return wrapper


def row(title, subtitle=None, trailing=None, icon=""):
    widget = QWidget()
    widget.setObjectName("settingsRow")
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(14, 8, 14, 8)
    layout.setSpacing(10)
    if icon:
        mark = QLabel(icon)
        mark.setStyleSheet("color:#1684f6;font-size:17px")
        mark.setFixedWidth(20)
        layout.addWidget(mark)
    text = QVBoxLayout()
    text.setSpacing(1)
    text.addWidget(QLabel(title))
    if subtitle:
        text.addWidget(note(subtitle))
    layout.addLayout(text, 1)
    if trailing:
        layout.addWidget(trailing)
    widget.setMinimumHeight(42)
    return widget


def disclosure(title, content):
    wrapper = QWidget()
    layout = QVBoxLayout(wrapper)
    layout.setContentsMargins(0, 0, 0, 0)
    toggle = QToolButton()
    toggle.setText(title)
    toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    toggle.setArrowType(Qt.ArrowType.RightArrow)
    toggle.setCheckable(True)
    content.setVisible(False)
    def changed(checked):
        content.setVisible(checked)
        toggle.setArrowType(Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow)
    toggle.toggled.connect(changed)
    layout.addWidget(toggle)
    layout.addWidget(content)
    return wrapper


class MainWindow(RuntimeWindow):
    def __init__(self, config, path=None, smoke=False):
        self.syncing = True
        self.selected_key = "ok"
        self.slot_controls = {}
        self.learn_dialog = None
        self.preset_undo = None
        super().__init__(config, path, smoke)
        self.setWindowTitle("MiRemote · 小米遥控器")
        self.resize(1080, 800)
        self.setMinimumSize(820, 620)
        outer = self.centralWidget().layout()
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        sidebar = outer.itemAt(0).layout()
        sidebar.setContentsMargins(14, 20, 14, 14)
        sidebar.setSpacing(5)
        sidebar.itemAt(0).widget().setText("遥控器控制台")
        sidebar.itemAt(0).widget().setObjectName("brandTitle")
        sidebar.itemAt(1).widget().setText("MI RC 2 Pro")
        sidebar.removeWidget(self.battery)
        sidebar.insertWidget(2, self.battery)
        self.mode_badge.hide()
        sidebar.itemAt(sidebar.count()-1).widget().hide()
        self.nav.setFixedWidth(190)
        self.nav.setItemDelegate(SidebarItemDelegate(self.nav))
        for i, name in enumerate(("按键映射", "场景配置", "语音", "通用")):
            self.nav.item(i).setText(name)
        content = outer.itemAt(1).layout()
        self.logs.hide()
        content.removeWidget(self.logs)
        self.logs.setParent(self)
        self.logs.hide()
        content.setContentsMargins(0,0,0,0)
        self.controller.profile_changed.connect(lambda p: self.front_app.setText("当前生效配置：" + (display(p) if p in self.config["profiles"] else f"全局默认（{display(p)}）")))
        self.syncing = False
        self.refresh_table()
        self.running_state(False)
        if self.tray:
            self.tray.setVisible(self.config["settings"].get("showStatusItem",True))

    def page(self, title, subtitle):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setMaximumWidth(920 if title=="按键映射" else 660)
        scroll.setAlignment(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignTop)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24,24,24,24)
        layout.setSpacing(20)
        header = QHBoxLayout()
        texts = QVBoxLayout()
        texts.setSpacing(3)
        label = QLabel(title)
        label.setObjectName("pageTitle")
        texts.addWidget(label)
        texts.addWidget(note(subtitle))
        header.addLayout(texts, 1)
        self.header_actions = header
        layout.addLayout(header)
        scroll.setWidget(content)
        return scroll, layout

    def mapping_page(self):
        page, layout = self.page("按键映射", "选择控制模式和 App，再点击遥控器上的按键。改动自动保存。")
        self.header_actions.addWidget(button("识别按键", self.begin_learning))
        segment = QWidget()
        seg = QHBoxLayout(segment)
        seg.setContentsMargins(3,3,3,3)
        seg.setSpacing(2)
        self.mode_buttons = QButtonGroup(self)
        for index, name in enumerate(("按键模式", "鼠标模式")):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setObjectName("segment")
            b.setChecked(index == 0)
            self.mode_buttons.addButton(b, index)
            seg.addWidget(b)
        self.mode_buttons.idClicked.connect(self.switch_mouse_mode)
        self.mode_subtitle = note("当前为基础按键操作")
        self.profile_combo = QComboBox()
        self.profile_combo.setFixedWidth(220)
        self.profile_combo.currentIndexChanged.connect(self.refresh_table)
        app_picker = QWidget()
        app_row = QHBoxLayout(app_picker)
        app_row.setContentsMargins(0,0,0,0)
        app_row.addWidget(self.profile_combo)
        app_row.addWidget(button("+", self.add_running_app))
        mode_row = row("运行模式", "当前为基础按键操作", segment, "◉")
        mode_labels = mode_row.findChildren(QLabel)
        self.mode_row_caption = mode_labels[-1]
        layout.addWidget(group("控制与配置", [mode_row, row("编辑 App", "未单独配置的 App 使用全局默认", app_picker, "⊕")]))
        info = QHBoxLayout()
        self.front_app = note("前台 App 就绪后自动使用对应配置")
        info.addWidget(self.front_app, 1)
        for name, cb in (("管理 App", lambda: self.nav.setCurrentRow(1)), ("预设库", self.show_presets)):
            b = button(name, cb)
            b.setObjectName("link")
            info.addWidget(b)
        layout.addLayout(info)
        body = QHBoxLayout()
        body.setSpacing(28)
        body.setAlignment(Qt.AlignmentFlag.AlignTop)
        remote_panel = QVBoxLayout()
        self.remote = SourceRemoteWidget()
        self.remote.selected.connect(self.select_key)
        remote_panel.addWidget(self.remote, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.connection_hint = RemoteConnectionHint()
        self.connection_hint.setVisible(not self.remote.connected)
        self.remote.connection_changed.connect(self.connection_hint.setHidden)
        remote_panel.addWidget(self.connection_hint)
        caption = note("深色圆键为遥控器实体按键位置示意，选中的按键以强调色描边高亮")
        caption.setFixedWidth(self.connection_hint.width())
        caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        remote_panel.addWidget(caption)
        remote_panel.addStretch()
        body.addLayout(remote_panel)
        self.editor = QWidget()
        editor = QVBoxLayout(self.editor)
        editor.setContentsMargins(0,0,0,0)
        editor.setSpacing(20)
        title_row = QHBoxLayout()
        self.key_badge = QLabel("OK")
        self.key_badge.setFixedSize(30,30)
        self.key_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.key_badge.setStyleSheet("background:#0a84ff;color:white;border-radius:7px;font-weight:bold")
        title_row.addWidget(self.key_badge)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        self.key_title = QLabel("确认键")
        self.key_title.setStyleSheet("font-size:18px;font-weight:600")
        self.key_profile = note("全局默认")
        titles.addWidget(self.key_title)
        titles.addWidget(self.key_profile)
        title_row.addLayout(titles, 1)
        editor.addLayout(title_row)
        triggers = []
        for slot, title, sub, icon in (("tap", "短按", "松开时立即触发", "✓"), ("hold", "长按", f"超过 {self.config['settings']['holdMs']} ms 触发", "◷"), ("double", "双击", f"{self.config['settings']['doubleMs']} ms 窗口内连按两次", "···")):
            triggers.append(row(title, sub, self.slot_control(slot), icon))
        editor.addWidget(group("触发方式", triggers))
        advanced = QWidget()
        advanced_layout = QVBoxLayout(advanced)
        advanced_layout.setContentsMargins(0,0,0,0)
        advanced_layout.addWidget(note("功能模式可为同一个按键设置另一组动作。未单独设置的动作沿用短按。"))
        advanced_layout.addWidget(group("模式开启时，这个键执行", [row(MODES[n], trailing=self.slot_control(f"layers.{n}"), icon="⇄") for n in (1,2,3)]))
        editor.addWidget(disclosure("第二功能模式（高级）", advanced))
        self.gesture_widget = group("手势（按住 OK + 方向键）", [row("OK + " + LABELS[k], trailing=self.slot_control("gesture."+k)) for k in ("up","down","left","right")])
        editor.addWidget(self.gesture_widget)
        editor.addWidget(note("绑定组合键可点击「录制快捷键」。各按键按当前配置执行，可在上方查看短按、长按和双击动作。"))
        self.key_usage = note("")
        editor.addWidget(disclosure("按键详情", self.key_usage))
        editor.addStretch()
        self.mouse_guide = QWidget()
        guide = QVBoxLayout(self.mouse_guide)
        guide.setContentsMargins(0,0,0,0)
        guide.addWidget(QLabel("鼠标模式"))
        guide.addWidget(group("所有 App 通用", [row(t, s, QLabel(v)) for t,s,v in [("长按电源键", "单击仍沿用原有功能", "开启／关闭鼠标"), ("方向键", "按住连续移动；正在选择时调整选区", "移动指针"), ("单击 OK", "正在选择时只完成选择，保留选区", "鼠标左击"), ("双击 OK", "全选当前聚焦的输入框、页面或列表", "全选"), ("长按 OK 后松手", "用方向键拖选，再单击 OK 完成", "开始选择"), ("短按 TV／屏幕键", "正在选择时先完成拖选，再复制", "复制"), ("长按 TV／屏幕键", "只粘贴一次，松手不再复制", "粘贴"), ("单击菜单键", "", "鼠标右击"), ("返回键", "删除文字光标前的字符", "删除文字")]]))
        guide.addWidget(button("返回按键模式编辑", lambda: self.switch_mouse_mode(0)))
        self.mouse_guide.hide()
        body.addWidget(self.editor, 1)
        body.addWidget(self.mouse_guide, 1)
        layout.addLayout(body)
        layout.addStretch()
        # The full table is reserved for the source's profile-detail sheet.
        self.table = QTableWidget(13,4,self)
        self.table.setHorizontalHeaderLabels(["遥控键","短按","长按","双击"])
        self.table.hide()
        return page

    def slot_control(self, slot):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(1)
        b = button("无", lambda: self.edit_binding(self.selected_key, slot))
        b.setObjectName("actionPicker")
        source = note("全局默认")
        source.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(b)
        layout.addWidget(source)
        self.slot_controls[slot] = b, source
        return widget

    def profiles_page(self):
        page, layout = self.page("场景配置", "按前台 App 自动切换按键映射。未单独配置的键继承全局默认。")
        layout.addWidget(group("全局", [row("全局默认（Global）", "适用于所有未单独配置的 App", button("›", lambda: self.show_profile_details("global")), "⊕")]))
        self.profile_cards = QWidget()
        self.profile_cards_layout = QVBoxLayout(self.profile_cards)
        self.profile_cards_layout.setContentsMargins(0,0,0,0)
        layout.addWidget(self.profile_cards)
        actions = QHBoxLayout()
        for label, cb, primary in (("从运行中的 App 添加", self.add_running_app, True), ("导入预设", self.show_presets, False), ("导入 JSON 文件", self.import_config, False), ("导出 JSON", self.export_config, False)):
            actions.addWidget(button(label, cb, primary))
        self.preset_undo_button=button("撤销本次套用",self.undo_preset)
        self.preset_undo_button.hide()
        actions.addWidget(self.preset_undo_button)
        layout.addLayout(actions)
        layout.addStretch()
        self.profile_list = QListWidget(self)
        self.profile_list.hide()
        return page

    def voice_page(self):
        page, layout = self.page("语音", "选择音频来源，并为不同 App 自动发送各自的语音输入快捷键。")
        self.voice_enabled = QCheckBox(self)
        self.voice_enabled.setChecked(self.config["voice"]["enabled"])
        self.voice_enabled.hide()
        self.voice_source = QComboBox(self)
        self.voice_source.addItem("remote", "remote")
        self.voice_source.addItem("computer", "computer")
        self.voice_source.setCurrentIndex(0 if self.config["voice"]["source"] == "remote" else 1)
        self.voice_source.hide()
        self.voice_modes = QButtonGroup(self)
        rows = []
        current = 2 if not self.config["voice"]["enabled"] else 0 if self.config["voice"]["source"] == "remote" else 1
        for i, title, sub in ((0,"遥控器麦克风","对着遥控器说话，声音经虚拟声卡交给所选语音工具"), (1,"Windows / 外接麦克风","遥控器只触发语音输入，使用语音工具当前麦克风收音"), (2,"关闭","语音键可另行映射为普通按键")):
            radio = QRadioButton()
            radio.setChecked(i == current)
            self.voice_modes.addButton(radio,i)
            rows.append(row(title, sub, radio, "◉"))
        self.voice_modes.idClicked.connect(self.change_voice_mode)
        layout.addWidget(group("输入模式", rows))
        self.voice_profile = QComboBox()
        self.voice_profile.setFixedWidth(250)
        self.voice_profile.currentIndexChanged.connect(lambda: self.select_voice_profile(self.voice_profile.currentData() or "global"))
        self.voice_hotkey = QLineEdit("ctrl+alt+v")
        self.voice_hotkey.setFixedWidth(250)
        self.voice_hotkey.editingFinished.connect(self.save_voice)
        self.trigger_mode = QComboBox()
        self.trigger_mode.addItem("按住说话", "hold")
        self.trigger_mode.addItem("单击开始 / 再击结束", "toggle")
        self.trigger_mode.addItem("双击开始 / 单击结束", "double")
        self.trigger_mode.setFixedWidth(250)
        self.trigger_mode.currentIndexChanged.connect(self.save_voice)
        self.voice_tool = QComboBox()
        for label, value in (("微信输入法（手动切换）","wechat"), ("豆包输入法（手动切换）","doubao"), ("独立语音 App（不切输入法）","standalone")):
            self.voice_tool.addItem(label,value)
        self.voice_tool.setFixedWidth(250)
        self.voice_tool.currentIndexChanged.connect(self.save_voice)
        shortcut_rows = [row("适用 App", trailing=self.voice_profile), row("触发按键", trailing=self.voice_hotkey), row("触发方式", trailing=self.trigger_mode), row("语音工具", trailing=self.voice_tool)]
        shortcut_rows.append(row("", "这里设置的是遥控器开始传音时，MiRemote 向当前 App 发送的快捷键。请先在对应语音工具里设成同一个键。"))
        layout.addWidget(group("按 App 的语音快捷键", shortcut_rows))
        self.voice_status = note("语音已关闭，选择收音模式后再检查。")
        layout.addWidget(group("链路自检", [row("遥控器连接与收音", trailing=self.voice_status, icon="◌"), row("目标文本框出字", "电平变化只代表收到声音，出字仍需在输入框验证。", QLabel("待实测"), "◌")]))
        self.output_audio = QComboBox()
        self.input_audio = QComboBox(self)
        self.input_audio.hide()
        self.ble_combo = QComboBox()
        self.ble_combo.addItem("自动寻找 ATVV 遥控器", "")
        self.transport = QComboBox()
        self.transport.addItem("松手后转发", "buffered")
        self.transport.addItem("实时转发（需工具兼容）", "live")
        self.transport.currentIndexChanged.connect(self.save_voice)
        audio_settings = QWidget()
        a = QVBoxLayout(audio_settings)
        a.setContentsMargins(14,10,14,10)
        a.addWidget(note("程序输出选择 CABLE Input；语音工具的麦克风选择 CABLE Output。Windows 版不使用 BlackHole，也不会自动切换系统输入法。"))
        form = QFormLayout()
        form.addRow("输出设备", self.output_audio)
        form.addRow("遥控器", self.ble_combo)
        form.addRow("转发方式", self.transport)
        a.addLayout(form)
        actions = QHBoxLayout()
        actions.addWidget(button("刷新音频设备", self.refresh_audio))
        actions.addWidget(button("扫描遥控器", self.controller.voice.scan))
        actions.addWidget(button("应用音频设备", self.save_voice))
        a.addLayout(actions)
        layout.addWidget(group("Windows 虚拟声卡", [audio_settings]))
        level_widget = QWidget()
        level = QVBoxLayout(level_widget)
        level.setContentsMargins(14,14,14,14)
        level.addWidget(note("按住语音键说话，可实时看到电平跳动"))
        self.meter = QProgressBar()
        self.meter.setRange(0,100)
        self.meter.setValue(0)
        level.addWidget(self.meter)
        self.gain = QDoubleSpinBox()
        self.gain.setRange(-12,12)
        self.gain.setSuffix(" dB")
        self.gain.setValue(self.config["voice"].get("gainDB",0))
        self.gain.editingFinished.connect(self.save_voice)
        level.addWidget(row("输入增益", "增益改动在下次语音会话生效", self.gain))
        layout.addWidget(group("实时电平表", [level_widget]))
        layout.addStretch()
        return page

    def current_profile(self):
        return self.profile_combo.currentData() or "global"

    def refresh_profiles(self):
        current = self.profile_combo.currentData() or "global"
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for profile in self.config["profiles"]:
            self.profile_combo.addItem(display(profile), profile)
        self.profile_combo.setCurrentIndex(max(0,self.profile_combo.findData(current)))
        self.profile_combo.blockSignals(False)
        self.profile_list.clear()
        self.profile_list.addItems(self.config["profiles"])
        if hasattr(self,"voice_profile"):
            current_voice = self.voice_profile.currentData() or "global"
            self.voice_profile.blockSignals(True)
            self.voice_profile.clear()
            for profile in self.config["profiles"]:
                self.voice_profile.addItem(display(profile),profile)
            self.voice_profile.setCurrentIndex(max(0,self.voice_profile.findData(current_voice)))
            self.voice_profile.blockSignals(False)
            self.select_voice_profile(self.voice_profile.currentData() or "global")
        while self.profile_cards_layout.count():
            old = self.profile_cards_layout.takeAt(0).widget()
            if old:
                old.deleteLater()
        rows = []
        for profile in sorted(p for p in self.config["profiles"] if p != "global"):
            count = len(self.config["profiles"][profile])
            controls = QWidget()
            controls_layout = QHBoxLayout(controls)
            controls_layout.setContentsMargins(0,0,0,0)
            delete = button("删除", lambda checked=False,p=profile: self.remove_profile(p))
            delete.setObjectName("link")
            controls_layout.addWidget(delete)
            controls_layout.addWidget(button("›",lambda checked=False,p=profile: self.show_profile_details(p)))
            rows.append(row(display(profile), f"已覆盖 {count} 个键 · 其余继承全局" if count else "全部继承全局",controls,"▣"))
        self.profile_cards_layout.addWidget(group("按 App 覆盖",rows or [row("暂无 App 专用按键方案。点下方按钮添加，或从预设库一键套用。")]))
        self.refresh_table()

    def resolve_slot(self, key, slot):
        profile = self.current_profile()
        merged = binding_for(self.config,profile,key)
        own = self.config["profiles"].get(profile,{}).get(key,{})
        parts=slot.split(".")
        a=merged.get(slot) if len(parts)==1 else merged.get(parts[0],{}).get(parts[1])
        declared = own.get(slot) if len(parts)==1 else own.get(parts[0],{}).get(parts[1])
        source="全局默认" if profile=="global" else "App 专属" if declared is not None else "继承全局"
        editable=True
        if parts[0]=="layers":
            if a is None:
                a=merged.get("tap")
                source="沿用短按"
        elif key in {"up","down","left","right","back"}:
            source,editable="基础模式固定",False
            a = None if slot=="double" else stroke("delete" if key=="back" else key+"_arrow")
            if key=="back" and slot=="hold" and self.config["settings"].get("deleteAllOnHold"):
                a=action("macro",steps=[stroke("a","ctrl"),stroke("delete")])
        elif key=="ok" and slot=="tap" and profile=="global":
            a,source,editable=stroke("return"),"基础模式固定",False
        if slot=="double" and self.config["settings"]["doubleMs"]==0:
            a,source,editable=None,"双击识别已关闭",False
        return a,source,editable

    def refresh_table(self,*args):
        if not hasattr(self,"table"):
            return
        profile=self.current_profile()
        for i,key in enumerate(KEYS):
            self.table.setItem(i,0,QTableWidgetItem(LABELS[key]))
            for col,slot in enumerate(("tap","hold","double"),1):
                value,source,editable=self.resolve_slot(key,slot)
                self.table.setItem(i,col,QTableWidgetItem(describe(value)))
        self.key_badge.setText({"ok":"OK","voice":"麦","power":"⏻","up":"↑","down":"↓","left":"←","right":"→"}.get(self.selected_key,LABELS[self.selected_key][:2]))
        self.key_title.setText({"ok":"确认键","voice":"语音键","tv":"TV／屏幕键","power":"电源键"}.get(self.selected_key,LABELS[self.selected_key]+"键"))
        self.key_profile.setText(display(profile))
        usage={"power":0x66,"voice":0x3e,"up":0x52,"down":0x51,"left":0x50,"right":0x4f,"ok":0x28,"back":0xf1,"home":0x4a,"menu":0x65,"tv":0x35,"volUp":0x80,"volDown":0x81}
        self.key_usage.setText(f"Keyboard Usage 0x{usage[self.selected_key]:02X} · {self.selected_key}")
        for slot,(b,label) in self.slot_controls.items():
            value,source,editable=self.resolve_slot(self.selected_key,slot)
            b.setText((describe(value) if value else "无")+("  ⌄" if editable else ""))
            b.setEnabled(editable)
            label.setText(source)
        b=binding_for(self.config,profile,self.selected_key)
        self.gesture_widget.setVisible(self.selected_key=="ok" and bool(b.get("gesture")))
        self.remote.active=self.selected_key
        self.remote.update()

    def select_key(self,key):
        self.selected_key=key
        self.refresh_table()

    def edit_binding(self,key,slot):
        current,source,editable=self.resolve_slot(key,slot)
        if not editable:
            return
        profile=self.current_profile()
        parts=slot.split(".")
        own=self.config["profiles"].get(profile,{}).get(key,{})
        current=own.get(parts[0]) if len(parts)==1 else own.get(parts[0],{}).get(parts[1])
        dialog=ActionDialog(current,self)
        dialog.setWindowTitle(f"{LABELS[key]} · "+{"tap":"短按","hold":"长按","double":"双击"}.get(slot,"第二功能模式"))
        if dialog.exec()==QDialog.DialogCode.Accepted:
            value=dialog.result_action
            if key=="ok" and slot=="double" and value is not None and value["type"] not in {"layer_toggle","none"}:
                QMessageBox.information(self,"确认键双击","确认键的双击仅用于切换功能模式。")
                return
            new=copy.deepcopy(self.config)
            binding=new["profiles"][profile].setdefault(key,{})
            target,name=(binding,parts[0]) if len(parts)==1 else (binding.setdefault(parts[0],{}),parts[1])
            if value is None:
                target.pop(name,None)
            else:
                target[name]=value
            self.persist(new)

    def show_profile_details(self,profile):
        dialog=QDialog(self)
        dialog.setWindowTitle(display(profile))
        dialog.resize(880,600)
        layout=QVBoxLayout(dialog)
        head=QHBoxLayout()
        title=QLabel(display(profile))
        title.setObjectName("pageTitle")
        head.addWidget(title,1)
        def edit():
            self.profile_combo.setCurrentIndex(self.profile_combo.findData(profile))
            self.nav.setCurrentRow(0)
            dialog.accept()
        head.addWidget(button("编辑映射",edit,True))
        layout.addLayout(head)
        layout.addWidget(note("所有 App 的基础映射" if profile=="global" else "当前实际生效映射 · 未覆盖项继承全局"))
        table=QTableWidget(len(KEYS),5)
        table.setHorizontalHeaderLabels(["遥控键","短按","长按","双击","更多"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.verticalHeader().hide()
        from PySide6.QtWidgets import QAbstractItemView
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for i,key in enumerate(KEYS):
            merged=binding_for(self.config,profile,key)
            values=[LABELS[key],*[describe(merged.get(s)) for s in ("tap","hold","double")],"；".join(MODES.get(int(n),n)+"："+describe(a) for n,a in merged.get("layers",{}).items()) or "—"]
            for j,value in enumerate(values):
                table.setItem(i,j,QTableWidgetItem(value))
            table.setRowHeight(i,42)
        layout.addWidget(table)
        dialog.exec()

    def add_running_app(self):
        entries={proc for hwnd,title,proc in w.windows() if proc and proc.lower() not in {"miremote-windows.exe","python.exe","pythonw.exe"}}
        dialog=OverlayDialog("选择要添加专用按键方案的 App",[(display(p),p) for p in sorted(entries)],self)
        if dialog.exec()==QDialog.DialogCode.Accepted and dialog.selected_value():
            profile=dialog.selected_value()
            new=copy.deepcopy(self.config)
            new["profiles"].setdefault(profile,{})
            self.persist(new)
            self.profile_combo.setCurrentIndex(self.profile_combo.findData(profile))

    def remove_profile(self,profile):
        new=copy.deepcopy(self.config)
        new["profiles"].pop(profile,None)
        self.persist(new)

    def show_presets(self):
        from .preset_ui import PresetLibraryDialog
        PresetLibraryDialog(self).exec()

    def apply_preset(self,preset_id,target=None,force=False):
        from .presets import apply
        result=apply(self.config,preset_id,target,force)
        snapshot=copy.deepcopy(self.config)
        self.persist(result)
        self.preset_undo=snapshot
        self.preset_undo_button.show()

    def undo_preset(self):
        if self.preset_undo is not None:
            snapshot=self.preset_undo
            self.persist(snapshot)
            self.preset_undo=None
            self.preset_undo_button.hide()

    def switch_mouse_mode(self,index):
        if not self.controller.running:
            self.mode_buttons.button(0).setChecked(True)
            return
        if bool(index)!=self.controller.mouse_active:
            self.controller.run_action(action("mouse_mode"))

    def update_mode(self,text):
        super().update_mode(text)
        if hasattr(self,"editor"):
            active=self.controller.mouse_active
            self.editor.setVisible(not active)
            self.mouse_guide.setVisible(active)
            self.mode_buttons.button(1 if active else 0).setChecked(True)
            self.mode_row_caption.setText("方向键移动鼠标，长按电源键关闭" if active else MODES.get(self.controller.engine.layer,"当前为基础按键操作"))
        if not self.smoke and self.config["settings"].get("feedbackSound"):
            QApplication.beep()
        self.update_hint_bar()

    def running_state(self,running):
        super().running_state(running)
        for b in self.mode_buttons.buttons():
            b.setEnabled(running)

    def update_hint_bar(self):
        if not hasattr(self,"hint_bar"):
            self.hint_bar=QLabel(None,Qt.WindowType.Tool|Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowStaysOnTopHint|Qt.WindowType.WindowDoesNotAcceptFocus)
            self.hint_bar.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.hint_bar.setStyleSheet("background:rgba(37,37,43,232);color:white;padding:14px 22px;border-radius:12px")
        layer=self.controller.engine.layer
        if not self.controller.running or not layer or not self.config["settings"].get("showHintBar",True) or self.smoke:
            self.hint_bar.hide()
            return
        parts=[]
        for key in ("up","down","left","right","ok","back","tv"):
            b=binding_for(self.config,self.controller.engine.profile,key)
            parts.append(LABELS[key]+" "+describe(b.get("layers",{}).get(str(layer),b.get("tap"))))
        self.hint_bar.setText(MODES.get(layer,"功能模式")+"    "+"  ·  ".join(parts))
        self.hint_bar.adjustSize()
        screen=QApplication.primaryScreen().availableGeometry()
        self.hint_bar.move(screen.center().x()-self.hint_bar.width()//2,screen.bottom()-self.hint_bar.height()-30)
        self.hint_bar.show()

    def set_preference(self,key,checked):
        new=copy.deepcopy(self.config)
        new["settings"][key]=checked
        self.persist(new)
        if key=="showStatusItem" and self.tray:
            self.tray.setVisible(checked)
        self.update_hint_bar()

    def change_voice_mode(self,index):
        self.voice_enabled.setChecked(index!=2)
        if index!=2:
            self.voice_source.setCurrentIndex(index)
        self.save_voice()

    def save_voice(self,*args):
        if self.syncing:
            return
        try:
            new=copy.deepcopy(self.config)
            parts=[p.strip().lower() for p in self.voice_hotkey.text().split("+") if p.strip()]
            if not parts:
                raise ValueError("请输入触发按键")
            new["voice"].update(enabled=self.voice_enabled.isChecked(),source=self.voice_source.currentData(),device=self.ble_combo.currentData() or "",gainDB=self.gain.value(),transport=self.transport.currentData())
            new["settings"]["voiceOutputDevice"]=self.output_audio.currentData() or new["settings"]["voiceOutputDevice"]
            profile=self.voice_profile.currentData() or "global"
            new["voiceProfiles"][profile]={"keyName":parts[-1],"mods":parts[:-1],"mode":self.trigger_mode.currentData(),"tool":self.voice_tool.currentData()}
            self.persist(new)
        except Exception as e:
            QMessageBox.warning(self,"语音设置未保存",str(e))

    def select_voice_profile(self,profile):
        old=self.syncing
        self.syncing=True
        try:
            profile=profile if profile in self.config["profiles"] else self.voice_profile.currentData() or "global"
            rule=self.config["voiceProfiles"].get(profile,self.config["voiceProfiles"]["global"])
            self.voice_hotkey.setText("+".join([*rule.get("mods",[]),rule["keyName"]]))
            self.trigger_mode.setCurrentIndex(max(0,self.trigger_mode.findData(rule["mode"])))
            self.voice_tool.setCurrentIndex(max(0,self.voice_tool.findData(rule.get("tool","wechat"))))
        finally:
            self.syncing=old

    def begin_learning(self):
        dialog=QDialog(self)
        dialog.setWindowTitle("识别按键")
        dialog.resize(360,220)
        layout=QVBoxLayout(dialog)
        self.learn_result=QLabel("请按一下遥控器上的任意键…" if self.controller.running else "遥控已暂停，无法识别。请从系统托盘恢复遥控。")
        self.learn_result.setWordWrap(True)
        layout.addWidget(self.learn_result)
        layout.addWidget(note("这里只识别按键名称，不修改键位，也不发送额外动作。"))
        self.learn_edit=button("编辑此键",dialog.accept,True)
        self.learn_edit.setEnabled(False)
        layout.addWidget(self.learn_edit)
        layout.addWidget(button("关闭",dialog.reject))
        self.learn_dialog=dialog
        self.controller.input.learning=self.controller.running
        self.controller.input.learned_vk=None
        def ended(_):
            self.controller.input.learning=False
            self.learn_dialog=None
            dialog.deleteLater()
        dialog.finished.connect(ended)
        dialog.show()

    def finish_learning(self,vk):
        key=self.config.get("learnedKeys",{}).get(str(vk),NATIVE.get(vk))
        if self.learn_dialog:
            self.learn_result.setText(f"{LABELS[key]}键 · Windows 键值 {vk}" if key else f"未识别键 · Windows 键值 {vk}")
            self.learn_edit.setEnabled(bool(key))
            if key:
                self.select_key(key)

    def show_health(self):
        self.refresh_devices()
        dialog=QDialog(self)
        dialog.setWindowTitle("一键体检与修复")
        dialog.resize(720,520)
        layout=QVBoxLayout(dialog)
        title=QLabel("环境体检")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        report=QPlainTextEdit(self.health.toPlainText())
        report.setReadOnly(True)
        layout.addWidget(report)
        form=QFormLayout()
        path=QComboBox()
        for i in range(self.device_combo.count()):
            path.addItem(self.device_combo.itemText(i),self.device_combo.itemData(i))
        path.setCurrentIndex(self.device_combo.currentIndex())
        form.addRow("按键设备",path)
        layout.addLayout(form)
        actions=QHBoxLayout()
        actions.addWidget(button("打开蓝牙设置",lambda: __import__('os').startfile("ms-settings:bluetooth")))
        def rebuild():
            self.device_combo.setCurrentIndex(path.currentIndex())
            self.save_general()
            self.refresh_devices()
            report.setPlainText(self.health.toPlainText())
        actions.addWidget(button("重新检测／应用设备",rebuild))
        actions.addWidget(button("导出诊断",self.export_diagnostics))
        actions.addWidget(button("事件记录",self.show_event_log))
        layout.addLayout(actions)
        dialog.exec()

    def show_event_log(self):
        dialog=QDialog(self)
        dialog.setWindowTitle("事件记录")
        dialog.resize(760,440)
        layout=QVBoxLayout(dialog)
        text=QPlainTextEdit(self.logs.toPlainText())
        text.setReadOnly(True)
        layout.addWidget(text)
        layout.addWidget(note("界面点选不产生实体按键事件；模拟测试不会向其他应用发送输入。"))
        def simulate():
            key=self.selected_key
            self.controller.simulate(key,True)
            self.controller.simulate(key,False)
            text.setPlainText(self.logs.toPlainText())
        layout.addWidget(button("模拟所选按键（仅记录）",simulate))
        dialog.exec()

    def show_onboarding(self):
        dialog=QDialog(self)
        dialog.setWindowTitle("欢迎使用 MiRemote")
        dialog.resize(570,430)
        layout=QVBoxLayout(dialog)
        for title,sub in (("1. 连接遥控器","RC003 首次连接：同时长按「主页键」和「菜单键」，直到遥控器出现在 Windows 蓝牙列表中，再选择该设备完成配对。"),("2. 检查按键","应用打开后自动监听遥控器。在空白输入框验证方向、确认、返回与长按；体检中检查收到的事件。"),("3. 语音输入（可选）","选择遥控器麦克风时配置 Windows 虚拟声卡；外接麦克风模式只触发语音工具。最后验证按住说话、松开停止和目标文本框出字。")):
            layout.addWidget(group(title,[row(sub)]))
        layout.addWidget(button("打开 Windows 蓝牙设置",lambda: __import__('os').startfile("ms-settings:bluetooth"),True))
        layout.addWidget(button("完成",dialog.accept))
        dialog.exec()

    def quit_app(self):
        if self.config["settings"].get("exitConfirm") and QMessageBox.question(self,"退出 MiRemote","退出时将释放按键和鼠标，恢复真实键盘。是否退出？")!=QMessageBox.StandardButton.Yes:
            return
        if hasattr(self,"hint_bar"):
            self.hint_bar.close()
        super().quit_app()

    def general_page(self):
        page, layout = self.page("通用", "调整触发阈值、开机行为与提示反馈。")
        self.autostart = QCheckBox()
        self.autostart.setChecked(self.config["settings"].get("startup",False))
        self.autostart.clicked.connect(self.set_autostart)
        self.capture = QCheckBox()
        self.capture.setChecked(self.config["settings"].get("captureNative",True))
        self.capture.clicked.connect(self.save_general)
        toggles = [row("登录时启动", trailing=self.autostart, icon="⏻")]
        for name, key, sub, default in (("显示系统托盘图标","showStatusItem","关闭设置窗口后仍可从系统托盘打开",True), ("功能模式切换提示音","feedbackSound","进入或退出第二功能时播放提示",False), ("按键提示条","showHintBar","模式或浮层激活时显示当前键位",True), ("退出确认","exitConfirm","退出前提示已恢复真实键盘",False), ("长按删除：清空输入","deleteAllOnHold","默认关闭；开启后长按删除会先全选再删除",False)):
            box = QCheckBox()
            box.setChecked(self.config["settings"].get(key,default))
            box.clicked.connect(lambda checked, k=key: self.set_preference(k,checked))
            toggles.append(row(name,sub,box,"◦"))
        toggles.insert(3,row("独占按键（兼容捕获）","Windows 按设备分类捕获；无法恢复驱动已丢失的键",self.capture,"◇"))
        layout.addWidget(group("启动与显示",toggles))
        self.hold_ms,self.double_ms = QSpinBox(),QSpinBox()
        self.hold_ms.setRange(100,3000)
        self.double_ms.setRange(0,1000)
        self.hold_ms.setValue(self.config["settings"]["holdMs"])
        self.double_ms.setValue(self.config["settings"]["doubleMs"])
        self.hold_ms.setSuffix(" ms")
        self.double_ms.setSuffix(" ms")
        self.hold_ms.editingFinished.connect(self.save_general)
        self.double_ms.editingFinished.connect(self.save_general)
        advanced = group("触发阈值",[row("长按阈值",trailing=self.hold_ms),row("双击窗口", "默认 250 ms：只对配了双击动作的键生效；设为 0 完全关闭双击。",self.double_ms)])
        layout.addWidget(disclosure("高级 · 触发阈值",advanced))
        self.health = QPlainTextEdit(self)
        self.health.setReadOnly(True)
        self.health.hide()
        self.device_combo=QComboBox(self)
        self.device_combo.addItem("按 VID/PID 自动识别","")
        self.device_combo.hide()
        self.vid,self.pid=QLineEdit(f"{self.config['settings']['remoteVendorID']:04X}",self),QLineEdit(f"{self.config['settings']['remoteProductID']:04X}",self)
        self.vid.hide()
        self.pid.hide()
        layout.addWidget(group("关于",[row("版本",trailing=QLabel(f"{__version__} · Windows 移植开发版"),icon="ⓘ"),row("重新运行首次启动引导",trailing=button("打开",self.show_onboarding),icon="✧"),row("一键体检与修复",trailing=button("打开",self.show_health),icon="◉"),row("退出 MiRemote","恢复按键后完全退出。点窗口关闭按钮只是转入后台",button("退出",self.quit_app),"↪")]))
        uninstall = note("先从系统托盘退出 MiRemote，再删除应用文件。配置可选保留于 %APPDATA%/MiRemoteWindows。")
        layout.addWidget(disclosure("彻底卸载指引",uninstall))
        layout.addStretch()
        return page
