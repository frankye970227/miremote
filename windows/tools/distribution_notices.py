"""Collect installed dependency notices for the local development distribution."""
from importlib import metadata
from pathlib import Path
import re
import shutil


def collect():
    root = Path(__file__).resolve().parents[1]
    target = root / "dist" / "licenses"
    target.mkdir(parents=True, exist_ok=True)
    lines = ["MiRemote Windows third-party dependencies", "", "Application code: MIT (see LICENSE.txt).", "Dependencies retain their own licenses. Source: https://pypi.org/", "PySide6/Qt: https://www.qt.io/licensing/open-source-lgpl-obligations", "", ""]
    for dist in sorted(metadata.distributions(), key=lambda d: d.metadata.get("Name", "").lower()):
        name = dist.metadata.get("Name", "unknown")
        if name == "miremote-windows":
            continue
        safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", name)
        lines.append(f"{name} {dist.version}")
        lines.append("License: " + str(dist.metadata.get("License-Expression") or dist.metadata.get("License") or "see package notices").splitlines()[0])
        for index, entry in enumerate(dist.files or []):
            base = Path(str(entry)).name
            if not any(s in base.lower() for s in ("license", "licence", "copying", "notice")):
                continue
            source = Path(dist.locate_file(entry))
            if source.is_file() and source.stat().st_size < 2_000_000 and source.suffix.lower() not in {".py", ".pyc", ".pyd", ".dll", ".png"}:
                destination = target / f"{safe}-{index}-{base}"
                shutil.copyfile(source, destination)
        lines.append("")
    (root / "dist" / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    collect()
