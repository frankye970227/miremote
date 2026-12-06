"""All 17 source presets, with explicit Windows mappings and slot-wise merging."""
from __future__ import annotations
import copy
import json
from functools import lru_cache
from pathlib import Path
import re

CATALOG_VERSION=1
CATEGORIES={"work":"工作与聊天","layers":"功能模式","media":"媒体与演示","meetings":"会议"}
TARGETS={
    "ai_ghostty":("WindowsTerminal.exe",),
    "ai_codex_desktop":("Codex.exe",),
    "ai_chatgpt_desktop":("ChatGPT.exe",),
    "browser_chrome":("chrome.exe",),
    "browser_safari":("msedge.exe",),
    "ai_claude_desktop":("Claude.exe",),
    "chat_wechat":("Weixin.exe","WeChat.exe"),
    "media_iina":("mpv.exe",),
    "media_vlc":("vlc.exe",),
    "present_keynote":("POWERPNT.EXE",),
    "present_powerpoint":("POWERPNT.EXE",),
    "meeting_zoom":("Zoom.exe",),
    "meeting_tencent":("wemeetapp.exe",),
    "chat_feishu":("Feishu.exe","Lark.exe"),
}
MAC_ONLY={"ai_ghostty","browser_safari","media_iina","present_keynote"}


def ks(key,*mods):
    return {"type":"key_stroke","key":key,"mods":list(mods)}


def convert(value):
    if isinstance(value,list):
        return [convert(v) for v in value]
    if not isinstance(value,dict):
        return value
    result={k:convert(v) for k,v in value.items()}
    if result.get("type")=="key_stroke":
        mods={"left_cmd":"ctrl","left_option":"alt","left_ctrl":"ctrl","left_shift":"shift"}
        result["mods"]=[mods.get(m,m) for m in result.get("mods",[])]
    return result


@lru_cache(maxsize=1)
def source_catalog():
    return json.loads((Path(__file__).with_name("data")/"mac_presets.json").read_text(encoding="utf-8"))


def catalog():
    presets=[]
    for source in source_catalog()["presets"]:
        p=copy.deepcopy(source)
        p["bindings"]=convert(p["bindings"])
        p["targets"]=list(TARGETS.get(p["id"],("global",)))
        p["macOnly"]=p["id"] in MAC_ONLY
        p["windowsNote"]="Command 已转换为 Ctrl、Option 已转换为 Alt。不同版本或自定义快捷键需在目标应用中核对；遥控器实机尚待验收。"
        b=p["bindings"]
        identity=p["id"]
        if identity in {"browser_chrome","browser_safari"}:
            b["back"]["tap"]=ks("left_arrow","alt")
            p["windowsNote"]="浏览器后退转换为 Alt+←，地址栏为 Ctrl+L，标签跳转为 Ctrl+Tab／Ctrl+Shift+Tab。基础态方向键仍遵循原项目的文字编辑保护。"
        if identity=="meeting_zoom":
            b["tv"]["tap"]=ks("a","alt")
            b["tv"]["double"]=ks("v","alt")
            p["windowsNote"]="Windows 版 Zoom：TV=Alt+A 静音，双击 TV=Alt+V 切摄像头。此预设按原版设计覆盖 TV 的控制模式入口；双击可用时短按会等待双击窗口。"
        if identity=="meeting_tencent":
            b["tv"]["tap"]=ks("a","alt")
            p["windowsNote"]="建议把腾讯会议的麦克风快捷键设置为 Alt+A，或修改本预设与客户端保持一致；当前快捷键与真机链路待实测。TV 将替代默认控制模式入口。"
        if identity=="chat_feishu":
            b["menu"]["layers"]["2"]=ks("d","ctrl","shift")
            p["windowsNote"]="飞书 Windows 会议静音转换为 Ctrl+Shift+D；确认键沿用 Ctrl+Enter 发送设置。若使用 Enter 发送，请修改确认键。TV 继续进出控制模式。"
        if identity=="media_vlc":
            b["up"]["tap"]=ks("f")
            b["menu"]["layers"]["2"]=ks("v")
            for key in ("left","right"):
                b[key]["tap"]=ks(key+"_arrow","alt")
            p["windowsNote"]="已转换为 VLC 的 Windows 键位：F 全屏、V 切字幕轨，Alt+方向短跳转。具体跳转时长取决于 VLC 的跳转设置。"
        if identity=="ai_ghostty":
            p["windowsNote"]="Ghostty 的此预设保留为 Mac 来源模板；Windows 可选择 Windows Terminal 套用。标签操作使用 Ctrl+Tab；其他组合键为源规则转换，需要与终端设置核对。"
        if identity=="browser_safari":
            p["windowsNote"]="Safari 为 Mac 来源模板，Windows 建议选择 Microsoft Edge 或其他浏览器。套用前请在目标框指定实际 .exe；后退已转换为 Alt+←。"
        if identity=="media_iina":
            b["menu"]["layers"]["2"]=ks("j")
            p["windowsNote"]="IINA 为 Mac 来源模板，Windows 可选择 mpv；字幕循环适配为 J，其余播放／暂停、方向和全屏规则保留。请选择实际播放器后套用。"
        if identity=="present_keynote":
            b["ok"]["tap"]=ks("f5")
            p["windowsNote"]="Keynote 为 Mac 来源模板，Windows 可选择 PowerPoint；开始放映适配为 F5，B 黑屏。请选择实际演示应用后套用。"
        if identity=="ai_codex_desktop":
            p["windowsNote"]+=" 长按确认键仅对前台唯一可见的“引导”按钮生效；其余 Codex 快捷键需与当前 Windows 版本核对。"
        if identity=="chat_wechat":
            p["windowsNote"]+=" 微信 Ctrl+G 下一未读及文件传输助手宏保留为待实测模板；Weixin.exe 与 WeChat.exe 均提供默认映射。"
        presets.append(p)
    return presets


