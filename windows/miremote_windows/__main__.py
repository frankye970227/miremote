from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
from pathlib import Path
import sys

from . import __version__
from .config import load, config_path


def output(data, path=None):
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8")
    if sys.stdout:
        print(text)


def preflight(config):
    import ctypes
    from .rawinput import devices, matches
    from .voice import audio_devices, resolve_audio
    all_devices = devices()
    matched = [d for d in all_devices if matches(d["path"], config["settings"])]
    checks = {"version": __version__, "windows_build": sys.getwindowsversion().build, "python_bits": ctypes.sizeof(ctypes.c_void_p) * 8, "config_valid": True, "raw_input_devices": len(all_devices), "matched_remote_devices": len(matched), "remote_present": bool(matched), "physical_buttons_verified": False, "voice_to_text_verified": False, "voice_enabled": config["voice"]["enabled"], "limitations": ["返回键及部分音量键可能在 Windows 驱动层丢失，尚未实现驱动层恢复", "防重复捕获、具体固件分包及输入法兼容性等待实机验收"]}
    try:
        audio = audio_devices()
        checks["audio_devices"] = len(audio)
        checks["virtual_output_available"] = any("cable input" in d["name"].lower() and d["output"] for d in audio)
    except Exception as e:
        checks["audio_error"] = str(e)
    return checks


def main():
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="MiRemote · 小米遥控器 for Windows")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--preflight", action="store_true", help="只读检查配置、设备和音频")
    parser.add_argument("--self-test", action="store_true", help="运行无硬件逻辑自检")
    parser.add_argument("--smoke-test", type=Path, metavar="OUTPUT_DIR", help="离屏验证四个页面并保存截图")
    parser.add_argument("--native-smoke-test", action="store_true", help="注册并卸载 Raw Input 和键盘钩子，不执行动作")
    parser.add_argument("--diagnostics-json", type=Path)
    parser.add_argument("--scan", type=float, metavar="SECONDS", help="只读 BLE 扫描")
    parser.add_argument("--background", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        from .selftest import run
        stream = io.StringIO()
        result = run(stream)
        output({"success": result.wasSuccessful(), "tests": result.testsRun, "details": stream.getvalue(), "physical_hardware_tested": False}, args.diagnostics_json)
        return 0 if result.wasSuccessful() else 1
    try:
        config = load(args.config)
    except Exception as e:
        output({"error": str(e), "config_preserved": True}, args.diagnostics_json)
        return 2
    if args.preflight:
        report = preflight(config)
        output(report, args.diagnostics_json)
        return 0 if report["remote_present"] else 1
    if args.scan is not None:
        from bleak import BleakScanner
        async def scan():
            from .voice import paired_remotes
            values = await BleakScanner.discover(timeout=min(30, max(.5, args.scan)), return_adv=True)
            return {"advertised_devices": len(values), "paired_remote_candidates": await paired_remotes(), "atvv_advertisements": sum("ab5e0001-5a21-4f05-bc7d-af01f617b664" in a.service_uuids for d, a in values.values())}
        try:
            output({"scan_completed": True, "devices": asyncio.run(scan()), "hardware_verified": False}, args.diagnostics_json)
            return 0
        except Exception as e:
            output({"scan_completed": False, "error": str(e)}, args.diagnostics_json)
            return 1
    if args.smoke_test:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from .source_ui import MainWindow, STYLE
    app = QApplication(sys.argv[:1])
    if args.smoke_test:
        # The Windows offscreen plugin has an empty font database. Use the
        # OS fonts for faithful screenshots; these fonts are never bundled.
        from PySide6.QtGui import QFontDatabase
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "seguisym.ttf"):
            if (fonts / name).exists():
                QFontDatabase.addApplicationFont(str(fonts / name))
    app.setApplicationName("MiRemoteWindows")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    # Prevent two global input hooks or notification listeners from sharing one config.
    from PySide6.QtCore import QLockFile, QDir
    lock = QLockFile(QDir.tempPath() + "/MiRemoteWindows.lock")
    if not args.smoke_test and not args.native_smoke_test and not lock.tryLock(0):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(None, "MiRemote 已运行", "请从系统托盘打开已有的 MiRemote。")
        return 1
    window = MainWindow(config, args.config, smoke=bool(args.smoke_test or args.native_smoke_test))
    if args.native_smoke_test:
        import ctypes
        from . import win32 as w
        from .rawinput import HEADER, KEYBOARD, RID
        try:
            assert ctypes.sizeof(w.INPUT) == 40
            assert ctypes.sizeof(HEADER) == 24
            assert ctypes.sizeof(KEYBOARD) == 16
            assert ctypes.sizeof(RID) == 16
            window.start_monitoring()
            assert window.controller.running
            hooked = bool(window.controller.input.hook)
            QTest.qWait(80)
            window.controller.stop()
            output({"automatic_monitoring": True, "native_registration": True, "hook_installed": hooked, "hook_removed": window.controller.input.hook is None, "actions_executed": 0, "physical_hardware_tested": False}, args.diagnostics_json)
        finally:
            window.controller.close()
        return 0
    if args.smoke_test:
        args.smoke_test.mkdir(parents=True, exist_ok=True)
        report = {"pages": [], "physical_hardware_tested": False}
        try:
            window.show()
            window.refresh_devices()
            window.refresh_audio()
            for i, name in enumerate(("mapping", "profiles", "voice", "general")):
                window.nav.setCurrentRow(i)
                QTest.qWait(80)
                path = args.smoke_test / f"{name}.png"
                assert window.grab().save(str(path))
                report["pages"].append(str(path.resolve()))
            from .preset_ui import PresetLibraryDialog
            from .presets import catalog
            presets=PresetLibraryDialog(window)
            presets.show()
            report["preset_count"]=len(catalog())
            assert report["preset_count"]==17
            report["preset_pages"]=[]
            for i,name in enumerate(("all","work","layers","media","meetings")):
                presets.tabs.setCurrentIndex(i)
                QTest.qWait(60)
                path=args.smoke_test/f"presets-{name}.png"
                assert presets.grab().save(str(path))
                report["preset_pages"].append(str(path.resolve()))
            presets.close()
            window.controller.simulate("tv", True)
            window.controller.simulate("tv", False)
            assert window.controller.sim.layer == 2
            window.controller.simulate("back", True)
            window.controller.simulate("back", False)
            assert "Esc" in window.logs.toPlainText()
            assert not window.controller.running
            report["simulation_verified"] = True
            report["real_actions_executed"] = 0
            output(report, args.diagnostics_json or args.smoke_test / "smoke.json")
        finally:
            window.controller.close()
        return 0
    window.start_monitoring()
    if not args.background or not window.tray or not window.tray.isVisible():
        window.show()
    app.aboutToQuit.connect(window.controller.close)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
