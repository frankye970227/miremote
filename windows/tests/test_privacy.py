"""Run without Qt, Windows hardware or a user configuration."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from miremote_windows import __main__ as cli
from miremote_windows.config import action, default_config, describe, stroke


class PrivacyTests(unittest.TestCase):
    def test_action_summaries_omit_user_values(self):
        for kind in ("shell", "text", "open_app"):
            item = action(kind, value="private-value")
            self.assertNotIn("private-value", describe(item))
            self.assertNotIn("private-value", describe(action("macro", steps=[item])))
            self.assertEqual(item["value"], "private-value")
        self.assertEqual(describe(stroke("escape")), "Esc")
        self.assertIn("2", describe(action("layer_toggle", value=2)))

    def run_cli(self, *args, config_error=None):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "report.json"
            argv = ["miremote", *args, "--diagnostics-json", str(dest)]
            stream = StringIO()
            with patch.object(sys, "argv", argv), redirect_stdout(stream), redirect_stderr(StringIO()), \
                    patch.object(cli, "load", return_value=default_config(), side_effect=config_error):
                status = cli.main()
            report = json.loads(dest.read_text(encoding="utf-8"))
            self.assertEqual(report, json.loads(stream.getvalue()))
            self.assertNotIn("private-value", stream.getvalue())
            return status, report

    def test_scan_never_returns_device_names_or_addresses(self):
        scanner = SimpleNamespace(discover=AsyncMock(return_value={}))
        paired = [{"name": "private-value", "address": "private-value", "paired": True, "atvv": False}]
        with patch.dict(sys.modules, {
            "bleak": SimpleNamespace(BleakScanner=scanner),
            "miremote_windows.voice": SimpleNamespace(paired_remotes=AsyncMock(return_value=paired)),
        }):
            code, report = self.run_cli("--scan", "1")
            self.assertEqual(code, 0)
            self.assertEqual(report["devices"]["paired_remote_candidates"],
                             [{"candidate": 1, "paired": True, "atvv": False}])
            scanner.discover.side_effect = OSError("private-value")
            code, report = self.run_cli("--scan", "1")
            self.assertEqual(code, 1)
            self.assertFalse(report["scan_completed"])

    def test_diagnostic_errors_do_not_echo_paths_or_configuration(self):
        error = OSError("private-value")
        code, report = self.run_cli("--preflight", config_error=error)
        self.assertEqual(code, 2)
        self.assertTrue(report["config_preserved"])
        with patch.object(cli, "preflight", side_effect=error):
            code, report = self.run_cli("--preflight")
            self.assertEqual(code, 1)
            self.assertTrue(report["config_valid"])
