"""Package a fake build and a disposable Git tree. No Windows tools required."""
from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

spec = importlib.util.spec_from_file_location("package_release", Path(__file__).resolve().parents[1] / "tools/package_release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class PackagePrivacyTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", "-c", "core.autocrlf=false", *args], cwd=self.root).decode().strip()

    def write(self, name, data=b"fixture"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.out = self.root / "out"
        self.git("init", "-q")
        self.write(".gitignore", b"ignored.json\n")
        self.write("windows/launcher.py")
        self.write("windows/MiRemote-diagnostics.json", b"private")
        self.write("windows/tools/local.py", b"private")
        self.write("Sources/MiRemote/App/Private.swift", b"private")
        for name in release.SKILL_FILES:
            self.write(release.SKILL + name)
        self.write(release.SKILL + "scripts/private.ps1", b"private")
        self.installer = self.write(release.SKILL + "scripts/install.ps1", b"sample\n")
        self.skill = self.write(release.SKILL + "SKILL.md", b'installer-sha256: "' + b"0" * 64 + b'"\n')
        self.git("add", ".")
        self.write("windows/tests/test_windows.py", b"private")
        self.write("windows/ignored.json", b"private")
        self.write(release.SKILL + "ignored.json", b"private")
        self.write("windows/launcher.py", b"private")
        for name in ("MiRemote-Windows.exe", "LICENSE.txt", "THIRD-PARTY-NOTICES.txt", "使用说明.md",
                     "PORTING.md", "TESTING.md", "PRESETS.md", "licenses/example-1-LICENSE.txt"):
            self.write("windows/dist/" + name)
        self.write("windows/dist/licenses/config.json", b"private")
        self.write("windows/dist/SHA256SUMS", hashlib.sha256(b"fixture").hexdigest().encode() + b"  MiRemote-Windows.exe\n")

    def package(self):
        # Exercise Git archive against the temporary index without making a commit.
        tree = self.git("write-tree")
        read = release.read_sources
        with patch.object(release, "ROOT", self.root), patch.object(release, "read_sources", lambda: read(tree)):
            return release.package("windows-v1.0.0", self.out)

    def test_only_allowed_committed_content_is_published(self):
        before = self.skill.read_bytes()
        result = self.package()
        self.assertNotIn(str(self.root), str(result))
        self.assertEqual(self.skill.read_bytes(), before)
        self.assertEqual(self.installer.read_bytes(), b"sample\n")
        self.assertEqual((self.out / "install.ps1").read_bytes(), b"sample\r\n")
        self.assertIn(release.sha256(self.out / "install.ps1"), (self.out / "SKILL.md").read_text())
        for name, checksum in result["assets"].items():
            self.assertEqual(checksum, release.sha256(self.out / name))
        for zip_path in self.out.glob("*.zip"):
            with ZipFile(zip_path) as z:
                for name in z.namelist():
                    self.assertNotIn(b"private", z.read(name), name)
        with ZipFile(self.out / "MiRemote-Windows-source.zip") as z:
            self.assertEqual(z.read("miremote/windows/launcher.py"), b"fixture")
        with ZipFile(self.out / "miremote-windows-installer.zip") as z:
            self.assertEqual(set(z.namelist()), {"miremote-windows-installer/" + name for name in release.SKILL_FILES})

    def test_symlink_in_committed_installer_is_rejected(self):
        name = release.SKILL + "scripts/install.ps1"
        blob = self.git("rev-parse", ":" + name)
        self.git("update-index", "--cacheinfo", "120000," + blob + "," + name)
        with self.assertRaisesRegex(ValueError, "link"):
            self.package()
        self.assertFalse(self.out.exists())

    def test_missing_installer_file_cannot_fall_back_to_checkout(self):
        self.git("update-index", "--force-remove", release.SKILL + "SKILL.md")
        with self.assertRaisesRegex(ValueError, "Missing committed"):
            self.package()

    def test_leftover_release_files_cannot_be_uploaded(self):
        self.write("out/config.json", b"private")
        with self.assertRaisesRegex(ValueError, "clean"):
            self.package()
        self.assertFalse((self.out / "MiRemote-Windows-x64.zip").exists())
