from __future__ import annotations

import ctypes as C
from ctypes import wintypes as W
import re
import time
from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, Signal
from PySide6.QtWidgets import QWidget
from . import win32 as w
from .input_gate import InputGate, PendingKey


class RID(C.Structure):
    _fields_ = [("page", W.USHORT), ("usage", W.USHORT), ("flags", W.DWORD), ("hwnd", W.HWND)]


class RIDLIST(C.Structure):
    _fields_ = [("device", W.HANDLE), ("type", W.DWORD)]


class HEADER(C.Structure):
    _fields_ = [("type", W.DWORD), ("size", W.DWORD), ("device", W.HANDLE), ("wparam", W.WPARAM)]


class KEYBOARD(C.Structure):
    _fields_ = [("scan", W.USHORT), ("flags", W.USHORT), ("reserved", W.USHORT), ("vk", W.USHORT), ("message", W.UINT), ("extra", W.ULONG)]


class LLKEY(C.Structure):
    _fields_ = [("vk", W.DWORD), ("scan", W.DWORD), ("flags", W.DWORD), ("time", W.DWORD), ("extra", w.ULONG_PTR)]


GetRawInputDeviceList = w.bind(w.user32, "GetRawInputDeviceList", W.UINT, C.POINTER(RIDLIST), C.POINTER(W.UINT), W.UINT)
GetRawInputDeviceInfo = w.bind(w.user32, "GetRawInputDeviceInfoW", W.UINT, W.HANDLE, W.UINT, W.LPVOID, C.POINTER(W.UINT))
GetRawInputData = w.bind(w.user32, "GetRawInputData", W.UINT, W.HANDLE, W.UINT, W.LPVOID, C.POINTER(W.UINT), W.UINT)
Register = w.bind(w.user32, "RegisterRawInputDevices", W.BOOL, C.POINTER(RID), W.UINT, W.UINT)
GetMessageTime = w.bind(w.user32, "GetMessageTime", W.LONG)
HookProc = C.WINFUNCTYPE(w.LRESULT, C.c_int, W.WPARAM, W.LPARAM)
SetHook = w.bind(w.user32, "SetWindowsHookExW", W.HANDLE, C.c_int, HookProc, W.HINSTANCE, W.DWORD)
Unhook = w.bind(w.user32, "UnhookWindowsHookEx", W.BOOL, W.HANDLE)
CallNext = w.bind(w.user32, "CallNextHookEx", w.LRESULT, W.HANDLE, C.c_int, W.WPARAM, W.LPARAM)

NATIVE = {38: "up", 40: "down", 37: "left", 39: "right", 13: "ok", 116: "voice", 36: "home", 93: "menu", 192: "tv", 94: "power", 95: "power", 8: "back", 27: "back", 175: "volUp", 174: "volDown"}


def device_path(handle):
    n = W.UINT()
    if GetRawInputDeviceInfo(handle, 0x20000007, None, C.byref(n)) == 0xFFFFFFFF or not n.value:
        return ""
    buf = C.create_unicode_buffer(n.value + 1)
    if GetRawInputDeviceInfo(handle, 0x20000007, buf, C.byref(n)) == 0xFFFFFFFF:
        return ""
    return buf.value


def devices():
    n = W.UINT()
    if GetRawInputDeviceList(None, C.byref(n), C.sizeof(RIDLIST)) == 0xFFFFFFFF:
        raise C.WinError(C.get_last_error())
    buf = (RIDLIST * n.value)()
    count = GetRawInputDeviceList(buf, C.byref(n), C.sizeof(RIDLIST))
    if count == 0xFFFFFFFF:
        raise C.WinError(C.get_last_error())
    return [{"path": device_path(r.device), "type": r.type, "handle": r.device} for r in buf[:count]]


def matches(path, settings):
    if settings.get("remoteDevicePath"):
        return path.casefold() == settings["remoteDevicePath"].casefold()
    path = path.lower()
    vid, pid = settings["remoteVendorID"], settings["remoteProductID"]
    return bool(re.search(rf"vid[_&](?:[0-9a-f]{{4}})?{vid:04x}(?=[_&#])", path) and re.search(rf"pid[_&]{pid:04x}(?=[_&#])", path))


