"""Hardware-free tests shared by the executable's --self-test and pytest."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from .config import default_config, validate, action, stroke, binding_for, load, save
from .engine import MappingEngine, MouseState
from .protocol import Decoder, Postprocessor, ATVVSession, capabilities
from .input_gate import InputGate, PendingKey


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.config = default_config()
        self.actions = []
        self.layers = []
        self.engine = MappingEngine(self.config, self.actions.append, self.layers.append)

    def test_default_config(self):
        self.assertIs(validate(self.config), self.config)

    def test_config_roundtrip_and_reject_corruption(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.json"
            save(self.config, path)
            self.assertEqual(load(path), self.config)
            path.write_text("broken", encoding="utf-8")
            with self.assertRaises(json.JSONDecodeError):
                load(path)
            self.assertEqual(path.read_text(), "broken")

    def test_reject_mac_config(self):
        del self.config["platform"]
        with self.assertRaises(ValueError):
            validate(self.config)

    def test_reject_unknown_action(self):
        self.config["profiles"]["global"]["ok"]["tap"] = action("typo")
        with self.assertRaises(ValueError):
            validate(self.config)

    def test_reject_bad_macro(self):
        self.config["profiles"]["global"]["ok"]["tap"] = action("macro", steps=[action("delay", ms=-1)])
        with self.assertRaises(ValueError):
            validate(self.config)

    def test_profile_overlay_merges_subslots(self):
        self.config["profiles"]["demo.exe"] = {"menu": {"layers": {"1": stroke("x")}}}
        b = binding_for(self.config, "demo.exe", "menu")
        self.assertEqual(b["tap"]["value"], "window_picker")
        self.assertEqual(b["layers"]["2"], stroke("tab", "shift"))
        self.assertEqual(b["layers"]["1"], stroke("x"))

    def test_immediate_tap_and_repeat(self):
        self.engine.event("up", True, 0)
        self.engine.advance(0.39)
        self.assertEqual(self.actions, [stroke("up_arrow")])
        self.engine.advance(0.4)
        self.engine.event("up", False, 0.41)
        self.assertEqual(self.actions, [stroke("up_arrow")] * 2)

    def test_passthrough_no_double_injection(self):
        self.engine.event("up", True, 0, passthrough=True)
        self.engine.advance(2)
        self.engine.event("up", False, 2.1, passthrough=True)
        self.assertEqual(self.actions, [])

    def test_hold_only_fires_once(self):
        self.engine.event("menu", True, 0)
        self.engine.advance(0.35)
        self.engine.advance(1)
        self.engine.event("menu", False, 1.2)
        self.assertEqual(self.actions, [action("overlay", value="system_menu")])

    def test_late_timer_still_recognizes_hold(self):
        self.engine.event("menu", True, 0)
        self.engine.event("menu", False, 0.8)
        self.assertEqual(self.actions, [action("overlay", value="system_menu")])

    def test_double_cancels_single(self):
        self.config["profiles"]["global"]["menu"] = {"tap": stroke("a"), "double": stroke("b")}
        self.engine.event("menu", True, 0)
        self.engine.event("menu", False, 0.02)
        self.engine.event("menu", True, 0.15)
        self.engine.event("menu", False, 0.18)
        self.engine.advance(1)
        self.assertEqual(self.actions, [stroke("b")])

    def test_single_waits_only_if_double_configured(self):
        self.config["profiles"]["global"]["menu"] = {"tap": stroke("a"), "double": stroke("b")}
        self.engine.event("menu", True, 0)
        self.engine.event("menu", False, 0.02)
        self.engine.advance(0.26)
        self.assertEqual(self.actions, [])
        self.engine.advance(0.28)
        self.assertEqual(self.actions, [stroke("a")])

    def test_layer_toggle_and_exit(self):
        self.engine.event("tv", True, 0)
        self.engine.event("tv", False, 0.1)
        self.engine.event("back", True, 0.2)
        self.engine.event("back", False, 0.3)
        self.assertEqual(self.engine.layer, 2)
        self.assertEqual(self.actions, [stroke("escape")])
        self.engine.event("tv", True, 0.4)
        self.engine.event("tv", False, 0.5)
        self.assertEqual(self.engine.layer, 0)

    def test_momentary_restores_locked_layer(self):
        self.engine.locked = 2
        self.config["profiles"]["global"]["ok"] = {"hold": action("layer_momentary", value=1)}
        self.engine.event("ok", True, 0)
        self.engine.advance(0.4)
        self.assertEqual(self.engine.layer, 1)
        self.engine.event("ok", False, 0.5)
        self.assertEqual(self.engine.layer, 2)

    def test_gesture_consumes_ok_and_direction(self):
        self.config["profiles"]["global"]["ok"] = {"tap": stroke("return"), "gesture": {"right": stroke("x")}}
        self.engine.event("ok", True, 0)
        self.engine.event("right", True, 0.1)
        self.engine.event("right", False, 0.12)
        self.engine.event("ok", False, 0.2)
        self.assertEqual(self.actions, [stroke("x")])

    def test_reset_cancels_delayed_actions(self):
        self.engine.event("menu", True, 0)
        self.engine.reset()
        self.engine.advance(2)
        self.engine.event("menu", False, 3)
        self.assertEqual(self.actions, [])

    def test_profile_switch_cancels_old_press(self):
        self.engine.event("menu", True, 0)
        self.engine.set_profile("other.exe")
        self.engine.advance(2)
        self.assertEqual(self.actions, [])

    def test_idle_returns_to_base(self):
        self.engine.locked = 2
        self.engine.advance(20.01)
        self.assertEqual(self.engine.layer, 0)

    def test_native_editing_survives_app_overlay(self):
        self.config["profiles"]["other.exe"] = {"left": {"tap": stroke("x")}}
        self.engine.set_profile("other.exe")
        self.engine.event("left", True, 0)
        self.assertEqual(self.actions, [stroke("left_arrow")])


class MouseTests(unittest.TestCase):
    def setUp(self):
        self.outputs = []
        self.mouse = MouseState(self.outputs.append)

    def test_single_click_waits(self):
        self.mouse.event("ok", True, 0)
        self.mouse.event("ok", False, 0.02)
        self.mouse.advance(0.26)
        self.assertEqual(self.outputs, [])
        self.mouse.advance(0.28)
        self.assertEqual(self.outputs, ["left_click"])

    def test_double_selects_without_click(self):
        for key, down, now in [("ok", True, 0), ("ok", False, .02), ("ok", True, .1), ("ok", False, .12)]:
            self.mouse.event(key, down, now)
        self.mouse.advance(1)
        self.assertEqual(self.outputs, ["select_all"])

    def test_latched_drag_release_and_reset(self):
        self.mouse.event("ok", True, 0)
        self.mouse.advance(.5)
        self.mouse.event("ok", False, .6)
        self.mouse.event("right", True, .7)
        self.assertTrue(self.mouse.selecting)
        self.assertGreater(self.mouse.delta(.8)[0], 0)
        self.mouse.event("ok", True, .9)
        self.mouse.event("ok", False, 1)
        self.mouse.advance(2)
        self.assertEqual(self.outputs, ["left_down", "left_up"])
        self.assertEqual(self.mouse.delta(2), (0, 0))
        self.mouse.reset()
        self.assertEqual(self.outputs, ["left_down", "left_up"])

    def test_reset_releases_drag_once(self):
        self.mouse.event("ok", True, 0)
        self.mouse.advance(.6)
        self.mouse.reset()
        self.mouse.reset()
        self.assertEqual(self.outputs, ["left_down", "left_up"])

    def test_tv_long_paste_without_copy(self):
        self.mouse.event("tv", True, 0)
        self.mouse.advance(.6)
        self.mouse.event("tv", False, 1)
        self.assertEqual(self.outputs, ["paste"])


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.sent, self.frames, self.events = [], [], []
        self.session = ATVVSession(self.sent.append, lambda: self.events.append("start"), self.frames.append, lambda: self.events.append("stop"))

    def caps(self, version=0x100):
        self.session.control(bytes([0x0b, version >> 8, version & 255, 2, 0, 0, 120]))

    def test_caps_new_and_legacy_layout(self):
        self.assertEqual(capabilities(bytes.fromhex("0b010002000078")), (0x100, 120))
        self.assertEqual(capabilities(bytes.fromhex("0b000100020000")), (1, 120))

    def test_invalid_caps_rejected(self):
        for data in (b"", bytes.fromhex("0b010001000078"), bytes.fromhex("0b01000200ffff")):
            with self.assertRaises(ValueError):
                capabilities(data)

    def test_deferred_mic_and_versioned_close(self):
        self.session.control(b"\x08")
        self.assertFalse(self.sent)
        self.caps()
        self.assertEqual(self.sent, [bytes.fromhex("0c00")])
        self.session.control(bytes.fromhex("04000007"))
        self.session.control(b"\x00")
        self.session.control(b"\x00")
        self.assertEqual(self.sent[-1], bytes.fromhex("0d07"))
        self.assertEqual(self.events, ["start", "stop"])

    def test_legacy_open(self):
        self.caps(version=1)
        self.session.control(b"\x08")
        self.assertEqual(self.sent[-1], bytes.fromhex("0c0002"))

    def test_audio_only_inside_stream(self):
        self.session.audio(bytes(120))
        self.caps()
        self.session.control(b"\x04")
        self.session.audio(bytes(60))
        self.assertEqual(self.frames, [])
        self.session.audio(bytes(60))
        self.assertEqual(len(self.frames[0]), 240)
        self.session.control(b"\x00")
        self.session.audio(bytes(120))
        self.assertEqual(len(self.frames), 1)

    def test_headered_audio(self):
        self.caps()
        self.session.control(b"\x04")
        self.session.audio(bytes.fromhex("00010003e800") + bytes(120))
        self.assertEqual(self.frames[0][0], 1000)
        self.assertEqual(len(self.frames[0]), 240)

    def test_bad_length_waits_for_sync(self):
        self.caps()
        self.session.control(b"\x04")
        self.session.audio(bytes(121))
        self.session.audio(bytes(120))
        self.assertEqual(self.frames, [])
        self.session.control(bytes.fromhex("0a000000000000"))
        self.session.audio(bytes(120))
        self.assertEqual(len(self.frames), 1)

    def test_decoder_known_vector_and_nibble_order(self):
        # IMA/DVI high-nibble-first: 0x17 => 1 then 7 => 1, 12.
        self.assertEqual(list(Decoder().decode(bytes.fromhex("17"))), [1, 12])
        d = Decoder()
        d.reset(32767, 88)
        self.assertEqual(list(d.decode(b"\x77")), [32767, 32767])

    def test_postprocess_batch_continuity(self):
        split, whole = Postprocessor(), Postprocessor()
        self.assertEqual(list(split.process([10,20])) + list(split.process([30,40])), list(whole.process([10,20,30,40])))

    def test_decoder_against_python_reference(self):
        try:
            import audioop
        except ImportError:
            self.skipTest("audioop is available in Python 3.12 only")
        from array import array
        data = bytes((i * 97 + 51) % 256 for i in range(4096))
        for predictor, step in ((0, 0), (-32000, 88), (1234, 51)):
            decoder = Decoder()
            decoder.reset(predictor, step)
            expected, state = audioop.adpcm2lin(data, 2, (predictor, step))
            self.assertEqual(decoder.decode(data).tobytes(), expected)


class GateTests(unittest.TestCase):
    def test_remote_consumed_other_keyboard_replayed(self):
        replayed = []
        gate = InputGate(replayed.append)
        one = PendingKey(38, 72, False, True, 100, 0)
        two = PendingKey(38, 72, False, True, 120, .02)
        gate.add(one)
        gate.add(two)
        self.assertTrue(gate.classify(38, 72, False, 100, True))
        self.assertTrue(gate.classify(38, 72, False, 120, False))
        self.assertEqual(replayed, [two])

    def test_unknown_fails_open_and_stop_drains(self):
        replayed = []
        gate = InputGate(replayed.append)
        one = PendingKey(38, 72, False, True, 100, 0)
        gate.add(one)
        gate.expire(.049)
        self.assertFalse(replayed)
        gate.expire(.051)
        self.assertEqual(replayed, [one])
        gate.add(one)
        gate.expire(.052, all_events=True)
        self.assertEqual(replayed, [one, one])


def run(stream=None):
    suite = unittest.defaultTestLoader.loadTestsFromModule(__import__(__name__, fromlist=["*"]))
    return unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)


if __name__ == "__main__":
    raise SystemExit(0 if run().wasSuccessful() else 1)
