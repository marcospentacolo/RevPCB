"""Etapa 1: alinear la cara inferior con la superior marcando puntos (3 = afín, 4+ = perspectiva)."""
import os
import sys
import time
import traceback

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = sys.argv[1]
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPalette  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

errors = []
sys.excepthook = lambda *a: (errors.append("".join(traceback.format_exception(*a))), print(errors[-1]))
from revpcb import app as A  # noqa: E402
from revpcb import imaging  # noqa: E402

res = []


def check(name, cond):
    res.append(bool(cond))
    print(("OK   " if cond else "FALLA") + " " + name)


# ---- placa sintética
W, H = 1200, 800
rng = np.random.default_rng(3)
top = np.full((H, W, 3), (30, 90, 30), np.uint8)
for _ in range(220):
    p1 = tuple(int(v) for v in rng.integers(0, [W, H]))
    p2 = tuple(int(v) for v in rng.integers(0, [W, H]))
    cv2.line(top, p1, p2, (40, 160, 200), int(rng.integers(2, 6)))
feat = [(150, 130), (1040, 160), (1000, 660), (200, 690), (600, 400), (820, 300)]
for i, (x, y) in enumerate(feat):
    cv2.circle(top, (x, y), 18, (240, 240, 240), -1)
    cv2.circle(top, (x, y), 5, (0, 0, 0), -1)
# distorsión de la otra cara: giro 4°, escala 0.93, corrimiento y algo de perspectiva
c, s = np.cos(np.radians(4)) * 0.93, np.sin(np.radians(4)) * 0.93
D = np.array([[c, -s, 60], [s, c, -25], [2.5e-5, -1.5e-5, 1]], np.float64)
distorted = cv2.warpPerspective(top, D, (W, H), borderValue=(20, 20, 20))
bottom_photo = cv2.flip(distorted, 1)          # la foto de la otra cara está espejada (como página de libro)
pt = os.path.join(OUT, "sint_top.png")
pb = os.path.join(OUT, "sint_bottom.png")
cv2.imwrite(pt, top)
cv2.imwrite(pb, bottom_photo)
featD = cv2.perspectiveTransform(np.float64(feat).reshape(-1, 1, 2), D).reshape(-1, 2)

qa = QApplication(sys.argv)
import testkit  # noqa: E402
testkit.guard(qa)
qa.setStyle("Fusion")
pal = QPalette()
for role, col in A.DARK.items():
    pal.setColor(role, QColor(col))
qa.setPalette(pal)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.information = staticmethod(lambda *a, **k: None)
win = A.MainWindow()
win.resize(1700, 950)
win.show()


def wait(n=0.3):
    t = time.time()
    while time.time() - t < n:
        qa.processEvents()
        time.sleep(0.02)


win.load_image("top", pt)
win.load_image("bottom", pb)
t0 = time.time()
while (win.processed("top") is None or win.processed("bottom") is None) and time.time() - t0 < 30:
    wait(0.1)
wait(0.5)
it = win.images_tab
win.tabs.setCurrentWidget(it)
print("plano:", win.board_size())


def board(side, aligned=True):
    pm = win.board_pixmap(side, aligned)
    img = pm.toImage().convertToFormat(pm.toImage().Format.Format_RGB888)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width() * 3]
    return a.reshape(img.height(), img.width(), 3).astype(np.float32)


def diff():
    a, b = board("top"), board("bottom")
    m = 120
    return float(np.mean(np.abs(a[m:-m, m:-m] - b[m:-m, m:-m])))


d0 = diff()
print(f"diferencia entre caras sin alinear: {d0:.1f}")
it.start_align()
wait(0.5)
check("el modo «Alinear caras» muestra las dos caras lado a lado",
      it.align_box.isVisible() and it.align_top.isVisible() and it.align_bot.isVisible())
it.align_top.fit()
it.align_bot.fit()
wait(0.2)


def click(view, x, y):
    view.centerOn(QPointF(x, y))
    wait(0.03)
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, view.mapFromScene(QPointF(x, y)))
    wait(0.05)


for view in (it.align_top, it.align_bot):
    view.set_zoom(1.0)
# 3 puntos en la superior, después los mismos en la inferior
for i in range(3):
    click(it.align_top, *feat[i])
for i in range(3):
    click(it.align_bot, *featD[i])
a = win.project["images"]["bottom"]["align"]
check(f"3 puntos en cada cara guardados ({len(a['top'])} / {len(a['bottom'])})",
      len(a["top"]) == 3 and len(a["bottom"]) == 3)
m, kind, rms = win.align_matrix()
d3 = diff()
print("  ", it.align_lbl.text())
check(f"con 3 puntos se alinea ({kind}): diferencia {d0:.1f} → {d3:.1f}", m is not None and d3 < d0 * 0.6)
# 4º punto: corrige perspectiva
click(it.align_top, *feat[3])
click(it.align_bot, *featD[3])
m, kind, rms = win.align_matrix()
d4 = diff()
print("  ", it.align_lbl.text())
check(f"con 4 puntos corrige la perspectiva ({kind}): diferencia {d3:.1f} → {d4:.1f}", d4 < d3 and d4 < d0 * 0.35)
# 5º y 6º puntos: promedia
for i in (4, 5):
    click(it.align_top, *feat[i])
    click(it.align_bot, *featD[i])
