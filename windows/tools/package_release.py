"""Package the Windows app and its shareable installer skill, without private artifacts."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skills" / "miremote-windows-installer"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_zip(path: Path, files: list[tuple[Path, str]]) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for source, name in sorted(files, key=lambda pair: pair[1]):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, source.read_bytes())


def package(tag: str, output: Path | None = None) -> dict:
    if not re.fullmatch(r"windows-v\d[\w.-]*", tag, flags=re.ASCII):
        raise ValueError("Expected a windows-v release tag")
    dist = ROOT / "windows" / "dist"
    required = ("MiRemote-Windows.exe", "LICENSE.txt", "THIRD-PARTY-NOTICES.txt", "使用说明.md", "PORTING.md", "TESTING.md", "PRESETS.md")
    for name in required:
        if not (dist / name).is_file():
            raise FileNotFoundError(f"Build the Windows application first: {name}")
    manifest_line = (dist / "SHA256SUMS").read_text(encoding="ascii").strip()
    if manifest_line != f"{sha256(dist / 'MiRemote-Windows.exe')}  MiRemote-Windows.exe":
        raise ValueError("The built executable no longer matches its checksums")
    if not (dist / "licenses").is_dir() or not list((dist / "licenses").iterdir()):
        raise ValueError("Dependency license files are missing")
    installer = SKILL / "scripts" / "install.ps1"
    # Pin identical installer bytes for a cloned skill and the published
    # single-file bootstrap, regardless of Git's platform newline conversion.
    installer.write_bytes(installer.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    installer_hash = sha256(installer)
    skill_path = SKILL / "SKILL.md"
    skill_text, count = re.subn(r'installer-sha256: "[0-9a-f]{64}"', f'installer-sha256: "{installer_hash}"', skill_path.read_text(encoding="utf-8"))
    if count != 1:
        raise ValueError("Expected exactly one installer checksum in SKILL.md")
    skill_path.write_text(skill_text, encoding="utf-8", newline="\n")
    output = output or ROOT / "windows" / "artifacts" / "release" / tag
    output.mkdir(parents=True, exist_ok=True)
    app_files = [(dist / name, name) for name in (*required, "SHA256SUMS")]
    app_files.extend((p, p.relative_to(dist).as_posix()) for p in (dist / "licenses").rglob("*") if p.is_file())
    write_zip(output / "MiRemote-Windows-x64.zip", app_files)
    skill_files = [(p, "miremote-windows-installer/" + p.relative_to(SKILL).as_posix()) for p in SKILL.rglob("*") if p.is_file()]
    write_zip(output / "miremote-windows-installer.zip", skill_files)
    shutil.copyfile(SKILL / "scripts" / "install.ps1", output / "install.ps1")
    shutil.copyfile(skill_path, output / "SKILL.md")
    listed = subprocess.check_output(["git", "ls-files", "-c", "-o", "--exclude-standard", "-z"], cwd=ROOT).decode("utf-8").split("\0")
    source_files = []
    for name in set(filter(None, listed)):
        path = ROOT / name
        if not path.is_file() or path.is_symlink():
            continue
        if any(part in {".git", ".venv", "__pycache__", ".pytest_cache", "artifacts", "dist", ".build", "build"} for part in Path(name).parts):
            continue
        if path.name.startswith(".env") or path.suffix.lower() in {".log", ".wav", ".pem", ".key", ".pfx", ".p12", ".exe"}:
            continue
        if not (name.startswith(("windows/", "skills/", "Sources/", "Resources/", "scripts/", ".github/")) or name in {"LICENSE", "NOTICE", "README.md", ".gitignore", ".gitattributes", "Package.swift", "build.sh"}):
            continue
        source_files.append((path, "miremote/" + name))
    write_zip(output / "MiRemote-Windows-source.zip", source_files)
    assets = ("MiRemote-Windows-x64.zip", "MiRemote-Windows-source.zip", "miremote-windows-installer.zip", "SKILL.md", "install.ps1")
    hashes = {name: sha256(output / name) for name in assets}
    (output / "SHA256SUMS").write_text("".join(f"{digest}  {name}\n" for name, digest in hashes.items()), encoding="ascii")
    result = {"tag": tag, "output": str(output.resolve()), "assets": hashes, "hardware_verified": False}
    (output / "release-manifest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", default="windows-v0.1.0-preview.1")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    print(json.dumps(package(args.tag, args.output), ensure_ascii=False))
