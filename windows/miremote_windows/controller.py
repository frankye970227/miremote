from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import os
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PySide6.QtCore import QObject, QTimer, Signal
from .config import binding_for, describe, stroke
from .engine import MappingEngine, MouseState
from .rawinput import InputService, NATIVE
from .voice import VoiceService
from . import win32 as w


class Controller(QObject):
    log = Signal(str)
    state = Signal(str)
    mode = Signal(str)
    key = Signal(str, bool)
    overlay = Signal(str)
    overlay_key = Signal(str)
    notification = Signal(str)
    running_changed = Signal(bool)
    profile_changed = Signal(str)
    action_finished = Signal(str)

    def __init__(self, app, config):
        super().__init__()
        self.config = config
        self.closed = False
        self.running = False
        self.mouse_active = False
        self.overlay_active = False
        self.engine = MappingEngine(config, self.run_action, self.layer_changed)
        self.mouse = MouseState(self.mouse_output)
        self.sim = MappingEngine(config, lambda a: self.log.emit("模拟动作 · " + describe(a)), lambda n: self.log.emit(f"模拟功能层 · {n}"))
        self.input = InputService(app, config)
        self.input.button.connect(self.input_event)
        self.input.log.connect(self.log)
        self.input.removed.connect(self.reset)
        self.voice = VoiceService(config)
        self.voice.log.connect(self.log)
        self.voice.status.connect(self.state)
        self.action_finished.connect(self.log)
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="MiRemote action")
        self.jobs = []
        self.macros = deque()
        self.macro_deadline = 0
        self.macro_target = None
        self.macro_focus_pending = False
        self.last_mouse = 0
        self.server = None
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.last_profile_check = 0
        self.last_tick = time.monotonic()

    def start(self):
        if self.running:
            return
        self.input.start()
        self.running = True
        self.voice.start()
        self.start_notifications()
        self.running_changed.emit(True)
        self.state.emit("按键服务运行中 · 等待实体遥控器")

    def stop(self):
        self.running = False
        self.input.stop()
        self.voice.stop()
        self.reset()
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        self.running_changed.emit(False)
        self.state.emit("已暂停")

    def reset(self):
        self.engine.reset()
        self.mouse.reset()
        self.mouse_active = False
        self.macros.clear()
        self.macro_focus_pending = False
        self.voice.pipeline.abort()
        self.voice.release_computer_key()
        self.layer_changed(0)

    def apply(self, config):
        was_running = self.running
        if was_running:
            self.stop()
        self.config = config
        self.input.config = config
        self.engine.config = config
        self.sim.config = config
        self.sim.reset()
        self.voice.config = config
        self.voice.pipeline.config = config
        if was_running:
            self.start()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stop()
        self.timer.stop()
        self.voice.close()
        for p, started in self.jobs:
            if p.poll() is None:
                p.terminate()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def layer_changed(self, layer):
        self.mode.emit("鼠标模式" if self.mouse_active else (f"App 控制模式 · 层 {layer}" if layer else "基础输入模式"))

    def input_event(self, key, down, captured):
        if not self.running:
            return
        self.key.emit(key, down)
        self.log.emit(f"实体按键 · {key} {'↓' if down else '↑'}" + ("" if captured else " · 原生事件未拦截"))
        if key == "voice" and self.config["voice"]["enabled"]:
            self.voice.voice_key(down)
            return
        if self.overlay_active:
            if down:
                self.overlay_key.emit(key)
            return
        now = time.monotonic()
        if self.mouse_active and key in MouseState.captured:
            self.mouse.event(key, down, now)
            self.last_mouse = now
            return
        # Identity mappings need no duplicate SendInput in monitor/fail-open mode.
        b = binding_for(self.config, self.engine.profile, key)
        a = self.engine.tap_action(b, key)
        native = {"up": "up_arrow", "down": "down_arrow", "left": "left_arrow", "right": "right_arrow", "ok": "return", "home": "home", "menu": "menu", "tv": "grave", "back": "delete"}
        passthrough = not captured and a == stroke(native.get(key, ""))
        self.engine.event(key, down, now, passthrough)

    def simulate(self, key, down):
        self.key.emit(key, down)
        self.sim.event(key, down, time.monotonic())

    def tick(self):
        now = time.monotonic()
        if now - self.last_tick > 2:
            self.reset()  # sleep/resume or a blocked UI invalidates held input
        self.last_tick = now
        self.sim.advance(now)
        if not self.running:
            return
        self.engine.advance(now)
        if now - self.last_profile_check >= 0.4:
            self.last_profile_check = now
            profile = w.process_name()
            if self.voice.computer_rule is not None and w.GetForegroundWindow()!=self.voice.computer_target:
                self.voice.release_computer_key()
            if profile and profile.lower() not in {"miremote-windows.exe", "python.exe", "pythonw.exe"}:
                candidate = next((p for p in self.config["profiles"] if p.lower() == profile.lower()), profile)
                if candidate != self.engine.profile:
                    self.mouse.reset()
                    self.engine.set_profile(candidate)
                    self.profile_changed.emit(candidate)
        if self.mouse_active:
            self.mouse.advance(now)
            dx, dy = self.mouse.delta(now)
            if dx or dy:
                w.mouse("move", dx, dy)
                self.last_mouse = now
            elif not self.mouse.pressed and not self.mouse.selecting and now - self.last_mouse >= 20:
                self.mouse_active = False
                self.mouse.reset()
                self.layer_changed(self.engine.layer)
        if self.macros and now >= self.macro_deadline:
            if self.macro_focus_pending and self.macros[0]["type"]=="focus_input":
                self.macro_target=w.GetForegroundWindow()
                self.macro_focus_pending=False
            if not self.macro_focus_pending and w.GetForegroundWindow() != self.macro_target:
                self.macros.clear()
                self.log.emit("前台窗口变化，已取消剩余宏")
            else:
                step = self.macros.popleft()
                if step["type"] == "delay":
                    self.macro_deadline = now + step["ms"] / 1000
                else:
                    self.run_action(step)
                    remaining=list(self.macros)
                    if step.get("type")=="system" and step.get("value") in {"next_app","previous_app","next_app_window","previous_app_window"} and remaining and remaining[-1]["type"]=="focus_input" and all(s["type"]=="delay" for s in remaining[:-1]):
                        self.macro_focus_pending=True
        for p, start in list(self.jobs):
            if p.poll() is not None:
                self.jobs.remove((p, start))
                self.log.emit(f"Shell 动作退出 · {p.returncode}")
            elif now - start >= 60:
                p.terminate()
                self.jobs.remove((p, start))
                self.log.emit("Shell 动作超过 60 秒，已终止主进程")

    def mouse_output(self, output):
        shortcuts = {"select_all": stroke("a", "ctrl"), "copy": stroke("c", "ctrl"), "paste": stroke("v", "ctrl"), "delete": stroke("delete")}
        if output in shortcuts:
            self.run_action(shortcuts[output])
        else:
            w.mouse(output)

    def run_action(self, a):
        if not self.running:
            return
        try:
            t = a["type"]
            self.log.emit("执行 · " + describe(a))
            if t == "key_stroke":
                w.stroke(a["key"], a.get("mods", []))
            elif t == "text":
                w.type_text(a["value"])
            elif t == "system":
                if a["value"] == "codex_steer_queued":
                    self.background(w.steer_codex)
                else:
                    w.system(a["value"])
            elif t == "open_app":
                w.open_app(a["value"])
            elif t == "shell":
                p = subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", a["value"]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
                self.jobs.append((p, time.monotonic()))
            elif t == "focus_input":
                self.background(w.focus_input)
            elif t == "mouse_mode":
                self.mouse.reset()
                self.mouse_active = not self.mouse_active
                self.last_mouse = time.monotonic()
                self.layer_changed(self.engine.layer)
            elif t == "overlay":
                self.mouse.reset()
                self.engine.reset()
                self.overlay.emit(a["value"])
            elif t == "window_cycle":
                if a.get("scope", "app") == "app":
                    w.system("next_app_window")
                else:
                    w.stroke("tab", ["alt"])
            elif t == "tab_jump":
                if a.get("index"):
                    w.stroke(str(a["index"]), ["ctrl"])
                else:
                    w.stroke("tab", ["ctrl"] + (["shift"] if a.get("dir", 1) < 0 else []))
            elif t == "macro":
                # Breadth is bounded by validation; flatten nesting without recursion in the UI tick.
                self.macro_target = w.GetForegroundWindow()
                def flatten(steps):
                    for s in steps:
                        if s["type"] == "macro":
                            yield from flatten(s["steps"])
                        else:
                            yield s
                expanded = list(flatten(a["steps"]))
                if len(expanded) > 1000:
                    raise ValueError("展开后的宏超过 1000 步")
                self.macros = deque(expanded)
                self.macro_deadline = 0
                self.macro_focus_pending = False
        except Exception as e:
            self.log.emit(f"动作未完成 ({type(e).__name__})")

    def background(self, fn):
        target = w.GetForegroundWindow()
        def run():
            try:
                if w.GetForegroundWindow() != target:
                    return
                fn()
            except Exception as e:
                self.action_finished.emit(f"辅助功能动作未完成 ({type(e).__name__})")
        self.pool.submit(run)

    def start_notifications(self):
        if self.server:
            return
        owner = self
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length", "0"))
                if self.path != "/notify" or not 0 < n <= 4096:
                    self.send_error(400)
                    return
                try:
                    data = json.loads(self.rfile.read(n))
                    name = str(data.get("app", "AI 工具"))[:80]
                    event = data.get("event")
                    if event not in {"approval", "complete", "error"}:
                        raise ValueError("unknown event")
                    owner.notification.emit(f"{name} · " + {"approval": "等待你处理", "complete": "任务完成", "error": "任务出错"}[event])
                    self.send_response(204)
                    self.end_headers()
                except Exception:
                    self.send_error(400)
            def log_message(self, *args):
                pass
        try:
            self.server = ThreadingHTTPServer(("127.0.0.1", 39497), Handler)
            self.server.daemon_threads = True
            threading.Thread(target=self.server.serve_forever, name="MiRemote notifications", daemon=True).start()
        except OSError as e:
            self.log.emit(f"本地 AI 提醒接口不可用 ({type(e).__name__})")
