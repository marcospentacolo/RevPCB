"""Genera revpcb/revpcb.png (Linux) y revpcb/revpcb.icns (macOS) a partir de revpcb/revpcb.ico."""
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QIcon, QImageWriter

root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "revpcb")
app = QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
icon = QIcon(os.path.join(root, "revpcb.ico"))
sizes = sorted(icon.availableSizes(), key=lambda s: s.width())
big = sizes[-1] if sizes else None
img = icon.pixmap(256, 256).toImage()
if big is not None and big.width() < 256:
    img = img.scaled(256, 256, Qt.KeepAspectRatio, Qt.SmoothTransformation)
png = os.path.join(root, "revpcb.png")
print("png:", img.save(png), img.width(), "x", img.height())
fmts = [bytes(f).decode() for f in QImageWriter.supportedImageFormats()]
if "icns" in fmts:
    ok = icon.pixmap(512, 512).toImage().scaled(512, 512, Qt.KeepAspectRatio, Qt.SmoothTransformation) \
        .save(os.path.join(root, "revpcb.icns"), "ICNS")
    print("icns:", ok)
else:
    print("icns: este Qt no puede escribir ICNS (formatos:", ", ".join(fmts) + ")")