m, kind, rms = win.align_matrix()
d6 = diff()
print("  ", it.align_lbl.text())
check(f"con 6 puntos promedia ({kind}, error {rms:.2f} px): diferencia {d6:.1f}", rms < 3 and d6 < d0 * 0.35)
# comparar la matriz con la distorsión real (debería ser su inversa)
Dinv = np.linalg.inv(D)
Dinv /= Dinv[2, 2]
probe = np.float64([[100, 100], [1100, 100], [1100, 700], [100, 700], [600, 400]]).reshape(-1, 1, 2)
e = np.abs(cv2.perspectiveTransform(probe, m) - cv2.perspectiveTransform(probe, Dinv)).max()
check(f"la corrección coincide con la distorsión real (máx {e:.1f} px en las esquinas)", e < 6)
# arrastrar un punto lo mueve; clic derecho lo borra; deshacer
h = it.align_bot.handles[0]
it.align_bot.centerOn(h.pos())
wait(0.05)
p0 = it.align_bot.mapFromScene(h.pos())
before = list(win.project["images"]["bottom"]["align"]["bottom"][0])
QTest.mousePress(it.align_bot.viewport(), Qt.LeftButton, Qt.NoModifier, p0)
for k in range(1, 6):
    QTest.mouseMove(it.align_bot.viewport(), p0 + QPoint(4 * k, 0))
QTest.mouseRelease(it.align_bot.viewport(), Qt.LeftButton, Qt.NoModifier, p0 + QPoint(20, 0))
wait(0.2)
after = win.project["images"]["bottom"]["align"]["bottom"][0]
check(f"arrastrar un punto lo mueve ({before[0]:.4f} → {after[0]:.4f})", after[0] > before[0])
win.undo()
wait(0.2)
check("deshacer vuelve el punto", win.project["images"]["bottom"]["align"]["bottom"][0] == before)
h = win.images_tab.align_bot.handles[5]
p5 = win.images_tab.align_bot.mapFromScene(h.pos())
win.images_tab.align_bot.centerOn(h.pos())
wait(0.05)
p5 = win.images_tab.align_bot.mapFromScene(h.pos())
QTest.mouseClick(win.images_tab.align_bot.viewport(), Qt.RightButton, Qt.NoModifier, p5)
wait(0.2)
a = win.project["images"]["bottom"]["align"]
check(f"clic derecho borra un punto ({len(a['top'])} / {len(a['bottom'])} → pares {min(len(a['top']), len(a['bottom']))})",
      len(a["bottom"]) == 5)
# arrastrar en vacío mueve la vista y no agrega puntos
v = win.images_tab.align_top
n0 = len(win.project["images"]["bottom"]["align"]["top"])
h0 = v.horizontalScrollBar().value()
v.set_zoom(2)
wait(0.05)
h0 = v.horizontalScrollBar().value()
c0 = QPoint(300, 300)
QTest.mousePress(v.viewport(), Qt.LeftButton, Qt.NoModifier, c0)
for k in range(1, 8):
    QTest.mouseMove(v.viewport(), c0 + QPoint(-10 * k, 0))
QTest.mouseRelease(v.viewport(), Qt.LeftButton, Qt.NoModifier, c0 + QPoint(-70, 0))
wait(0.1)
check("arrastrar en vacío mueve la vista sin agregar puntos",
      v.horizontalScrollBar().value() != h0 and len(win.project["images"]["bottom"]["align"]["top"]) == n0)
v.fit()
wait(0.2)
win.grab().save(os.path.join(OUT, "a1_alinear.png"))
# la etapa 2 usa la cara alineada
bt = win.board_tab
check("la etapa 2 usa la cara alineada", bt.pm_bot is not None and
      bt.pm_bot.cacheKey() == win.board_pixmap("bottom").cacheKey())
# superponer para verificar
win.images_tab.b_ovl.setChecked(True)
wait(0.4)
win.images_tab.ovl_view.fit()
wait(0.2)
win.grab().save(os.path.join(OUT, "a2_superpuestas.png"))
# guardar / abrir
path = os.path.join(OUT, "alineada.rpcb")
win.write(path)
win.open_project(path)
t0 = time.time()
while win.processed("bottom") is None and time.time() - t0 < 30:
    wait(0.1)
wait(0.3)
check(f"al volver a abrir sigue alineada (diferencia {diff():.1f})", abs(diff() - d6) < 3 or diff() < d0 * 0.35)
# quitar alineación
win.images_tab.b_align.setChecked(True)
wait(0.2)
win.images_tab.clear_align()
wait(0.2)
check(f"«Quitar alineación» vuelve a la cara sin corregir (diferencia {diff():.1f})",
      win.project["images"]["bottom"]["align"] is None and abs(diff() - d0) < 1)
# 3 puntos en línea: avisa
win.project["images"]["bottom"]["align"] = {"top": [[0.1, 0.5], [0.5, 0.5], [0.9, 0.5]],
                                            "bottom": [[0.1, 0.5], [0.5, 0.5], [0.9, 0.5]]}
m, why, _ = win.align_matrix()
check(f"3 puntos en línea no se usan y se avisa («{why}»)", m is None and "línea" in why)
win.project["images"]["bottom"]["align"] = None
print("excepciones:", "ninguna" if not errors else len(errors))
print("RESULTADO:", sum(res), "/", len(res))
