#!/bin/bash
# Export only reviewed source files. Never copy this checkout or its Git history wholesale.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
if [ "$#" -gt 1 ] || [ "${1:-}" = "--help" ]; then
    echo "Usage: scripts/export-public.sh [new-output-directory]"
    exit 2
fi
OUTPUT="${1:-$ROOT/.build/public-source}"
python3 - "$ROOT" "$OUTPUT" <<'PY'
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1]).resolve()
requested = Path(sys.argv[2]).expanduser().absolute()
destination = requested.resolve()
if requested.is_symlink() or requested.exists():
    sys.exit("Export refused: output already exists; choose a new directory.")
if destination == root or destination in root.parents:
    sys.exit("Export refused: output cannot replace the source checkout or a parent.")
if root in destination.parents and destination.relative_to(root).parts[0] != ".build":
    sys.exit("Export refused: outputs inside this checkout must be under .build.")

# Each entry is an explicit reviewed file, rather than a directory-wide copy.
required = [
    "Package.swift", "build.sh", "LICENSE",
    "Resources/Info-app.plist", "Resources/Info-cli.plist",
    "Resources/AppIcon.icns", "Resources/AppIcon-master.png",
    "scripts/sign.sh", "scripts/setup-signing.sh", "scripts/package.sh",
    "scripts/miremote-notify.sh", "scripts/install.sh",
    "scripts/export-public.sh", "scripts/package-public.sh",
    "docs/PUBLIC-DISTRIBUTION.md",
    ".github/workflows/public-release.yml",
]
optional = ["scripts/test-install.sh", "scripts/test-export-public.sh"]
mapping = [(name, name) for name in required]
mapping += [(name, name) for name in optional if (root / name).exists()]
readme = "docs/PUBLIC-README.md" if (root / "docs/PUBLIC-README.md").exists() else "README.md"
mapping.append((readme, "README.md"))

sources = root / "Sources"
if sources.is_symlink() or not sources.is_dir():
    sys.exit("Export refused: Sources must be a real source directory.")
swift_files = []
for current, directories, files in os.walk(sources, followlinks=False):
    for name in directories + files:
        if (Path(current) / name).is_symlink():
            sys.exit("Export refused: symlinks are not allowed under Sources.")
    for name in files:
        if name.endswith(".swift") and not name.startswith("."):
            swift_files.append((Path(current) / name).relative_to(root).as_posix())
if not swift_files:
    sys.exit("Export refused: no Swift source files were found.")
mapping += [(name, name) for name in sorted(swift_files)]

# Catch obvious accidental personal paths or credentials without printing their values.
patterns = [
    re.compile(b"/" + rb"Users/(?!<)[^/\s\"']+/"),
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----"),
    re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
    re.compile(rb"\b[A-Za-z]:[\\/]+Users[\\/]+(?!<)[^\\/\s\"']+[\\/]", re.I),
    # Public GitHub aliases are OK. Never print an address that triggered refusal.
    re.compile(rb"[\w.+%-]+@(?!users\.noreply\.github\.com\b)[\w.-]+\.[a-z]{2,}\b", re.I),
    re.compile(rb"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(rb"\bLTAI[A-Za-z0-9]{12,}\b"),
    re.compile(rb"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}"),
]
for source, target in mapping:
    path = root / source
    if not path.is_file() or path.is_symlink() or any(p.is_symlink() for p in path.parents if p != root.parent):
        sys.exit("Export refused: missing or linked allowlisted file: " + source)
    if path.suffix not in {".png", ".icns"}:
        data = path.read_bytes()
        if any(pattern.search(data) for pattern in patterns):
            sys.exit("Export refused: possible private content in " + source)

destination.parent.mkdir(parents=True, exist_ok=True)
stage = Path(tempfile.mkdtemp(prefix=".miremote-public-export-", dir=destination.parent))
try:
    for source, target in mapping:
        output = stage / target
        output.parent.mkdir(parents=True, exist_ok=True)
        # copyfile deliberately omits extended attributes and local metadata.
        shutil.copyfile(root / source, output)
        output.chmod(0o755 if output.suffix == ".sh" else 0o644)
    (stage / ".gitignore").write_text(
        ".build/\ndist/\n.DS_Store\n._*\n*.dmg\n*.wav\n*.log\n"
        ".env\n.env.*\n*.key\n*.pem\n*.p12\n*.pfx\n"
        "MiRemote-config.json\n", encoding="utf-8")
    (stage / "NOTICE").write_text(
        "MiRemote public distribution\n\n"
        "Based on https://github.com/godarrenw/mi_remote_control\n"
        "Upstream baseline: c2c92899e6a8ecf9dbd85212a1ee2842b0343ec0\n"
        "Modifications and distribution: https://github.com/frankye970227/miremote\n"
        "The original MIT license and copyright notice are retained in LICENSE.\n"
        "This distribution is not an official Xiaomi product.\n", encoding="utf-8")
    if destination.exists() or requested.is_symlink():
        sys.exit("Export refused: output appeared while exporting.")
    stage.rename(destination)
    print("Public source exported to " + str(destination))
    print("Swift source files: " + str(len(swift_files)))
    print("No Git history, local configuration, logs, screenshots or build products copied.")
finally:
    if stage.exists():
        shutil.rmtree(stage)
PY
