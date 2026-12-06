"""Render the actual preset dialog without starting input services."""
import os
os.environ["QT_QPA_PLATFORM"]="offscreen"
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication,QPushButton
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest
from miremote_windows.source_ui import MainWindow,STYLE
from miremote_windows.config import default_config
from miremote_windows.preset_ui import PresetLibraryDialog

app=QApplication([])
for name in ("msyh.ttc","msyhbd.ttc","segoeui.ttf","seguisym.ttf"):
    path=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/name
    if path.exists():
        QFontDatabase.addApplicationFont(str(path))
app.setStyle("Fusion")
app.setStyleSheet(STYLE)
window=MainWindow(default_config(),smoke=True)
dialog=PresetLibraryDialog(window)
out=Path(__file__).resolve().parents[1]/"artifacts/screenshots"
out.mkdir(parents=True,exist_ok=True)
try:
    dialog.show()
    for i,name in enumerate(("presets-all","presets-work","presets-layers","presets-media","presets-meetings")):
        dialog.tabs.setCurrentIndex(i)
        QTest.qWait(80)
        assert dialog.grab().save(str(out/(name+".png")))
    next(b for b in dialog.findChildren(QPushButton) if b.text()=="预览").click()
    QTest.qWait(80)
    assert dialog.grab().save(str(out/"presets-preview.png"))
finally:
    window.controller.close()
