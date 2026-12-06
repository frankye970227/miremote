from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

root=Path(__file__).resolve().parents[1]
out=root/"artifacts"/"AppIcon.ico"
out.parent.mkdir(parents=True,exist_ok=True)
image=QImage(str(root/"miremote_windows"/"data"/"app-icon.png"))
if image.isNull() or not image.scaled(256,256,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation).save(str(out),"ICO"):
    raise RuntimeError("App icon conversion failed")
