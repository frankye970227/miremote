import copy
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from array import array

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from miremote_windows.config import default_config, load, stroke, action
from miremote_windows.rawinput import matches, devices
from miremote_windows.source_ui import MainWindow
from miremote_windows.voice import AudioPipeline, resolve_audio, VoiceService
from miremote_windows.widgets import ActionDialog, SourceRemoteWidget

APP = QApplication.instance() or QApplication([])


class WindowsTests(unittest.TestCase):
    def test_diagnostics_omit_raw_state_and_full_backups_require_confirmation(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        config = default_config()
        config["voice"]["device"] = "private-value"
        config["settings"]["remoteDevicePath"] = "private-value"
        config["profiles"]["global"]["ok"]["tap"] = action("shell", value="private-value")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            window = MainWindow(config, root / "private-value.json", smoke=True)
            try:
                window.observed_keys.update({"ok", "private-value"})
                window.health.setPlainText("private-value")
                window.append_log("private-value")
                report = root / "report.json"
                with patch.object(QFileDialog, "getSaveFileName", return_value=(str(report), "")):
                    window.export_diagnostics()
                data = json.loads(report.read_text(encoding="utf-8"))
                self.assertNotIn("private-value", json.dumps(data))
                self.assertNotIn("events", data)
                self.assertNotIn("health", data)
                self.assertEqual(data["observed_keys"], ["ok"])
                self.assertFalse(data["hardware_tested"])

                backup = root / "backup.json"
                with patch.object(QFileDialog, "getSaveFileName", return_value=(str(backup), "")) as choose, \
                        patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.No) as ask:
                    window.export_config()
                    choose.assert_not_called()
                    self.assertFalse(backup.exists())
                    ask.return_value = QMessageBox.StandardButton.Yes
                    window.export_config()
                    self.assertEqual(load(backup), config)
            finally:
                window.controller.close()

    def test_voice_errors_do_not_expose_device_names(self):
        from miremote_windows.voice import error_summary
        self.assertNotIn("private-value", error_summary(OSError("private-value")))
        with patch("miremote_windows.voice.audio_devices", return_value=[]):
            with self.assertRaises(RuntimeError) as caught:
                resolve_audio("private-value", "output")
            self.assertNotIn("private-value", error_summary(caught.exception))
            self.assertIn("输出设备", error_summary(caught.exception))

    def test_identity_filter(self):
        s = default_config()["settings"]
        self.assertTrue(matches(r"\\?\HID#VID_2717&PID_32B8&MI_00#7", s))
        self.assertTrue(matches(r"\\?\HID#VID&00022717_PID&32B8#7", s))
        self.assertFalse(matches(r"\\?\HID#VID_2717&PID_5067#7", s))
        self.assertFalse(matches(r"\\?\HID#VID_2717&PID_32B80#7", s))
        s["remoteDevicePath"] = "explicit"
        self.assertFalse(matches(r"\\?\HID#VID_2717&PID_32B8#7", s))
        self.assertTrue(matches("EXPLICIT", s))

    def test_raw_input_enumeration(self):
        result = devices()
        self.assertIsInstance(result, list)
        self.assertTrue(all("path" in d and "type" in d for d in result))

    def test_stable_audio_identifier_survives_reordering(self):
        fake = [{"index": 9, "name": "CABLE Input", "host": "Windows WASAPI", "output": 2, "input": 0}, {"index": 4, "name": "CABLE Input", "host": "MME", "output": 2, "input": 0}]
        with patch("miremote_windows.voice.audio_devices", return_value=fake):
            self.assertEqual(resolve_audio("CABLE Input · Windows WASAPI", "output"), 9)
            self.assertEqual(resolve_audio("CABLE Input", "output"), 9)

    def test_action_editor_shortcut_and_layer(self):
        d = ActionDialog(stroke("k", "ctrl", "shift"))
        d.accept()
        self.assertEqual(d.result_action, stroke("k", "ctrl", "shift"))
        d = ActionDialog(None)
        d.kind.setCurrentIndex(d.kind.findData("layer_toggle"))
        d.accept()
        self.assertEqual(d.result_action, action("layer_toggle", value=2))

    def test_source_remote_geometry(self):
        points={"ok":(90,168),"up":(90,116),"right":(142,168),"down":(90,220),"left":(38,168),"power":(57,46),"voice":(123,46),"back":(57,271),"home":(57,317),"menu":(57,363),"tv":(123,363),"volUp":(123,273),"volDown":(123,315)}
        for key,p in points.items():
            self.assertEqual(SourceRemoteWidget.hit(*p),key)
        self.assertIsNone(SourceRemoteWidget.hit(10,10))
        self.assertIsNone(SourceRemoteWidget.hit(90,460))

    def test_source_mapping_editor_selects_without_simulating(self):
        with tempfile.TemporaryDirectory() as temp:
            window=MainWindow(default_config(),Path(temp)/"config.json",smoke=True)
            try:
                window.select_key("tv")
                self.assertEqual(window.key_title.text(),"TV／屏幕键")
                self.assertIn("切换功能层",window.slot_controls["tap"][0].text())
                self.assertEqual(window.controller.sim.layer,0)
                self.assertFalse(window.path.exists())
                window.select_key("up")
                self.assertFalse(window.slot_controls["tap"][0].isEnabled())
            finally:
                window.controller.close()

    def test_shortcut_recording(self):
        from PySide6.QtGui import QKeySequence
        editor=ActionDialog(stroke("k"))
        editor.recorder.setKeySequence(QKeySequence("Ctrl+Shift+L"))
        editor.use_recorded_key()
        editor.accept()
        self.assertEqual(editor.result_action,stroke("l","ctrl","shift"))

    def test_ui_simulation_never_counts_as_hardware(self):
        with tempfile.TemporaryDirectory() as temp:
            window = MainWindow(default_config(), Path(temp) / "test.json", smoke=True)
            try:
                with patch("miremote_windows.win32.send", side_effect=AssertionError("simulator must not inject")):
                    window.controller.simulate("tv", True)
                    window.controller.simulate("tv", False)
                    window.controller.simulate("ok", True)
                    window.controller.simulate("ok", False)
                self.assertEqual(window.observed_keys, set())
                self.assertFalse(window.controller.running)
                self.assertFalse(window.path.exists())
            finally:
                window.controller.close()
                window.controller.close()

    def test_persist_updates_controller_and_scene_picker(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "test.json"
            window = MainWindow(default_config(), path, smoke=True)
            try:
                new = copy.deepcopy(window.config)
                new["profiles"]["demo.exe"] = {"ok": {"hold": stroke("x")}}
                window.persist(new)
                self.assertEqual(load(path), new)
                self.assertEqual(window.controller.engine.config, new)
                self.assertGreaterEqual(window.voice_profile.findData("demo.exe"), 0)
            finally:
                window.controller.close()

    def test_preset_library_categories_preview_apply_and_undo(self):
        from miremote_windows.preset_ui import PresetLibraryDialog
        from PySide6.QtWidgets import QPushButton,QTableWidget,QComboBox
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"test.json"
            window=MainWindow(default_config(),path,smoke=True)
            try:
                original=copy.deepcopy(window.config)
                dialog=PresetLibraryDialog(window)
                assert dialog.tabs.count()==5
                assert len(dialog.previews)==17
                dialog.tabs.setCurrentIndex(4)
                assert len(dialog.previews)==3
                card=dialog.scroll.widget().findChildren(QPushButton)
                preview=next(b for b in card if b.text()=="预览")
                preview.click()
                tables=dialog.scroll.widget().findChildren(QTableWidget)
                assert tables[0].rowCount()==2
                assert not path.exists()
                window.apply_preset("meeting_zoom","demo.exe")
                assert window.config["profiles"]["demo.exe"]["tv"]["tap"]==stroke("a","alt")
                assert path.exists()
                window.undo_preset()
                assert window.config==original
                dialog.close()
            finally:
                window.controller.close()

    def test_navigation_macro_allows_its_own_window_switch(self):
        from miremote_windows.presets import get
        with tempfile.TemporaryDirectory() as temp:
            window=MainWindow(default_config(),Path(temp)/"test.json",smoke=True)
            controller=window.controller
            current=[1]
            try:
                controller.running=True
                controller.last_profile_check=float("inf")
                with patch("miremote_windows.win32.GetForegroundWindow",side_effect=lambda:current[0]),patch("miremote_windows.win32.system",side_effect=lambda name:current.__setitem__(0,2)),patch.object(controller,"background") as focus:
                    controller.run_action(get("core_gestures")["bindings"]["left"]["layers"]["3"])
                    controller.tick()
                    controller.tick()
                    controller.macro_deadline=0
                    controller.tick()
                    focus.assert_called_once()
                    assert not controller.macros
                    assert controller.macro_target==2
            finally:
                controller.running=False
                controller.close()


class AudioLifecycleTests(unittest.TestCase):
    def test_computer_microphone_only_triggers_tool(self):
        config=default_config()
        config["voice"].update(enabled=True,source="computer")
        service=VoiceService(config)
        try:
            with patch("miremote_windows.win32.GetForegroundWindow",return_value=1), patch("miremote_windows.win32.process_name",return_value="test.exe"), patch("miremote_windows.win32.chord_down",return_value=[162,164,86]) as down, patch("miremote_windows.win32.chord_up") as up, patch.object(service.pipeline,"start_input",side_effect=AssertionError("computer mode must not record")):
                service.voice_key(True)
                service.voice_key(True)
                service.voice_key(False)
                service.voice_key(False)
                self.assertEqual(down.call_count,1)
                up.assert_called_once_with([162,164,86])
                self.assertFalse(service.pipeline.recording)
        finally:
            service.close()

    def wait_idle(self, pipeline):
        end = time.monotonic() + 2
        while pipeline.busy and time.monotonic() < end:
            time.sleep(.01)
        self.assertFalse(pipeline.busy)

    def test_buffered_audio_and_cancel_do_not_use_hardware(self):
        events, blocks = [], []
        pipeline = AudioPipeline(default_config(), events.append, lambda _: None, lambda _: None)
        class Stream:
            def write(self, data):
                blocks.append(data)
        def open_output():
            pipeline.stream = Stream()
        def close_output():
            pipeline.stream = None
        try:
            with patch("miremote_windows.win32.GetForegroundWindow", return_value=1), patch("miremote_windows.win32.process_name", return_value="test.exe"), patch.object(pipeline, "open_output", side_effect=open_output), patch.object(pipeline, "close_output", side_effect=close_output):
                self.assertTrue(pipeline.begin())
                pipeline.feed(array("h", [1, 2, 3, 4]))
                pipeline.end()
                self.wait_idle(pipeline)
                self.assertEqual(b"".join(blocks), array("h", [1, 2, 3, 4]).tobytes())
                self.assertTrue(pipeline.begin())
                pipeline.feed(array("h", [5, 6]))
                pipeline.abort()
                self.wait_idle(pipeline)
                self.assertEqual(len(blocks), 1)
                self.assertTrue(pipeline.begin())
                pipeline.abort()
                self.wait_idle(pipeline)
        finally:
            pipeline.close()

    def test_changed_focus_cancels_before_playback(self):
        events = []
        pipeline = AudioPipeline(default_config(), events.append, lambda _: None, lambda _: None)
        try:
            with patch("miremote_windows.win32.GetForegroundWindow", return_value=1), patch("miremote_windows.win32.process_name", return_value="test.exe"):
                pipeline.begin()
                pipeline.feed(array("h", [1, 2]))
            with patch("miremote_windows.win32.GetForegroundWindow", return_value=2):
                pipeline.end()
                self.wait_idle(pipeline)
            self.assertTrue(any("前台窗口" in e for e in events))
        finally:
            pipeline.close()
