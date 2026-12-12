from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
import time
import winreg

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QFormLayout, QLabel, QPushButton, QComboBox, QStackedWidget, QListWidget, QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QPlainTextEdit, QLineEdit, QCheckBox, QSpinBox, QDoubleSpinBox, QProgressBar, QFileDialog, QMessageBox, QDialog, QSystemTrayIcon, QMenu, QGroupBox, QInputDialog, QSplitter)
from . import __version__, win32 as w
from .config import KEYS, LABELS, default_config, binding_for, config_path, save, load, validate, describe, action, stroke
from .controller import Controller
from .rawinput import devices, matches
from .voice import audio_devices
from .widgets import OverlayDialog



def button(label, callback, primary=False):
    b = QPushButton(label)
    if primary:
        b.setObjectName("primary")
    b.clicked.connect(callback)
    return b


def note(text):
    label = QLabel(text)
    label.setObjectName("muted")
    label.setWordWrap(True)
    return label


class RuntimeWindow(QMainWindow):
    def __init__(self, config, path=None, smoke=False):
        super().__init__()
        self.config, self.path, self.smoke = config, path or config_path(), smoke
        self.quitting = False
        self.overlay_dialog = None
        self.observed_keys = set()
        self.matched_remote_devices = None
        self.setWindowTitle(f"MiRemote · 小米遥控器 for Windows")
        self.resize(1120, 820)
        self.setMinimumSize(1000, 740)
        self.controller = Controller(QApplication.instance(), config)
        self.controller.log.connect(self.append_log)
        self.controller.mode.connect(self.update_mode)
        self.controller.key.connect(self.observe_key)
        self.controller.state.connect(self.update_state)
        self.controller.overlay.connect(self.show_overlay)
        self.controller.overlay_key.connect(self.overlay_key)
        self.controller.notification.connect(self.notify)
        self.controller.profile_changed.connect(lambda p: self.front_app.setText("当前应用 · " + p))
        root = QWidget()
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(18, 18, 18, 18)
        sidebar = QVBoxLayout()
        brand = QLabel("MiRemote")
        brand.setObjectName("pageTitle")
        sidebar.addWidget(brand)
        sidebar.addWidget(note("小米遥控器 · Windows"))
        self.nav = QListWidget()
        self.nav.setObjectName("sidebar")
        self.nav.setFixedWidth(182)
        self.nav.addItems(["按键映射", "场景配置", "语音", "通用"])
        sidebar.addWidget(self.nav, 1)
        self.mode_badge = QLabel("基础输入模式")
        self.mode_badge.setObjectName("badge")
        self.mode_badge.setWordWrap(True)
        sidebar.addWidget(self.mode_badge)
        self.battery = note("电量 · 待遥控器连接")
        sidebar.addWidget(self.battery)
        sidebar.addWidget(note(f"v{__version__}  ·  Windows 11"))
        outer.addLayout(sidebar)
        content = QVBoxLayout()
        self.status = QLabel("等待遥控器",self)
        self.status.hide()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.mapping_page())
        self.stack.addWidget(self.profiles_page())
        self.stack.addWidget(self.voice_page())
        self.stack.addWidget(self.general_page())
        content.addWidget(self.stack, 1)
        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.setMaximumBlockCount(600)
        self.logs.setFixedHeight(110)
        self.logs.setPlaceholderText("事件记录显示在这里。界面遥控器只选择要编辑的按键。")
        content.addWidget(self.logs)
        outer.addLayout(content, 1)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)
        self.controller.voice.level.connect(lambda v: self.meter.setValue(round(v * 100)))
        self.controller.voice.status.connect(self.voice_status.setText)
        self.controller.voice.found.connect(self.show_ble)
        self.controller.voice.battery.connect(lambda v: self.battery.setText(f"遥控器电量 · {v}%"))
        self.controller.running_changed.connect(self.running_state)
        self.controller.input.learned.connect(self.finish_learning)
        self.controller.input.button.connect(lambda key, down, captured: self.observed_keys.add(key) if down else None)
        self.tray = None
        self.create_tray()
        self.refresh_profiles()
        if not smoke:
            self.refresh_devices()
            QTimer.singleShot(0, self.refresh_audio)
        self.append_log("已加载 Windows 配置。实体按键与语音链路等待配对实测。")






    def append_log(self, text):
        if hasattr(self, "logs"):
            self.logs.appendPlainText(time.strftime("%H:%M:%S") + "  " + text)

    def update_state(self, text):
        self.status.setText(text)

    def update_mode(self, text):
        self.mode_badge.setText(text)

    def running_state(self, running):
        if hasattr(self,"tray_toggle_action"):
            self.tray_toggle_action.setText("暂停遥控" if running else "恢复遥控")

    def start_monitoring(self):
        try:
            self.controller.start()
        except Exception as e:
            self.controller.stop()
            self.append_log(f"遥控器监听未启动 ({type(e).__name__})")
            QMessageBox.warning(self,"遥控器监听未启动",f"{e}\n请在「通用」中打开体检查看详情。")

    def toggle(self):
        try:
            self.controller.stop() if self.controller.running else self.controller.start()
        except Exception as e:
            self.controller.stop()
            QMessageBox.warning(self, "启动未完成", str(e))

    def observe_key(self, key, down):
        self.remote.show_key(key, down)







    def persist(self, new):
        validate(new)
        save(new, self.path)
        self.config = new
        self.controller.apply(new)
        self.refresh_profiles()
        self.append_log("设置已保存并应用")





    def refresh_audio(self):
        try:
            entries = audio_devices()
            for combo, direction, current in ((self.input_audio, "input", self.config["voice"]["inputDevice"]), (self.output_audio, "output", self.config["settings"]["voiceOutputDevice"])):
                combo.clear()
                combo.addItem("请选择音频设备", "")
                for d in entries:
                    if d[direction] > 0:
                        label = f"{d['name']} · {d['host']}"
                        combo.addItem(label, label)
                match = combo.findData(str(current))
                if match < 0:
                    match = next((i for i in range(1, combo.count()) if str(current).lower() in combo.itemText(i).lower()), 0)
                combo.setCurrentIndex(max(0, match))
        except Exception as e:
            self.append_log(f"音频枚举失败 ({type(e).__name__})")

    def show_ble(self, entries):
        current = self.ble_combo.currentData()
        self.ble_combo.clear()
        self.ble_combo.addItem("自动寻找 ATVV 遥控器", "")
        for entry in entries:
            if entry["atvv"] or entry.get("paired") or "rc" in entry["name"].lower() or "remote" in entry["name"].lower():
                self.ble_combo.addItem(f"{entry['name']} · {entry['address']}" + (" · ATVV" if entry["atvv"] else " · 协议待确认"), entry["address"])
        self.ble_combo.setCurrentIndex(max(0, self.ble_combo.findData(current)))
        self.append_log(f"蓝牙扫描完成，发现 {len(entries)} 个 BLE 设备；仅列出候选遥控器")



    def refresh_devices(self):
        try:
            entries = devices()
            selected = self.config["settings"].get("remoteDevicePath", "")
            self.device_combo.clear()
            self.device_combo.addItem("按 VID/PID 自动识别", "")
            for entry in entries:
                if entry["type"] == 1:
                    self.device_combo.addItem(entry["path"], entry["path"])
            self.device_combo.setCurrentIndex(max(0, self.device_combo.findData(selected)))
            found = [e for e in entries if matches(e["path"], self.config["settings"])]
            self.matched_remote_devices = len(found)
            lines = [f"Windows：{sys.getwindowsversion().major}.{sys.getwindowsversion().minor} · build {sys.getwindowsversion().build}", f"按键设备：发现 {len(found)} 个匹配设备" if found else "按键设备：未发现目标遥控器；请先配对并唤醒", "实体键事件：" + ("、".join(LABELS[k] for k in KEYS if k in self.observed_keys) if self.observed_keys else "尚未收到；界面模拟不计入"), "按键效果与语音出字：尚待用户在目标输入框验收", "返回／音量键：部分固件的事件会在 Windows 驱动层丢失，此版未安装驱动或注入组件", f"防重复捕获：{'已选择' if self.config['settings'].get('captureNative') else '监听模式'} · 待实机确认", "AI 提醒：服务运行时可接收本机 127.0.0.1:39497/notify"]
            self.health.setPlainText("\n".join(lines))
        except Exception as e:
            self.matched_remote_devices = None
            self.health.setPlainText(f"设备体检失败 ({type(e).__name__})")

    def save_general(self):
        try:
            new = copy.deepcopy(self.config)
            new["settings"].update(remoteVendorID=int(self.vid.text(), 16), remoteProductID=int(self.pid.text(), 16), remoteDevicePath=self.device_combo.currentData() or "", holdMs=self.hold_ms.value(), doubleMs=self.double_ms.value(), captureNative=self.capture.isChecked())
            self.persist(new)
            self.refresh_devices()
        except Exception as e:
            QMessageBox.warning(self, "设置未保存", str(e))

    def set_autostart(self, checked):
        try:
            if getattr(sys, "frozen", False):
                argv = [sys.executable, "--background"]
            else:
                pythonw = str(Path(sys.executable).with_name("pythonw.exe"))
                argv = [pythonw, str(Path(__file__).resolve().parents[1] / "launcher.py"), "--background"]
            import subprocess
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
                if checked:
                    winreg.SetValueEx(key, "MiRemoteWindows", 0, winreg.REG_SZ, subprocess.list2cmdline(argv))
                else:
                    try:
                        winreg.DeleteValue(key, "MiRemoteWindows")
                    except FileNotFoundError:
                        pass
            new = copy.deepcopy(self.config)
            new["settings"]["startup"] = checked
            self.persist(new)
        except Exception as e:
            self.autostart.setChecked(not checked)
            QMessageBox.warning(self, "自动启动未设置", str(e))

    def export_config(self):
        answer = QMessageBox.warning(
            self, "导出完整配置",
            "备份可能包含命令、输入文本、设备地址和本机路径，请妥善保管。\n"
            "如需向他人反馈问题，请使用「导出诊断」。\n\n继续导出完整配置吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出 Windows 配置", "MiRemote-Windows-config.json", "JSON (*.json)")
        if path:
            save(self.config, path)

    def import_config(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入 Windows 配置", "", "JSON (*.json)")
        if path:
            try:
                new = load(path)
                self.persist(new)
                self.vid.setText(f"{new['settings']['remoteVendorID']:04X}")
                self.pid.setText(f"{new['settings']['remoteProductID']:04X}")
                self.hold_ms.setValue(new["settings"]["holdMs"])
                self.double_ms.setValue(new["settings"]["doubleMs"])
                self.capture.setChecked(new["settings"].get("captureNative", True))
                self.voice_enabled.setChecked(new["voice"]["enabled"])
                self.voice_source.setCurrentIndex(0 if new["voice"]["source"] == "remote" else 1)
                self.transport.setCurrentIndex(0 if new["voice"]["transport"] == "buffered" else 1)
                self.gain.setValue(new["voice"].get("gainDB", 0))
                self.select_voice_profile(self.voice_profile.currentText())
                self.refresh_audio()
                self.refresh_devices()
                self.append_log("Windows 配置已导入；开机启动仍需通过勾选手动设置")
            except Exception as e:
                QMessageBox.warning(self, "导入未完成", str(e))

    def export_diagnostics(self):
        path, _ = QFileDialog.getSaveFileName(self, "导出诊断", "MiRemote-diagnostics.json", "JSON (*.json)")
        if path:
            # Never export rendered health text, event logs or the raw config.
            report = {
                "version": __version__,
                "windows_build": sys.getwindowsversion().build,
                "matched_remote_devices": self.matched_remote_devices,
                "observed_keys": [key for key in KEYS if key in self.observed_keys],
                "monitoring": self.controller.running,
                "capture_native_requested": self.config["settings"].get("captureNative", True) is True,
                "voice_enabled": self.config["voice"]["enabled"] is True,
                "hardware_tested": False,
            }
            Path(path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    def create_tray(self):
        icon = QPixmap(32, 32)
        icon.fill(QColor("#293253"))
        icon_path = Path(__file__).resolve().parent / "data" / "app-icon.png"
        app_icon = QIcon(str(icon_path)) if icon_path.exists() else QIcon(icon)
        self.setWindowIcon(app_icon)
        if not self.smoke and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(app_icon, self)
            self.tray.setToolTip("MiRemote · 小米遥控器")
            menu = QMenu()
            menu.addAction("打开控制台", self.show_normal)
            self.tray_toggle_action=menu.addAction("暂停遥控", self.toggle)
            menu.addAction("退出", self.quit_app)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(lambda why: self.show_normal() if why == QSystemTrayIcon.ActivationReason.DoubleClick else None)
            self.tray.show()

    def show_normal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def notify(self, text):
        self.append_log("收到本机 AI 提醒")
        if self.tray:
            self.tray.showMessage("MiRemote", text)

    def overlay_key(self, key):
        if self.overlay_dialog:
            self.overlay_dialog.remote_key(key)

    def show_overlay(self, name):
        if self.overlay_dialog:
            return
        previous = w.GetForegroundWindow()
        if name in {"window_picker", "app_wheel"}:
            rows = [(f"{proc} · {title}", hwnd) for hwnd, title, proc in w.windows() if hwnd != int(self.winId())]
            if name == "app_wheel":
                seen = set()
                rows = [(label, value) for label, value in rows if not (label.split(" · ")[0] in seen or seen.add(label.split(" · ")[0]))]
            title = "选择窗口" if name == "window_picker" else "选择应用"
        elif name == "system_menu":
            rows = [("显示桌面", "show_desktop"), ("任务视图", "mission_control"), ("上一个应用", "previous_app"), ("下一个应用", "next_app"), ("左侧桌面", "space_left"), ("右侧桌面", "space_right"), ("播放／暂停", "play_pause"), ("静音", "mute"), ("锁定电脑", "lock_screen")]
            title = "系统功能"
        else:
            title = "当前场景按键说明"
            rows = [(f"{LABELS[k]}  ·  {describe(binding_for(self.config, self.controller.engine.profile, k).get('tap'))}", None) for k in KEYS]
        dialog = self.overlay_dialog = OverlayDialog(title, rows, self)
        self.controller.overlay_active = True
        self.controller.mouse.reset()
        self.controller.engine.reset()
        def finished(result):
            selected = dialog.selected_value() if result == QDialog.DialogCode.Accepted else None
            self.overlay_dialog = None
            self.controller.overlay_active = False
            self.controller.engine.reset()
            try:
                if isinstance(selected, int):
                    w.focus(selected)
                else:
                    if previous:
                        w.focus(previous)
                    if selected:
                        self.controller.run_action(action("system", value=selected))
            except Exception as e:
                self.append_log(f"浮层操作未完成 ({type(e).__name__})")
            dialog.deleteLater()
        dialog.finished.connect(finished)
        dialog.show()
        if name == "app_wheel":
            QTimer.singleShot(5000, lambda: dialog.reject() if self.overlay_dialog is dialog else None)

    def closeEvent(self, event):
        if not self.quitting and self.tray and self.tray.isVisible():
            self.hide()
            event.ignore()
        else:
            self.controller.close()
            event.accept()

    def quit_app(self):
        self.quitting = True
        self.close()
        QApplication.instance().quit()
