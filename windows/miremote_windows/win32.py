"""Small, explicitly typed 64-bit Win32 boundary. No drivers are installed."""
from __future__ import annotations

import ctypes as C
from ctypes import wintypes as W
import os
import subprocess
import sys
from contextlib import contextmanager

sys.coinit_flags = 0  # UI Automation workers and BLE use separate MTA threads.

user32 = C.WinDLL("user32", use_last_error=True)
kernel32 = C.WinDLL("kernel32", use_last_error=True)
ULONG_PTR = C.c_size_t
LRESULT = C.c_ssize_t
TAG = 0x4D495257


class MOUSEINPUT(C.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD), ("dwFlags", W.DWORD), ("time", W.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(C.Structure):
    _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD), ("time", W.DWORD), ("dwExtraInfo", ULONG_PTR)]


class INPUTUNION(C.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(C.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", W.DWORD), ("u", INPUTUNION)]


def bind(dll, name, restype, *args):
    f = getattr(dll, name)
    f.restype, f.argtypes = restype, list(args)
    return f


SendInput = bind(user32, "SendInput", W.UINT, W.UINT, C.POINTER(INPUT), C.c_int)
GetForegroundWindow = bind(user32, "GetForegroundWindow", W.HWND)
GetWindowThreadProcessId = bind(user32, "GetWindowThreadProcessId", W.DWORD, W.HWND, C.POINTER(W.DWORD))
GetWindowTextLengthW = bind(user32, "GetWindowTextLengthW", C.c_int, W.HWND)
GetWindowTextW = bind(user32, "GetWindowTextW", C.c_int, W.HWND, W.LPWSTR, C.c_int)
IsWindowVisible = bind(user32, "IsWindowVisible", W.BOOL, W.HWND)
ShowWindow = bind(user32, "ShowWindow", W.BOOL, W.HWND, C.c_int)
SetForegroundWindow = bind(user32, "SetForegroundWindow", W.BOOL, W.HWND)
OpenProcess = bind(kernel32, "OpenProcess", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
QueryFullProcessImageNameW = bind(kernel32, "QueryFullProcessImageNameW", W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD))
CloseHandle = bind(kernel32, "CloseHandle", W.BOOL, W.HANDLE)
GetModuleHandleW = bind(kernel32, "GetModuleHandleW", W.HMODULE, W.LPCWSTR)
SendMessageW = bind(user32, "SendMessageW", LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
EnumProc = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
EnumWindows = bind(user32, "EnumWindows", W.BOOL, EnumProc, W.LPARAM)
LockWorkStation = bind(user32, "LockWorkStation", W.BOOL)

VK = {"return": 13, "enter": 13, "escape": 27, "tab": 9, "space": 32, "delete": 8, "backspace": 8, "forward_delete": 46, "up_arrow": 38, "down_arrow": 40, "left_arrow": 37, "right_arrow": 39, "home": 36, "end": 35, "page_up": 33, "page_down": 34, "left_bracket": 219, "right_bracket": 221, "period": 190, "comma": 188, "grave": 192, "minus": 189, "equal": 187, "slash": 191, "backslash": 220, "semicolon": 186, "quote": 222, "left_ctrl": 162, "left_shift": 160, "left_alt": 164, "left_win": 91, "right_ctrl": 163, "right_shift": 161, "right_alt": 165, "right_win": 92, "ctrl": 162, "shift": 160, "alt": 164, "win": 91, "left_cmd": 162, "left_option": 164}
VK.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})
VK.update({f"f{i}": 111 + i for i in range(1, 25)})


def send(inputs):
    if not inputs:
        return
    buf = (INPUT * len(inputs))(*inputs)
    if SendInput(len(buf), buf, C.sizeof(INPUT)) != len(buf):
        raise OSError(C.get_last_error(), "Windows 未接受输入；目标窗口可能以更高权限运行")


def key_input(vk, up=False, scan=0, extended=False):
    flags = (2 if up else 0) | (1 if extended else 0)
    return INPUT(type=1, ki=KEYBDINPUT(vk, scan, flags, 0, TAG))


def stroke(key, mods=()):
    keys = [VK[m] for m in mods] + [VK[key]]
    send([key_input(k) for k in keys] + [key_input(k, True) for k in reversed(keys)])


def chord_down(key, mods=()):
    keys = [VK[m] for m in mods] + [VK[key]]
    send([key_input(k) for k in keys])
    return keys


def chord_up(keys):
    send([key_input(k, True) for k in reversed(keys)])


def type_text(text):
    inputs = []
    data = text.encode("utf-16-le")
    for i in range(0, len(data), 2):
        code = int.from_bytes(data[i:i+2], "little")
        inputs.extend([INPUT(type=1, ki=KEYBDINPUT(0, code, 4, 0, TAG)), INPUT(type=1, ki=KEYBDINPUT(0, code, 6, 0, TAG))])
    for i in range(0, len(inputs), 200):
        send(inputs[i:i+200])


def mouse(kind, dx=0, dy=0):
    flags = {"move": 1, "left_down": 2, "left_up": 4, "right_down": 8, "right_up": 16}
    if kind.endswith("_click"):
        side = kind.split("_")[0]
        mouse(side + "_down")
        mouse(side + "_up")
    else:
        send([INPUT(type=0, mi=MOUSEINPUT(dx, dy, 0, flags[kind], 0, TAG))])


def window_title(hwnd):
    buf = C.create_unicode_buffer(GetWindowTextLengthW(hwnd) + 1)
    GetWindowTextW(hwnd, buf, len(buf))
    return buf.value


def process_name(hwnd=None):
    hwnd = hwnd or GetForegroundWindow()
    pid = W.DWORD()
    GetWindowThreadProcessId(hwnd, C.byref(pid))
    h = OpenProcess(0x1000, False, pid.value)
    if not h:
        return ""
    try:
        buf, n = C.create_unicode_buffer(32768), W.DWORD(32768)
        return os.path.basename(buf.value) if QueryFullProcessImageNameW(h, 0, buf, C.byref(n)) else ""
    finally:
        CloseHandle(h)


def windows():
    result = []
    @EnumProc
    def callback(hwnd, _):
        if IsWindowVisible(hwnd):
            title = window_title(hwnd)
            if title and title not in {"Program Manager", "Windows Input Experience"}:
                result.append((hwnd, title, process_name(hwnd)))
        return True
    EnumWindows(callback, 0)
    return result


def focus(hwnd):
    ShowWindow(hwnd, 9)
    if not SetForegroundWindow(hwnd):
        raise RuntimeError("Windows 阻止了窗口切换，请先点击目标应用一次")


@contextmanager
def uia_window(hwnd):
    from comtypes import CoInitializeEx, CoUninitialize
    CoInitializeEx(0)
    try:
        from pywinauto import Desktop
        yield Desktop(backend="uia").window(handle=hwnd)
    finally:
        CoUninitialize()


def focus_input():
    hwnd = GetForegroundWindow()
    with uia_window(hwnd) as root:
        candidates = [c for c in root.descendants(control_type="Edit", depth=12) if c.is_visible() and c.is_enabled()]
        if len(candidates) != 1 or GetForegroundWindow() != hwnd:
            raise RuntimeError("未找到唯一可用输入框；请先在目标应用中选择输入位置")
        candidates[0].set_focus()


def steer_codex():
    hwnd = GetForegroundWindow()
    if process_name(hwnd).lower() != "codex.exe":
        raise RuntimeError("引导操作需要 Codex 位于前台")
    with uia_window(hwnd) as root:
        buttons = [b for b in root.descendants(control_type="Button", depth=14) if b.window_text() in {"引导", "Steer"} and b.is_visible() and b.is_enabled()]
        if len(buttons) != 1 or GetForegroundWindow() != hwnd:
            raise RuntimeError("未找到唯一可见的排队消息引导按钮")
        buttons[0].invoke()


def system(name):
    chords = {"mission_control": ("tab", ["win"]), "show_desktop": ("d", ["win"]), "next_app": ("tab", ["alt"]), "previous_app": ("tab", ["alt", "shift"]), "space_left": ("left_arrow", ["ctrl", "win"]), "space_right": ("right_arrow", ["ctrl", "win"]), "launchpad": ("left_win", []), "app_expose": ("tab", ["ctrl", "alt"])}
    media = {"volume_up": 175, "volume_down": 174, "mute": 173, "play_pause": 179, "media_next": 176, "media_prev": 177}
    if name in chords:
        stroke(*chords[name])
    elif name in media:
        send([key_input(media[name]), key_input(media[name], True)])
    elif name == "lock_screen":
        LockWorkStation()
    elif name == "display_sleep":
        SendMessageW(0xFFFF, 0x0112, 0xF170, 2)
    elif name == "codex_steer_queued":
        steer_codex()
    elif name in {"next_app_window", "previous_app_window"}:
        items = [(h, t, p) for h, t, p in windows() if p.lower() == process_name().lower()]
        current = GetForegroundWindow()
        index = next((i for i, w in enumerate(items) if w[0] == current), 0)
        if items:
            focus(items[(index + (1 if name.startswith("next") else -1)) % len(items)][0])
    else:
        raise ValueError(f"未实现的系统动作: {name}")


def open_app(value):
    matches = [h for h, t, p in windows() if p.lower() == value.lower()]
    if matches:
        focus(matches[0])
    else:
        os.startfile(value)