def get(preset_id):
    return next(p for p in catalog() if p["id"]==preset_id)


def target_name(config,target):
    if target=="global":
        return target
    if not isinstance(target,str) or not re.fullmatch(r"[^\\/:*?\"<>|\r\n]+\.exe",target,re.IGNORECASE):
        raise ValueError("请选择 Windows 应用 .exe 文件名")
    return next((name for name in config["profiles"] if name.lower()==target.lower()),target)


def apply(config,preset_id,target=None,force=False):
    p=get(preset_id)
    if p["bundleID"] is None:
        target="global"
    elif target is None:
        if p["macOnly"]:
            raise ValueError("此预设来自 Mac 专用应用，请先选择 Windows 目标应用")
        target=p["targets"][0]
    if p["bundleID"] is not None and target=="global":
        raise ValueError("应用预设需要指定 Windows .exe，不能套用到全局")
    target=target_name(config,target)
    result=copy.deepcopy(config)
    profile=result["profiles"].setdefault(target,{})
    for key,binding in p["bindings"].items():
        existing=profile.setdefault(key,{})
        for slot,value in binding.items():
            if slot in {"layers","gesture"}:
                child=existing.setdefault(slot,{})
                for sub,a in value.items():
                    if force or sub not in child:
                        child[sub]=copy.deepcopy(a)
            elif force or slot not in existing:
                existing[slot]=copy.deepcopy(value)
    return result


def upgrade(config):
    """One-time fill of missing source presets; explicit none/custom bindings win."""
    if config.get("presetCatalogVersion",0)>=CATALOG_VERSION:
        return config
    result=config
    for p in catalog():
        if p["macOnly"]:
            continue
        for target in p["targets"]:
            result=apply(result,p["id"],target,force=False)
    result=copy.deepcopy(result)
    result["presetCatalogVersion"]=CATALOG_VERSION
    return result


def changes(config,preset_id,target):
    p=get(preset_id)
    target="global" if p["bundleID"] is None else target_name(config,target)
    existing=config["profiles"].get(target,{})
    rows=[]
    for key,binding in p["bindings"].items():
        for slot,value in binding.items():
            if slot in {"layers","gesture"}:
                for sub,a in value.items():
                    current=existing.get(key,{}).get(slot,{}).get(sub)
                    rows.append((key,f"{slot}.{sub}",current,a,current is not None and current!=a))
            else:
                current=existing.get(key,{}).get(slot)
                rows.append((key,slot,current,value,current is not None and current!=value))
    return rows
