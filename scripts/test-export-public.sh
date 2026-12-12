#!/bin/bash
# Exercise privacy boundaries with synthetic files; no app, keychain or user config is touched.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
mkdir -p "$ROOT/.build"
WORK="$(mktemp -d "$ROOT/.build/export-public-test.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
python3 - "$ROOT" "$WORK" <<'PY'
import shutil
import subprocess
import sys
from pathlib import Path

root, work = map(Path, sys.argv[1:])
fixture = work / "fixture"
files = [
    "Package.swift", "build.sh", "LICENSE",
    "Resources/Info-app.plist", "Resources/Info-cli.plist",
    "Resources/AppIcon.icns", "Resources/AppIcon-master.png",
    "scripts/sign.sh", "scripts/setup-signing.sh", "scripts/package.sh",
    "scripts/miremote-notify.sh", "scripts/install.sh",
    "scripts/export-public.sh", "scripts/package-public.sh",
    "docs/PUBLIC-DISTRIBUTION.md",
    ".github/workflows/public-release.yml", "docs/PUBLIC-README.md",
    "Sources/MiRemote/main.swift",
]
for name in files:
    path = fixture / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("public fixture\n", encoding="utf-8")
shutil.copyfile(root / "scripts/export-public.sh", fixture / "scripts/export-public.sh")
private_files = [
    ".git/config", ".env", ".build/config.json", "dist/private.zip",
    "Resources/default-config.json", "docs/internal.md", "docs/screenshot.png",
    "mockups/review.html", "Sources/.DS_Store", "identity.p12",
]
for name in private_files:
    path = fixture / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("PRIVATE FIXTURE DO NOT EXPORT", encoding="utf-8")

def run(destination):
    return subprocess.run(
        ["bash", str(fixture / "scripts/export-public.sh"), str(destination)],
        capture_output=True, text=True)

output = work / "public"
result = run(output)
assert result.returncode == 0, result.stderr
actual = {p.relative_to(output).as_posix() for p in output.rglob("*") if p.is_file()}
expected = set(files) - {"docs/PUBLIC-README.md"}
expected |= {"README.md", ".gitignore", "NOTICE"}
assert actual == expected, (actual - expected, expected - actual)
assert (output / "README.md").read_text() == "public fixture\n"
assert not any("PRIVATE FIXTURE" in p.read_text() for p in output.rglob("*") if p.is_file())
assert not (output / ".git").exists()
print("PASS allowlist excludes history, local data, default config and screenshots")

result = subprocess.run(
    ["bash", str(output / "scripts/export-public.sh"), str(work / "re-export")],
    capture_output=True, text=True)
assert result.returncode == 0, result.stderr
assert (work / "re-export/README.md").read_text() == "public fixture\n"
print("PASS public snapshot can be exported again with its root README")

(output / "keep.txt").write_text("keep")
assert run(output).returncode != 0
assert (output / "keep.txt").read_text() == "keep"
print("PASS existing output is preserved")

assert run(fixture / "Sources/public-copy").returncode != 0
assert not (fixture / "Sources/public-copy").exists()
print("PASS output cannot be nested into application source")

link = fixture / "Sources/MiRemote/linked.swift"
link.symlink_to(fixture / ".env")
assert run(work / "symlink-output").returncode != 0
assert not (work / "symlink-output").exists()
link.unlink()
print("PASS symlink source is rejected")

source = fixture / "Sources/MiRemote/main.swift"
source.write_text('let path = "' + "/" + 'Users/private/example"\n')
assert run(work / "private-path-output").returncode != 0
assert not (work / "private-path-output").exists()
print("PASS personal home path is rejected")
source.write_text('let token = "ghp_' + "A" * 36 + '"\n')
assert run(work / "credential-output").returncode != 0
assert not (work / "credential-output").exists()
print("PASS credential-shaped source is rejected")

for label, value in [
    ("email", "test-user" + "@" + "example.invalid"),
    ("windows-path", "C:" + r"\Users\private\config.json"),
    ("access-key", "LTAI" + "A" * 20),
]:
    source.write_text(value)
    dest = work / label
    result = run(dest)
    assert result.returncode != 0 and not dest.exists()
    assert value not in result.stderr + result.stdout
source.write_text("test-user" + "@" + "users.noreply.github.com")
assert run(work / "public-alias").returncode == 0
print("PASS personal email, Windows paths and cloud IDs are rejected without echoing them")
PY
