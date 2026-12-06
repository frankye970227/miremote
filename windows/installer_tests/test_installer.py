"""Exercise observable installer behavior in isolated, disposable directories."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "skills/miremote-windows-installer/scripts/install.ps1"
RELEASE = ROOT / "windows/artifacts/release/windows-v0.1.0-preview.1"
PACKAGE = RELEASE / "MiRemote-Windows-x64.zip"
TAG = "windows-v0.1.0-preview.1"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def install(package, target, *, checksum=None, tag=TAG):
    return subprocess.run([
        "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(INSTALLER),
        "-Version", tag, "-InstallRoot", str(target), "-PackagePath", str(package),
        "-PackageSha256", checksum or digest(package), "-SkipLaunch", "-SkipShortcut",
    ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=70)


def expression(code):
    path = str(INSTALLER).replace("'", "''")
    return subprocess.run(["powershell.exe", "-NoProfile", "-Command", f"$ErrorActionPreference='Stop'; . '{path}'; {code}"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)


def test_windows_channel_never_selects_macos_release():
    releases = [
        {"tag_name": "v9.0.0", "draft": False, "prerelease": False, "published_at": "2026-12-06", "assets": [{"name": "MiRemote-macos-arm64.zip"}]},
        {"tag_name": "windows-v0.2.0", "draft": False, "prerelease": False, "published_at": "2026-11-01", "assets": [{"name": "MiRemote-Windows-x64.zip"}]},
        {"tag_name": "windows-v0.3.0-preview.1", "draft": False, "prerelease": True, "published_at": "2026-12-05", "assets": [{"name": "MiRemote-Windows-x64.zip"}]},
    ]
    data = json.dumps(releases).replace("'", "''")
    result = expression(f"$r=ConvertFrom-Json '{data}'; (Select-MiRemoteRelease @($r)).tag_name")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "windows-v0.2.0"


def test_preview_is_usable_before_first_windows_stable():
    data = json.dumps([{"tag_name": TAG, "draft": False, "prerelease": True, "published_at": "2026-12-06", "assets": [{"name": "MiRemote-Windows-x64.zip"}]}])
    result = expression(f"$r=ConvertFrom-Json '{data}'; (Select-MiRemoteRelease @($r)).tag_name")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == TAG


def test_no_windows_asset_fails_instead_of_falling_back_to_mac():
    result = expression("Select-MiRemoteRelease @()")
    assert result.returncode != 0
    assert "No published Windows release" in result.stderr


def test_off_repository_asset_url_is_rejected():
    release = json.dumps({"tag_name": TAG, "assets": [{"name": "MiRemote-Windows-x64.zip", "state": "uploaded", "browser_download_url": "https://example.com/untrusted.zip"}]})
    result = expression(f"$r=ConvertFrom-Json '{release}'; Get-MiRemoteAssetUrl $r 'MiRemote-Windows-x64.zip'")
    assert result.returncode != 0
    assert "Unexpected release asset URL" in result.stderr


def test_install_repeat_and_failed_update_preserve_config_and_old_install(tmp_path):
    assert PACKAGE.exists(), "Run tools/package_release.py before testing the installer"
    target = tmp_path / "Installation with spaces"
    appdata = Path(os.environ["APPDATA"]) / "MiRemoteWindows/config.json"
    config_before = appdata.read_bytes() if appdata.exists() else None
    first = install(PACKAGE, target)
    assert first.returncode == 0, first.stderr + first.stdout
    report = json.loads(first.stdout.strip())
    exe = Path(report["exe"])
    assert exe.exists() and report["self_test_success"] and not report["launched"]
    assert report["hardware_verified"] is False
    marker = exe.parent / "user-note.txt"
    marker.write_text("keep this file", encoding="utf-8")
    current_before = (target / "current.json").read_bytes()
    second = install(PACKAGE, target)
    assert second.returncode == 0, second.stderr
    assert json.loads(second.stdout)["exe"] == str(exe)
    assert marker.read_text(encoding="utf-8") == "keep this file"
    wrong_hash = install(PACKAGE, target, checksum="0" * 64, tag="windows-v9.9.9-bad-hash")
    assert wrong_hash.returncode != 0 and "SHA256 mismatch" in wrong_hash.stderr
    assert (target / "current.json").read_bytes() == current_before
    assert exe.exists() and not list(target.glob(".staging-*"))
    broken = tmp_path / "broken.zip"
    fake_exe = bytearray(1024)
    fake_exe[:2] = b"MZ"
    fake_exe[0x3C:0x40] = (128).to_bytes(4, "little")
    fake_exe[128:134] = b"PE\0\0\x64\x86"
    with zipfile.ZipFile(broken, "w") as archive:
        archive.writestr("MiRemote-Windows.exe", fake_exe)
        archive.writestr("LICENSE.txt", "fixture")
        archive.writestr("THIRD-PARTY-NOTICES.txt", "fixture")
    failed = install(broken, target, tag="windows-v9.9.9-broken-executable")
    assert failed.returncode != 0
    assert (target / "current.json").read_bytes() == current_before
    assert exe.exists() and marker.exists() and not list(target.glob(".staging-*"))
    assert (appdata.read_bytes() if appdata.exists() else None) == config_before


@pytest.mark.parametrize("entry", ["../escaped.txt", "/escaped.txt", "C:/escaped.txt"])
def test_zip_cannot_escape_installation(tmp_path, entry):
    package = tmp_path / "malicious.zip"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr(entry, "must not escape")
    target = tmp_path / "app"
    result = install(package, target)
    assert result.returncode != 0
    assert "Unsafe ZIP entry path" in result.stderr
    assert not (tmp_path / "escaped.txt").exists()
    assert not (target / "current.json").exists()
    assert not list(target.glob(".staging-*"))


def test_release_archives_are_self_contained_without_private_artifacts():
    with zipfile.ZipFile(PACKAGE) as archive:
        assert "MiRemote-Windows.exe" in archive.namelist()
        assert "LICENSE.txt" in archive.namelist()
        assert any(name.startswith("licenses/") for name in archive.namelist())
        assert not any("artifacts/" in name or "config.json" in name for name in archive.namelist())
    with zipfile.ZipFile(RELEASE / "miremote-windows-installer.zip") as archive:
        prefix = "miremote-windows-installer/"
        text = archive.read(prefix + "SKILL.md").decode("utf-8")
        installer_hash = hashlib.sha256(archive.read(prefix + "scripts/install.ps1")).hexdigest()
        assert f'installer-sha256: "{installer_hash}"' in text
        assert prefix + "references/first-use.md" in archive.namelist()
    with zipfile.ZipFile(RELEASE / "MiRemote-Windows-source.zip") as archive:
        assert "miremote/windows/miremote_windows/__main__.py" in archive.namelist()
        assert not any(part in {"artifacts", ".venv", "__pycache__", "dist"} for name in archive.namelist() for part in Path(name).parts)
