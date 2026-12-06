"""Deterministic gesture/layer state machines ported from MappingEngine/MouseModeState."""
from __future__ import annotations

from dataclasses import dataclass
from .config import binding_for, stroke


@dataclass
class Press:
    at: float
    binding: dict
    fired: bool = False
    repeat_at: float | None = None
    passthrough: bool = False


class MappingEngine:
    def __init__(self, config, emit, changed=lambda _: None):
        self.config, self.emit, self.changed = config, emit, changed
        self.profile = "global"
        self.locked = 0
        self.momentary = {}
        self.pressed = {}
        self.pending = {}
        self.last_activity = 0

    @property
    def layer(self):
        return next(reversed(self.momentary.values())) if self.momentary else self.locked

    def reset(self):
        self.pressed.clear()
        self.pending.clear()
        self.momentary.clear()
        self.locked = 0
        self.changed(0)

    def set_profile(self, profile):
        if self.profile != profile:
            old=self.layer
            self.pressed.clear()
            self.pending.clear()
            self.momentary.clear()
            self.profile = profile
            if old!=self.layer:
                self.changed(self.layer)

    def fire(self, a, key):
        if not a:
            return
        old = self.layer
        if a["type"] == "layer_toggle":
            self.locked = 0 if self.locked == a["value"] else a["value"]
        elif a["type"] == "layer_momentary":
            self.momentary[key] = a["value"]
        else:
            self.emit(a)
        if old != self.layer:
            self.changed(self.layer)

    def tap_action(self, binding, key):
        # Keep the original's base text-editing model; application overrides live in layer 2.
        if not self.layer and key in {"up", "down", "left", "right", "back"}:
            return stroke("delete" if key == "back" else f"{key}_arrow")
        return binding.get("layers", {}).get(str(self.layer), binding.get("tap"))

    def effective_binding(self,key):
        b=binding_for(self.config,self.profile,key)
        if not self.layer:
            if key in {"up","down","left","right","back"}:
                b["tap"]=stroke("delete" if key=="back" else key+"_arrow")
                b.pop("double",None)
                b.pop("hold",None)
                if key=="back" and self.config["settings"].get("deleteAllOnHold"):
                    b["hold"]={"type":"macro","steps":[stroke("a","ctrl"),stroke("delete")]}
            if key=="ok":
                explicit=self.config["profiles"].get(self.profile,{}).get("ok",{}).get("tap") if self.profile!="global" else None
                b["tap"]=explicit or stroke("return")
                if b.get("double",{}).get("type")!="layer_toggle":
                    b.pop("double",None)
        return b

    def event(self, key, down, now, passthrough=False):
        self.advance(now)
        self.last_activity = now
        if down:
            if key in self.pressed:
                return
            b = self.effective_binding(key)
            p = self.pressed[key] = Press(now, b, passthrough=passthrough)
            if key in {"up", "down", "left", "right"} and "ok" in self.pressed:
                owner = self.pressed["ok"]
                gesture = owner.binding.get("gesture", {}).get(key)
                if gesture:
                    owner.fired = p.fired = True
                    self.pending.pop("ok", None)
                    self.fire(gesture, key)
                    return
            if key in self.pending:
                deadline, single = self.pending.pop(key)
                if now <= deadline:
                    p.fired = True
                    self.fire(b["double"], key)
                    return
                self.fire(single, key)
            # Only unambiguous taps execute on down. hold/double keys must wait.
            if not b.get("hold") and not b.get("double") and not b.get("gesture"):
                if not passthrough:
                    self.fire(self.tap_action(b, key), key)
                p.fired = True
                if key in {"up", "down", "left", "right", "back", "volUp", "volDown"}:
                    p.repeat_at = now + 0.4
        else:
            p = self.pressed.pop(key, None)
            if not p:
                return
            old = self.layer
            self.momentary.pop(key, None)
            if old != self.layer:
                self.changed(self.layer)
            if not p.fired and not p.passthrough:
                a = self.tap_action(p.binding, key)
                delay = self.config["settings"]["doubleMs"] / 1000
                if p.binding.get("double") and delay:
                    self.pending[key] = (now + delay, a)
                else:
                    self.fire(a, key)

    def advance(self, now):
        for key, (deadline, a) in list(self.pending.items()):
            if now >= deadline:
                del self.pending[key]
                self.fire(a, key)
        hold = self.config["settings"]["holdMs"] / 1000
        for key, p in list(self.pressed.items()):
            if not p.fired and p.binding.get("hold") and now - p.at >= hold:
                p.fired = True
                self.fire(p.binding["hold"], key)
            if p.repeat_at is not None and now >= p.repeat_at and not p.passthrough:
                self.fire(self.tap_action(p.binding, key), key)
                p.repeat_at = now + (0.05 if key == "back" else 0.1)
        if self.locked and not self.pressed and now - self.last_activity >= 20:
            self.locked = 0
            self.changed(self.layer)


class MouseState:
    """Original single-thumb behavior, including latched drag selection."""
    captured = {"up", "down", "left", "right", "ok", "menu", "tv", "back"}

    def __init__(self, emit):
        self.emit = emit
        self.pressed = {}
        self.selecting = False
        self.pending_click = None
        self.consumed = set()
        self.second = False

    def reset(self):
        if self.selecting:
            self.emit("left_up")
        self.pressed.clear()
        self.consumed.clear()
        self.selecting = self.second = False
        self.pending_click = None

    def event(self, key, down, now):
        self.advance(now)
        if down:
            if key in self.pressed:
                return
            self.pressed[key] = now
            if key != "ok" and self.pending_click is not None:
                self.pending_click = None
                self.emit("left_click")
            if key == "ok":
                if self.selecting:
                    self.selecting = False
                    for d in ("up", "down", "left", "right"):
                        self.pressed.pop(d, None)
                    self.emit("left_up")
                    self.consumed.add(key)
                elif self.pending_click is not None:
                    self.pending_click = None
                    self.second = True
            if key in {"menu", "back", "tv"}:
                if self.selecting:
                    self.selecting = False
                    self.emit("left_up")
                if key != "tv":
                    self.emit("right_click" if key == "menu" else "delete")
        else:
            if key not in self.pressed:
                return
            del self.pressed[key]
            if key not in self.consumed:
                if key == "ok":
                    if self.second:
                        self.emit("select_all")
                        self.second = False
                    else:
                        self.pending_click = now + 0.25
                elif key == "tv":
                    self.emit("copy")
            self.consumed.discard(key)

    def advance(self, now):
        if self.pending_click is not None and now >= self.pending_click:
            self.pending_click = None
            self.emit("left_click")
        for key in ("ok", "tv"):
            if key in self.pressed and key not in self.consumed and now - self.pressed[key] >= 0.5:
                self.consumed.add(key)
                if key == "ok":
                    self.selecting = True
                    self.second = False
                    self.emit("left_down")
                else:
                    self.emit("paste")

    def delta(self, now):
        dirs = {k: t for k, t in self.pressed.items() if k in {"up", "down", "left", "right"}}
        if not dirs:
            return 0, 0
        elapsed = max(0, now - min(dirs.values()))
        speed = min(8, 2 + elapsed * 4) if self.selecting else min(40, 4 + elapsed * 24)
        return round((("right" in dirs) - ("left" in dirs)) * speed), round((("down" in dirs) - ("up" in dirs)) * speed)
