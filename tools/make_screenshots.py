"""Saca las capturas del README a partir de ejemplo/FrontPanel_ejemplo.rpcb.

    python tools/make_screenshots.py [carpeta]        (por defecto: docs/img)
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "img")
os.makedirs(OUT, exist_ok=True)

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QPalette  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from revpcb import app as A  # noqa: E402

qa = QApplication(sys.argv)
qa.setStyle("Fusion")
pal = QPalette()
for role, col in A.DARK.items():
    pal.setColor(role, QColor(col))
qa.setPalette(pal)
qa.setStyleSheet("QTabBar::tab{padding:7px 4px;} QTabBar::tab:selected{color:#4FC3F7; font-weight:bold;}"
                 "QGroupBox{font-weight:bold; margin-top:8px;} "
                 "QGroupBox::title{subcontrol-origin:margin; left:6px; padding:0 3px;}")
A.use_ui_font()
win = A.MainWindow()
win.resize(1600, 900)
win.show()


def wait(n=0.4):
    t = time.time()
    while time.time() - t < n:
        qa.processEvents()
        time.sleep(0.02)


def shot(name, width=1400):
    wait(0.5)
    img = win.grab().toImage().convertToFormat(win.grab().toImage().Format.Format_RGB888)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width() * 3]
    a = cv2.cvtColor(a.reshape(img.height(), img.width(), 3), cv2.COLOR_RGB2BGR)
    if a.shape[1] > width:
        a = cv2.resize(a, (width, round(a.shape[0] * width / a.shape[1])), interpolation=cv2.INTER_AREA)
    path = os.path.join(OUT, name)
    cv2.imwrite(path, a, [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(name, a.shape[1], "x", a.shape[0], os.path.getsize(path) // 1024, "KB")


win.open_project(os.path.join(ROOT, "ejemplo", "FrontPanel_ejemplo.rpcb"))
t0 = time.time()
while (win.processed("top") is None or win.processed("bottom") is None) and time.time() - t0 < 30:
    wait(0.1)
wait(1.0)
win.set_overlay(mix=50)      # solo para la captura: las dos caras mezcladas (no se guarda)

# ---- 1 · imágenes: resultado, alinear y superponer
it = win.images_tab
win.tabs.setCurrentWidget(it)
it.select_side("top")
it.b_res.setChecked(True)
wait()
it.fit()
shot("1_imagenes.jpg")
it.b_align.setChecked(True)
wait(0.6)
it.align_top.fit()
it.align_bot.fit()
shot("1b_alinear.jpg")
it.b_ovl.setChecked(True)
wait(0.6)
it.ovl_view.fit()
shot("1c_superponer.jpg")

# ---- 2 · componentes y nodos: lado a lado y transparencia con miniaturas
bt = win.board_tab
win.tabs.setCurrentWidget(bt)
bt.left_tabs.setCurrentIndex(0)
bt.set_view("side")
wait(0.6)
bt.fit_all()
shot("2_componentes.jpg")
bt.set_view("both")
bt.left_tabs.setCurrentIndex(1)
wait(0.6)
bt.fit_all()
shot("2b_capas.jpg")
bt.left_tabs.setCurrentIndex(0)

# ---- 3 · netlist
win.tabs.setCurrentWidget(win.netlist_tab)
wait(0.6)
shot("3_netlist.jpg")

# ---- 4 · esquemático
st = win.schematic_tab
win.tabs.setCurrentWidget(st)
wait(1.0)
st.selection = set()
st.fit()
shot("4_esquematico.jpg")
win.project_dirty = False
win.set_dirty(False)
win.close()
