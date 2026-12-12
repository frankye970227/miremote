"""Package the Windows app and its shareable installer skill, without private artifacts."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SKILL = "skills/miremote-windows-installer/"
SKILL_FILES = ("SKILL.md", "agents/openai.yaml", "references/first-use.md", "scripts/install.ps1")

# Opt in new release files explicitly. A tracked debug script, extra skill or
# local diagnostics file should never become a public download by accident.
SOURCE_FILES = {
    "LICENSE", "NOTICE", "README.md", ".gitignore", ".gitattributes", "Package.swift", "build.sh",
    ".github/workflows/public-release.yml", ".github/workflows/windows-release.yml",
    "Resources/AppIcon-master.png", "Resources/AppIcon.icns", "Resources/Info-app.plist", "Resources/Info-cli.plist",
    *(SKILL + name for name in SKILL_FILES),
    *("Sources/MiRemote/" + group + "/" + name + ".swift" for group, names in {
        "Actions": ("ActionRunner", "CodexQueuedMessage", "FocusInput", "Macro", "MouseMode",
                    "MouseModeState", "VoiceTrigger", "WindowSwitcher", "WorkspaceActions"),
        "App": ("AppServices", "CodexPresetSelfTest", "Contracts", "EnvironmentCheck", "HealthCheckAssessment",
                "HealthMonitor", "Preflight", "SelfTest", "WeChatVoiceSelfTest", "main"),
        "Audio": ("AudioBridge", "DefaultInput"),
        "Bluetooth": ("ADPCMDecoder", "ATVVBridge"),
        "HID": ("HIDEngine", "KeyRemapper"),
        "Integrations": ("ClaudeHooks", "EventListener"),
        "Mapping": ("MappingEngine", "Presets", "RemoteSimulation"),
        "UI": ("ActionPicker", "AppLifecycle", "AppModel", "DesignSystem", "GUIAppDelegate", "GeneralPage",
               "HealthCheckSheet", "MappingDetailView", "MappingPage", "MappingPresentation", "OnboardingWizard",
               "OverlayCenter", "PreparationApp", "ProfilePage", "RemoteDiagram", "RootView", "StatusItemController", "VoicePage"),
    }.items() for name in names),
    *("scripts/" + name + ".sh" for name in (
        "export-public", "install", "miremote-notify", "package-public", "package",
        "setup-signing", "sign", "test-export-public", "test-install")),
    *("windows/" + name for name in (
        "PORTING.md", "PRESETS.md", "README.md", "RELEASE-NOTES.md", "TESTING.md",
        "build.ps1", "run.ps1", "launcher.py", "pyproject.toml", "requirements-lock.txt",
        "miremote_windows/data/app-icon.png", "miremote_windows/data/app-icon.prompt.txt",
        "miremote_windows/data/mac_presets.json")),
    *("windows/miremote_windows/" + name + ".py" for name in (
        "__init__", "__main__", "app", "config", "controller", "engine", "input_gate",
        "preset_ui", "presets", "protocol", "rawinput", "selftest", "source_ui", "voice", "widgets", "win32")),
    *("windows/tools/" + name + ".py" for name in (
        "distribution_notices", "export_mac_presets", "make_icon", "package_release", "preview_presets")),
    *("windows/tests/test_" + name + ".py" for name in ("core", "presets", "privacy", "windows")),
    "windows/installer_tests/test_installer.py", "windows/installer_tests/test_package_release.py",
}


def read_sources(ref: str = "HEAD") -> dict[str, bytes]:
    # Read committed bytes only. Neither unstaged edits nor links in the local
    # checkout can replace the files that go into the release.
    data = subprocess.check_output(["git", "archive", "--format=zip", ref], cwd=ROOT)
    files = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            name = entry.filename
            if name not in SOURCE_FILES:
                continue
            if stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError(f"Release source must not be a link: {name}")
            files[name] = archive.read(entry)
    for name in SKILL_FILES:
        if SKILL + name not in files:
            raise ValueError(f"Missing committed installer file: {name}")
    return files


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_zip(path: Path, files: dict[str, Path | bytes]) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, source in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, source.read_bytes() if isinstance(source, Path) else source)


def package(tag: str, output: Path | None = None) -> dict:
    if not re.fullmatch(r"windows-v\d[\w.-]*", tag, flags=re.ASCII):
        raise ValueError("Expected a windows-v release tag")
    dist = ROOT / "windows" / "dist"
    required = ("MiRemote-Windows.exe", "LICENSE.txt", "THIRD-PARTY-NOTICES.txt", "使用说明.md", "PORTING.md", "TESTING.md", "PRESETS.md", "SHA256SUMS")
    if dist.resolve() != dist or (dist / "licenses").resolve() != dist / "licenses":
        raise ValueError("Linked build directories are not allowed")
    app_files = {name: dist / name for name in required}
    for name, path in app_files.items():
        if not path.is_file() or path.is_symlink():
            raise FileNotFoundError(f"Build the Windows application first: {name}")
    manifest_line = (dist / "SHA256SUMS").read_text(encoding="ascii").strip()
    if manifest_line != f"{sha256(dist / 'MiRemote-Windows.exe')}  MiRemote-Windows.exe":
        raise ValueError("The built executable no longer matches its checksums")
    # distribution_notices.py creates flat <package>-<index>-<notice> files.
    for path in (dist / "licenses").iterdir():
        if path.is_file() and not path.is_symlink() and re.fullmatch(
            r"[\w.-]+-\d+-.*(?:licen[cs]e|copying|notice)[\w.-]*", path.name, re.IGNORECASE
        ):
            app_files["licenses/" + path.name] = path
    if len(app_files) == len(required):
        raise ValueError("Dependency license files are missing")

    sources = read_sources()
    # Normalize the published copies without editing the installed skill or checkout.
    installer = sources[SKILL + "scripts/install.ps1"].replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    installer_hash = hashlib.sha256(installer).hexdigest()
    skill_text, count = re.subn(r'installer-sha256: "[0-9a-f]{64}"', f'installer-sha256: "{installer_hash}"', sources[SKILL + "SKILL.md"].decode("utf-8"))
    if count != 1:
        raise ValueError("Expected exactly one installer checksum in SKILL.md")
    sources[SKILL + "scripts/install.ps1"] = installer
    sources[SKILL + "SKILL.md"] = skill_text.replace("\r\n", "\n").encode("utf-8")
    output = output or ROOT / "windows" / "artifacts" / "release" / tag
    output.mkdir(parents=True, exist_ok=True)
    assets = ("MiRemote-Windows-x64.zip", "MiRemote-Windows-source.zip", "miremote-windows-installer.zip", "SKILL.md", "install.ps1")
    # CI collects the whole output folder, so reject leftover unrelated files.
    allowed = {*assets, "SHA256SUMS", "release-manifest.json"}
    if any(p.name not in allowed or p.is_symlink() or not p.is_file() for p in output.iterdir()):
        raise ValueError("Use a clean, dedicated release directory")
    write_zip(output / "MiRemote-Windows-x64.zip", app_files)
    write_zip(output / "miremote-windows-installer.zip", {
        "miremote-windows-installer/" + name: sources[SKILL + name] for name in SKILL_FILES
    })
    (output / "install.ps1").write_bytes(installer)
    (output / "SKILL.md").write_bytes(sources[SKILL + "SKILL.md"])
    write_zip(output / "MiRemote-Windows-source.zip", {"miremote/" + name: data for name, data in sources.items()})
    hashes = {name: sha256(output / name) for name in assets}
    (output / "SHA256SUMS").write_text("".join(f"{digest}  {name}\n" for name, digest in hashes.items()), encoding="ascii")
    result = {"tag": tag, "assets": hashes, "hardware_verified": False}
    (output / "release-manifest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", default="windows-v0.1.0-preview.1")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    print(json.dumps(package(args.tag, args.output), ensure_ascii=False))