class NativeFilter(QAbstractNativeEventFilter):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def nativeEventFilter(self, kind, message):
        msg = W.MSG.from_address(int(message))
        try:
            if msg.message == 0x00FF:
                self.owner.raw(msg.lParam, msg.time)
            elif msg.message == 0x00FE:
                self.owner.paths.clear()
                self.owner.removed.emit()
        except Exception as e:
            self.owner.log.emit(f"输入通道异常 ({type(e).__name__})")
        return False, 0


class InputService(QObject):
    button = Signal(str, bool, bool)  # key, down, captured
    observed = Signal(str, int, bool)
    removed = Signal()
    log = Signal(str)
    learned = Signal(int)

    def __init__(self, app, config):
        super().__init__()
        self.app, self.config = app, config
        self.window = QWidget()
        self.window.setWindowTitle("MiRemote Input Receiver")
        self.filter = NativeFilter(self)
        self.hook = None
        self.hook_callback = HookProc(self.low_level)
        self.gate = InputGate(self.replay)
        self.paths = {}
        self.running = False
        self.learning = False
        self.learned_vk = None
        self.timer = QTimer(self)
        self.timer.setInterval(10)
        self.timer.timeout.connect(lambda: self.gate.expire(time.monotonic()))

    def start(self):
        if self.running:
            return
        hwnd = int(self.window.winId())
        rid = (RID * 1)(RID(1, 6, 0x100 | 0x2000, hwnd))
        if not Register(rid, 1, C.sizeof(RID)):
            raise C.WinError(C.get_last_error())
        self.app.installNativeEventFilter(self.filter)
        self.running = True
        if self.config["settings"].get("captureNative", True):
            self.hook = SetHook(13, self.hook_callback, w.GetModuleHandleW(None), 0)
            if not self.hook:
                self.log.emit("兼容捕获不可用，已降为监听；原生按键可能同时生效")
        self.timer.start()
        self.log.emit("按键通道已启动" + (" · 防重复捕获已启用" if self.hook else " · 监听模式"))

    def stop(self):
        self.running = False
        self.learning = False
        self.learned_vk = None
        self.timer.stop()
        if self.hook:
            Unhook(self.hook)
            self.hook = None
        self.gate.expire(time.monotonic(), all_events=True)
        rid = (RID * 1)(RID(1, 6, 1, None))
        Register(rid, 1, C.sizeof(RID))
        self.app.removeNativeEventFilter(self.filter)
        self.paths.clear()

    def replay(self, event):
        try:
            w.send([w.key_input(event.vk, event.up, event.scan, event.extended)])
        except Exception as e:
            self.log.emit(f"恢复键盘事件失败 ({type(e).__name__})")

    def low_level(self, code, wp, lp):
        if code >= 0 and self.running:
            event = LLKEY.from_address(lp)
            candidates = set(NATIVE) | {int(k) for k in self.config.get("learnedKeys", {})}
            if event.extra != w.TAG and not event.flags & 0x10 and event.vk in candidates:
                self.gate.add(PendingKey(event.vk, event.scan, bool(event.flags & 0x80), bool(event.flags & 1), event.time, time.monotonic()))
                return 1
        return CallNext(self.hook, code, wp, lp)

    def raw(self, handle, timestamp):
        size = W.UINT()
        if GetRawInputData(handle, 0x10000003, None, C.byref(size), C.sizeof(HEADER)) == 0xFFFFFFFF:
            return
        buf = C.create_string_buffer(size.value)
        if GetRawInputData(handle, 0x10000003, buf, C.byref(size), C.sizeof(HEADER)) == 0xFFFFFFFF:
            return
        header = HEADER.from_buffer(buf)
        if header.type != 1 or not header.device:
            return
        k = KEYBOARD.from_buffer(buf, C.sizeof(HEADER))
        if header.device not in self.paths:
            self.paths[header.device] = device_path(header.device)
        path = self.paths[header.device]
        remote = matches(path, self.config["settings"])
        captured = self.gate.classify(k.vk, k.scan, bool(k.flags & 1), timestamp, remote)
        if not remote:
            return
        self.observed.emit(path, k.vk, not bool(k.flags & 1))
        if self.learning:
            if not k.flags & 1:
                self.learned_vk = k.vk
            elif self.learned_vk == k.vk:
                self.learning = False
                self.learned_vk = None
                self.learned.emit(k.vk)
            return
        key = self.config.get("learnedKeys", {}).get(str(k.vk), NATIVE.get(k.vk))
        if key:
            self.button.emit(key, not bool(k.flags & 1), captured)
