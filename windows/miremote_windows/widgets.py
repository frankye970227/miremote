from __future__ import annotations

import copy
import json
from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QFont
from PySide6.QtWidgets import (QWidget, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QLineEdit, QPlainTextEdit, QCheckBox, QDialogButtonBox, QMessageBox, QFormLayout, QStackedWidget, QListWidget, QKeySequenceEdit, QPushButton, QToolButton, QStyledItemDelegate, QStyleOptionViewItem, QStyle)
from .config import KEYS, LABELS, KEY_NAMES, SYSTEMS, OVERLAYS, action, stroke, validate_action


class SidebarItemDelegate(QStyledItemDelegate):
    """Keep keyboard navigation, without painting a second frame inside the highlight."""
    def paint(self,painter,option,index):
        item_option=QStyleOptionViewItem(option)
        item_option.state &= ~QStyle.StateFlag.State_HasFocus
        super().paint(painter,item_option,index)


class RemoteKeyIcon(QWidget):
    """Draw the physical key symbols without depending on a symbol font."""
    def __init__(self, key):
        super().__init__()
        self.key = key
        self.setFixedSize(24, 24)
        name = "主页键（房子图标）" if key == "home" else "菜单键（三横线图标）"
        self.setAccessibleName(name)
        self.setToolTip(name)

    def paintEvent(self, event):
        from PySide6.QtGui import QPen, QPainterPath
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor("#1c1c1e"))
        p.setPen(QPen(QColor("#4d4d4f"), 1))
        p.drawEllipse(QRectF(1, 1, 22, 22))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("white"), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if self.key == "home":
            path = QPainterPath()
            path.moveTo(6, 11)
            path.lineTo(12, 6)
            path.lineTo(18, 11)
            path.moveTo(7.5, 10)
            path.lineTo(7.5, 18)
            path.lineTo(16.5, 18)
            path.lineTo(16.5, 10)
            path.moveTo(10.5, 18)
            path.lineTo(10.5, 14)
            path.lineTo(13.5, 14)
            path.lineTo(13.5, 18)
            p.drawPath(path)
        else:
            for y in (8, 12, 16):
                p.drawLine(8, y, 16, y)


class RemoteConnectionHint(QWidget):
    """Separate headings and unbroken instruction lines for the RC 2 Pro."""
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        def make_label(text, heading=False):
            label = QLabel(text)
            label.setWordWrap(False)
            label.setStyleSheet("color:#666666;font-size:12px;" + ("font-weight:600;" if heading else ""))
            return label

        layout.addWidget(make_label("首次连接", True))
        keys = QWidget()
        key_row = QHBoxLayout(keys)
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.setSpacing(4)
        for item in (make_label("同时长按"), RemoteKeyIcon("home"), make_label("主页"), make_label("+"), RemoteKeyIcon("menu"), make_label("菜单")):
            key_row.addWidget(item)
        key_row.addStretch()
        layout.addWidget(keys)
        layout.addWidget(make_label("直到遥控器出现在蓝牙列表中。"))
        layout.addWidget(make_label("选择该设备，完成配对。"))
        layout.addSpacing(8)
        layout.addWidget(make_label("日常重连", True))
        layout.addWidget(make_label("已配对时，短按任意实体键唤醒。"))
        # Use actual font metrics so neither punctuation nor the last character
        # wraps onto its own line at a different Windows display scale.
        self.setFixedWidth(max(230, layout.sizeHint().width()))


