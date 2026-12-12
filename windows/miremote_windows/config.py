"""Action contracts and default mental model adapted from AppServices/Contracts.swift."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

KEYS = ("power", "voice", "up", "down", "left", "right", "ok", "back", "home", "menu", "tv", "volUp", "volDown")
LABELS = dict(zip(KEYS, ("电源", "语音", "上", "下", "左", "右", "确认", "返回", "主页", "菜单", "TV", "音量 +", "音量 −")))
TYPES = {"key_stroke", "system", "open_app", "shell", "voice", "layer_momentary", "layer_toggle", "window_cycle", "tab_jump", "focus_input", "mouse_mode", "macro", "overlay", "none", "text", "delay"}
SYSTEMS = {"volume_up", "volume_down", "mute", "play_pause", "media_next", "media_prev", "mission_control", "show_desktop", "next_app", "previous_app", "space_left", "space_right", "lock_screen", "display_sleep", "app_expose", "launchpad", "next_app_window", "previous_app_window", "codex_steer_queued"}
OVERLAYS = {"window_picker", "app_wheel", "system_menu", "tutorial"}
KEY_NAMES = {"return", "enter", "escape", "tab", "space", "delete", "backspace", "forward_delete", "up_arrow", "down_arrow", "left_arrow", "right_arrow", "home", "end", "page_up", "page_down", "left_bracket", "right_bracket", "period", "comma", "grave", "minus", "equal", "slash", "backslash", "semicolon", "quote", "left_ctrl", "left_shift", "left_alt", "left_win", "left_option", "left_cmd", "right_ctrl", "right_shift", "right_alt", "right_win"} | set("abcdefghijklmnopqrstuvwxyz0123456789") | {f"f{i}" for i in range(1, 25)}
MODS = {"ctrl", "shift", "alt", "win", "left_ctrl", "left_shift", "left_alt", "left_win", "left_option", "left_cmd", "right_ctrl", "right_shift", "right_alt", "right_win"}


def action(kind: str, **values):
    return {"type": kind, **values}


def stroke(key: str, *mods: str):
    return action("key_stroke", key=key, mods=list(mods))


def default_config():
    g = {
        k: {"tap": stroke(f"{k}_arrow")} for k in ("up", "down", "left", "right")
    }
    g.update({
        "ok": {"tap": stroke("return")},
        "back": {"tap": stroke("delete")},
        "home": {"tap": action("system", value="mission_control"), "hold": action("overlay", value="tutorial")},
        "menu": {"tap": action("overlay", value="window_picker"), "hold": action("overlay", value="system_menu")},
        "tv": {"tap": action("layer_toggle", value=2), "hold": action("overlay", value="app_wheel")},
        "power": {"tap": action("system", value="display_sleep"), "hold": action("mouse_mode")},
        "volUp": {"tap": action("system", value="volume_up")},
        "volDown": {"tap": action("system", value="volume_down")},
        "voice": {"tap": action("voice")},
    })
    ai = {"ok": stroke("return"), "back": stroke("escape"), "up": stroke("up_arrow"), "down": stroke("down_arrow"), "menu": stroke("tab", "shift"), "home": stroke("c", "ctrl"), "power": action("focus_input")}
    for key, direction in (("left", -1), ("right", 1), ("volUp", 1), ("volDown", -1)):
        ai[key] = action("tab_jump", dir=direction)
    for k, a in ai.items():
        g[k].setdefault("layers", {})["2"] = a
    g["up"].setdefault("layers", {})["1"] = action("system", value="volume_up")
    g["down"].setdefault("layers", {})["1"] = action("system", value="volume_down")
    browser = {
        "left": {"layers": {"2": action("tab_jump", dir=-1)}},
        "right": {"layers": {"2": action("tab_jump", dir=1)}},
        "home": {"layers": {"2": stroke("l", "ctrl")}},
        "back": {"layers": {"2": stroke("left_arrow", "alt")}},
    }
    config = {
        "version": 8, "platform": "windows",
        "settings": {"holdMs": 350, "doubleMs": 250, "remoteVendorID": 0x2717, "remoteProductID": 0x32B8, "voiceOutputDevice": "CABLE Input", "captureNative": True, "remoteDevicePath": "", "startup": False},
        "profiles": {
            "global": g, "chrome.exe": copy.deepcopy(browser), "msedge.exe": copy.deepcopy(browser),
            "WindowsTerminal.exe": {"ok": {"hold": stroke("c", "ctrl")}},
            "Code.exe": {"menu": {"layers": {"2": stroke("p", "ctrl", "shift")}}},
        },
        "voiceProfiles": {"global": {"keyName": "v", "mods": ["ctrl", "alt"], "mode": "hold"}},
        "voice": {"enabled": False, "source": "remote", "device": "", "inputDevice": "", "gainDB": 0.0, "transport": "buffered"},
    }
    from .presets import upgrade
    return upgrade(config)


def validate_action(a, depth=0):
    if depth > 8 or not isinstance(a, dict) or a.get("type") not in TYPES:
        raise ValueError("动作类型无效，或宏嵌套超过 8 层")
    t = a["type"]
    if t == "key_stroke":
        if a.get("key") not in KEY_NAMES or not isinstance(a.get("mods", []), list) or any(m not in MODS for m in a.get("mods", [])):
            raise ValueError("键名或修饰键无效")
    if t in {"system", "overlay"} and a.get("value") not in (SYSTEMS if t == "system" else OVERLAYS):
        raise ValueError(f"未知 {t} 动作: {a.get('value')}")
    if t in {"open_app", "shell", "text"} and not isinstance(a.get("value"), str):
        raise ValueError("动作 value 必须是文本")
    if t in {"layer_toggle", "layer_momentary"} and (type(a.get("value")) is not int or not 1 <= a["value"] <= 9):
        raise ValueError("功能层必须为 1–9")
    if t == "delay" and (type(a.get("ms")) is not int or not 0 <= a["ms"] <= 60_000):
        raise ValueError("宏延时必须为 0–60000 毫秒")
    if t == "tab_jump" and not (a.get("dir") in (-1, 1) or type(a.get("index")) is int and 1 <= a["index"] <= 9):
        raise ValueError("标签跳转需要 dir=±1 或 index=1–9")
    if t == "window_cycle" and a.get("scope", "app") not in {"app", "global"}:
        raise ValueError("窗口范围无效")
    if t == "macro":
        if not isinstance(a.get("steps"), list) or len(a["steps"]) > 100:
            raise ValueError("宏最多包含 100 步")
        for s in a["steps"]:
            validate_action(s, depth + 1)


def validate(config):
    if not isinstance(config, dict) or config.get("platform") != "windows":
        raise ValueError("请选择 Windows 配置；Mac 配置中的应用标识和快捷键需要转换")
    settings = config.get("settings", {})
    if config.get("version") != 8 or not isinstance(settings, dict):
        raise ValueError("配置版本或 settings 结构无效")
    for name, low, high in (("holdMs", 100, 3000), ("doubleMs", 0, 1000), ("remoteVendorID", 0, 65535), ("remoteProductID", 0, 65535)):
        if type(settings.get(name)) is not int or not low <= settings[name] <= high:
            raise ValueError(f"{name} 必须在 {low}–{high} 之间")
    if type(settings.get("captureNative", True)) is not bool or not isinstance(settings.get("remoteDevicePath", ""), str):
        raise ValueError("设备捕获设置无效")
    learned = config.get("learnedKeys", {})
    if not isinstance(learned, dict) or any(not k.isdigit() or not 1 <= int(k) <= 255 or v not in KEYS for k, v in learned.items()):
        raise ValueError("学习键表无效")
    profiles = config.get("profiles")
    if not isinstance(profiles, dict) or "global" not in profiles:
        raise ValueError("缺少 global 场景")
    for name, profile in profiles.items():
        if not isinstance(name, str) or not isinstance(profile, dict):
            raise ValueError("场景结构无效")
        for key, binding in profile.items():
            if key not in KEYS or not isinstance(binding, dict):
                raise ValueError(f"无效遥控键: {key}")
            for slot, a in binding.items():
                if slot in {"tap", "hold", "double"}:
                    validate_action(a)
                elif slot in {"gesture", "layers"} and isinstance(a, dict):
                    for sub, child in a.items():
                        if sub not in (("up", "down", "left", "right") if slot == "gesture" else tuple(map(str, range(1, 10)))):
                            raise ValueError("无效手势或功能层")
                        validate_action(child)
                else:
                    raise ValueError(f"未知动作槽: {slot}")
    voice = config.get("voice", {})
    if not isinstance(voice, dict) or type(voice.get("enabled")) is not bool:
        raise ValueError("语音设置无效")
    if voice.get("source") not in {"remote", "computer"} or voice.get("transport") not in {"buffered", "live"}:
        raise ValueError("语音来源或转发模式无效")
    gain = voice.get("gainDB", 0)
    if type(gain) not in {float, int} or not -12 <= gain <= 24:
        raise ValueError("语音增益必须为 −12 至 24 dB")
    rules = config.get("voiceProfiles", {})
    if not isinstance(rules, dict) or "global" not in rules:
        raise ValueError("缺少全局语音快捷键规则")
    for rule in rules.values():
        if not isinstance(rule, dict) or rule.get("keyName") not in KEY_NAMES or rule.get("mode") not in {"hold", "toggle", "double"} or not isinstance(rule.get("mods", []), list) or any(m not in MODS for m in rule.get("mods", [])):
            raise ValueError("语音快捷键无效")
    return config


def binding_for(config, profile, key):
    base = copy.deepcopy(config["profiles"]["global"].get(key, {}))
    for slot, a in config["profiles"].get(profile, {}).get(key, {}).items():
        if slot in {"layers", "gesture"}:
            base.setdefault(slot, {}).update(copy.deepcopy(a))
        else:
            base[slot] = copy.deepcopy(a)
    return base


def config_path():
    return Path(os.environ.get("APPDATA", str(Path.home()))) / "MiRemoteWindows" / "config.json"


def load(path=None):
    path = Path(path) if path else config_path()
    if not path.exists():
        return default_config()
    from .presets import upgrade
    return upgrade(validate(json.loads(path.read_text(encoding="utf-8-sig"))))


def save(config, path=None):
    validate(config)
    path = Path(path) if path else config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def describe(a):
    """Summary for the UI, simulator and event log. Keep user payloads in the editor."""
    if not a:
        return "继承／未设置"
    t = a["type"]
    if t == "key_stroke":
        names = {"return": "回车", "enter": "回车", "escape": "Esc", "space": "空格", "delete": "退格删除", "backspace": "退格删除", "forward_delete": "Delete", "up_arrow": "↑", "down_arrow": "↓", "left_arrow": "←", "right_arrow": "→", "page_up": "Page Up", "page_down": "Page Down"}
        return " + ".join([*[m.removeprefix("left_").title() for m in a.get("mods", [])], names.get(a["key"], a["key"].upper())])
    if t == "system":
        return {"volume_up": "增大音量", "volume_down": "减小音量", "mute": "静音", "play_pause": "播放／暂停", "media_next": "下一首", "media_prev": "上一首", "mission_control": "任务视图", "show_desktop": "显示桌面", "next_app": "下一个应用", "previous_app": "上一个应用", "space_left": "左侧桌面", "space_right": "右侧桌面", "lock_screen": "锁定电脑", "display_sleep": "关闭显示器", "app_expose": "应用选择器", "launchpad": "开始菜单", "codex_steer_queued": "引导 Codex 排队消息", "next_app_window": "下一个应用窗口", "previous_app_window": "上一个应用窗口"}.get(a["value"], a["value"])
    if t == "overlay":
        return {"window_picker": "选择窗口", "app_wheel": "选择应用", "system_menu": "系统功能菜单", "tutorial": "当前按键说明"}.get(a["value"], a["value"])
    if t == "tab_jump":
        return f"跳转标签 {a['index']}" if type(a.get("index")) is int else ("下一个标签" if a.get("dir", 1) > 0 else "上一个标签")
    if t in {"layer_toggle", "layer_momentary"}:
        label = "切换功能层" if t == "layer_toggle" else "临时功能层"
        return f"{label} · {a['value']}"
    return {
        "text": "输入文本", "shell": "PowerShell 命令", "open_app": "打开应用",
        "mouse_mode": "切换鼠标模式", "focus_input": "聚焦输入框", "none": "不执行",
        "voice": "语音输入", "macro": "多步宏", "delay": "等待", "window_cycle": "切换窗口",
    }.get(t, "未知动作")