class SourceRemoteWidget(QWidget):
    """Direct geometry port of UI/RemoteDiagram.swift (180 × 480)."""
    selected = Signal(str)
    connection_changed = Signal(bool)
    circles = {"power": (57,46,17), "voice": (123,46,17), "back": (57,271,19), "home": (57,317,19), "menu": (57,363,19), "tv": (123,363,19)}
    dots = {"up": (90,116), "right": (142,168), "down": (90,220), "left": (38,168)}

    def __init__(self):
        super().__init__()
        self.setFixedSize(190, 507)
        self.active = "ok"
        self.pressed = set()
        self._connected = False

    @property
    def connected(self):
        return self._connected

    @connected.setter
    def connected(self, value):
        self._connected = bool(value)
        self.connection_changed.emit(self._connected)
        self.update()

    @staticmethod
    def hit(x, y):
        import math
        dx, dy = x - 90, y - 168
        distance = math.hypot(dx, dy)
        if distance <= 35:
            return "ok"
        if distance <= 73:
            angle = math.degrees(math.atan2(dy, dx))
            return "up" if -135 <= angle < -45 else "right" if -45 <= angle < 45 else "down" if 45 <= angle < 135 else "left"
        for key, (cx, cy, radius) in SourceRemoteWidget.circles.items():
            if math.hypot(x-cx, y-cy) <= radius + 2:
                return key
        if 99 <= x <= 147 and 250 <= y <= 338:
            return "volUp" if y < 294 else "volDown"
        return None

    def highlighted(self, key):
        return key == self.active or key in self.pressed

    def paintEvent(self, event):
        from PySide6.QtGui import QPen, QPainterPath
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(190 / 180, 507 / 480)
        p.setBrush(QColor("#d7d9db"))
        p.setPen(QPen(QColor("#c1c3c6"), 1))
        p.drawRoundedRect(QRectF(6,6,168,448), 40, 40)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1c1c1e"))
        p.drawEllipse(QRectF(19,97,142,142))
        for key, (x,y) in self.dots.items():
            if self.highlighted(key):
                start = {"up": 45, "right": -45, "down": 225, "left": 135}[key]
                p.setPen(QPen(QColor("#0a84ff"), 2))
                p.drawArc(QRectF(20.5,98.5,139,139), int(start * 16), 90 * 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#0a84ff" if self.highlighted(key) else "#6e6e70"))
            p.drawEllipse(QRectF(x-3,y-3,6,6))
        def face(key, rect, radius):
            p.setBrush(QColor("#17334d" if self.highlighted(key) else "#1c1c1e"))
            p.setPen(QPen(QColor("#0a84ff"), 2) if self.highlighted(key) else QPen(QColor("#4d4d4f"), 1))
            p.drawRoundedRect(rect, radius, radius)
        face("ok", QRectF(57,135,66,66), 33)
        for key, (x,y,r) in self.circles.items():
            face(key, QRectF(x-r,y-r,r*2,r*2), r)
        p.setBrush(QColor("#1c1c1e"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(101,252,44,84), 22, 22)
        p.setPen(QPen(QColor("#000000"),1))
        p.drawLine(105,294,141,294)
        for key, box in (("volUp", (101,252,44,42)), ("volDown",(101,294,44,42))):
            if self.highlighted(key):
                p.setBrush(QColor("#17334d"))
                p.setPen(QPen(QColor("#0a84ff"),2))
                p.drawRoundedRect(QRectF(*box), 17, 17)
        p.setPen(QColor("white"))
        p.setFont(QFont("Segoe UI Symbol", 14))
        symbols = {"power": "⏻", "voice": "", "back": "←", "home": "⌂", "menu": "≡", "tv": "▭", "volUp": "+", "volDown": "−", "ok": "OK"}
        positions = {k:(x,y,r*2,r*2) for k,(x,y,r) in self.circles.items()}
        positions.update(ok=(90,168,66,66), volUp=(123,273,40,40), volDown=(123,315,40,40))
        for key,(x,y,bw,bh) in positions.items():
            p.setFont(QFont("Segoe UI", 11 if key == "ok" else 14))
            p.drawText(QRectF(x-bw/2,y-bh/2,bw,bh), Qt.AlignmentFlag.AlignCenter, symbols.get(key,""))
        # Vector microphone, independent of SF Symbols or installed icon fonts.
        p.setPen(QPen(QColor("white"),1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(120,38,6,11),3,3)
        p.drawArc(QRectF(117,41,12,13),180*16,180*16)
        p.drawLine(123,54,123,58)
        p.drawLine(119,58,127,58)
        p.setPen(QColor("#999999"))
        p.setFont(QFont("Segoe UI",8))
        p.drawText(QRectF(54,421,72,18),Qt.AlignmentFlag.AlignCenter,"xiaomi")
        p.drawRoundedRect(QRectF(136,421,13,13),3,3)
        p.drawText(QRectF(136,420,13,14),Qt.AlignmentFlag.AlignCenter,"N")
        p.setBrush(QColor("#0a84ff" if self.connected else "#999999"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(61,463,6,6))
        p.setPen(QColor("#777777"))
        p.setFont(QFont("Microsoft YaHei UI",8))
        p.drawText(QRectF(70,456,70,20),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter,"已连接" if self.connected else "未连接")

    def mousePressEvent(self, event):
        key = self.hit(event.position().x() / (190/180), event.position().y() / (507/480))
        if key:
            self.active = key
            self.selected.emit(key)
            self.update()

    def show_key(self, key, down):
        self.pressed.add(key) if down else self.pressed.discard(key)
        self.update()




class ActionDialog(QDialog):
    def __init__(self, current, parent=None):
        super().__init__(parent)
        self.setWindowTitle("编辑动作")
        self.resize(560, 470)
        self.result_action = None
        layout = QVBoxLayout(self)
        self.kind = QComboBox()
        for label, kind in [("继承／移除此覆盖", "inherit"), ("键盘快捷键", "key_stroke"), ("系统操作", "system"), ("切换鼠标模式", "mouse_mode"), ("切换功能层", "layer_toggle"), ("按住时临时功能层", "layer_momentary"), ("打开浮层", "overlay"), ("切换标签", "tab_jump"), ("循环窗口", "window_cycle"), ("聚焦输入框", "focus_input"), ("打开应用", "open_app"), ("语音输入", "voice"), ("多步宏", "macro"), ("PowerShell 命令", "shell"), ("不执行", "none")]:
            self.kind.addItem(label, kind)
        form = QFormLayout()
        form.addRow("动作", self.kind)
        self.key = QComboBox()
        self.key.addItems(sorted(KEY_NAMES))
        self.key.setCurrentText("return")
        self.mods = {m: QCheckBox(m.title()) for m in ("ctrl", "shift", "alt", "win")}
        modrow = QHBoxLayout()
        for box in self.mods.values():
            modrow.addWidget(box)
        form.addRow("键名", self.key)
        form.addRow("组合键", modrow)
        self.recorder=QKeySequenceEdit()
        self.recorder.setMaximumSequenceLength(1)
        self.recorder.hide()
        self.record_button=QPushButton("录制快捷键")
        def start_recording():
            self.recorder.show()
            self.recorder.setFocus()
        self.record_button.clicked.connect(start_recording)
        self.recorder.editingFinished.connect(self.use_recorded_key)
        form.addRow(self.record_button,self.recorder)
        self.value = QComboBox()
        self.value.setEditable(True)
        form.addRow("参数", self.value)
        layout.addLayout(form)
        advanced=QToolButton()
        advanced.setText("高级 JSON（宏与精细参数）")
        advanced.setCheckable(True)
        advanced.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        advanced.setArrowType(Qt.ArrowType.RightArrow)
        layout.addWidget(advanced)
        self.json = QPlainTextEdit()
        self.json.setMinimumHeight(150)
        layout.addWidget(self.json)
        self.json.hide()
        def advanced_changed(checked):
            self.json.setVisible(checked)
            advanced.setArrowType(Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow)
        advanced.toggled.connect(advanced_changed)
        self.note = QLabel("单击仅配置本动作槽；其他槽继续继承全局。命令只在触发该动作时执行。")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.kind.currentIndexChanged.connect(self.refresh_fields)
        self.key.currentTextChanged.connect(self.preview)
        for box in self.mods.values():
            box.toggled.connect(self.preview)
        self.value.currentTextChanged.connect(self.preview)
        if current:
            self.kind.setCurrentIndex(max(0, self.kind.findData(current["type"])))
            self.refresh_fields()
            if current["type"] == "key_stroke":
                self.key.setCurrentText(current["key"])
                for mod in current.get("mods", []):
                    normalized = {"left_ctrl": "ctrl", "left_shift": "shift", "left_alt": "alt", "left_win": "win", "left_cmd": "ctrl", "left_option": "alt"}.get(mod, mod)
                    if normalized in self.mods:
                        self.mods[normalized].setChecked(True)
            if "value" in current:
                self.value.setCurrentText(str(current["value"]))
            self.json.setPlainText(json.dumps(current, ensure_ascii=False, indent=2))
        else:
            self.refresh_fields()

    def refresh_fields(self):
        t = self.kind.currentData()
        self.key.setEnabled(t == "key_stroke")
        self.record_button.setEnabled(t == "key_stroke")
        for b in self.mods.values():
            b.setEnabled(t == "key_stroke")
        self.value.blockSignals(True)
        self.value.clear()
        choices = sorted(SYSTEMS) if t == "system" else sorted(OVERLAYS) if t == "overlay" else ["2", "1", "3"] if t.startswith("layer_") else []
        self.value.addItems(choices)
        self.value.setEnabled(t in {"system", "overlay", "layer_toggle", "layer_momentary", "open_app", "shell"})
        self.value.blockSignals(False)
        self.preview()

    def use_recorded_key(self):
        from PySide6.QtGui import QKeySequence
        parts=self.recorder.keySequence().toString(QKeySequence.SequenceFormat.PortableText).lower().split("+")
        aliases={"up":"up_arrow","down":"down_arrow","left":"left_arrow","right":"right_arrow","esc":"escape","enter":"return","backspace":"delete","del":"forward_delete","pgup":"page_up","pgdown":"page_down","[":"left_bracket","]":"right_bracket",".":"period",",":"comma","`":"grave","-":"minus","=":"equal","/":"slash","\\":"backslash",";":"semicolon","'":"quote"}
        key=aliases.get(parts[-1],parts[-1])
        if key in KEY_NAMES:
            self.key.setCurrentText(key)
            mods={"meta":"win"}.get
            selected={mods(m,m) for m in parts[:-1]}
            for name,box in self.mods.items():
                box.setChecked(name in selected)
            self.preview()

    def preview(self):
        t = self.kind.currentData()
        if t == "inherit":
            a = None
        elif t == "key_stroke":
            a = stroke(self.key.currentText(), *[m for m, b in self.mods.items() if b.isChecked()])
        elif t in {"system", "overlay", "open_app", "shell"}:
            a = action(t, value=self.value.currentText())
        elif t.startswith("layer_"):
            try:
                n = int(self.value.currentText())
            except ValueError:
                n = 2
            a = action(t, value=n)
        elif t == "tab_jump":
            a = action(t, dir=1)
        elif t == "window_cycle":
            a = action(t, scope="app")
        elif t == "macro":
            a = action(t, steps=[stroke("l", "ctrl"), action("delay", ms=200), action("text", value="示例文本")])
        else:
            a = action(t)
        self.json.setPlainText(json.dumps(a, ensure_ascii=False, indent=2))

    def accept(self):
        try:
            a = json.loads(self.json.toPlainText())
            if a is not None:
                validate_action(a)
            self.result_action = a
            super().accept()
        except Exception as e:
            QMessageBox.warning(self, "动作无效", str(e))


class OverlayDialog(QDialog):
    def __init__(self, title, items, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.resize(650, 430)
        self.items = items
        layout = QVBoxLayout(self)
        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        layout.addWidget(heading)
        self.list = QListWidget()
        for label, value in items:
            self.list.addItem(label)
        self.list.setCurrentRow(0)
        layout.addWidget(self.list)
        layout.addWidget(QLabel("方向键选择 · OK / TV 确认 · 返回取消"))
        self.list.itemDoubleClicked.connect(self.accept)

    def remote_key(self, key):
        if key in {"ok", "tv"}:
            self.accept()
        elif key == "back":
            self.reject()
        elif self.list.count() and key in {"up", "down", "left", "right"}:
            self.list.setCurrentRow((self.list.currentRow() + (1 if key in {"right", "down"} else -1)) % self.list.count())

    def selected_value(self):
        row = self.list.currentRow()
        return self.items[row][1] if 0 <= row < len(self.items) else None
