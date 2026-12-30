"""Pruebas de: superposición, deshacer en pines libres, calibración, escala con rueda, panel de pin, quiebres."""
import math
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = sys.argv[1]
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QPalette, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

errors = []
sys.excepthook = lambda *a: (errors.append("".join(traceback.format_exception(*a))), print(errors[-1]))
from revpcb import app as A
from revpcb import model as M

qa = QApplication(sys.argv)
import testkit  # noqa: E402
testkit.guard(qa)
qa.setStyle("Fusion")
pal = QPalette()
for role, col in A.DARK.items():
    pal.setColor(role, QColor(col))
qa.setPalette(pal)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
win = A.MainWindow()
win.resize(1600, 950)
win.show()


def wait():
    t = time.time()
    while (win.processor.running or win.processor.again) and time.time() - t < 60:
        qa.processEvents()
        time.sleep(0.02)
    for _ in range(5):
        qa.processEvents()


def shot(name):
    qa.processEvents()
    win.grab().save(os.path.join(OUT, name))


win.open_project(os.path.join(OUT, "prueba.rpcb"))
wait()
# ---- 1. superposición en el módulo 1
win.tabs.setCurrentWidget(win.images_tab)
it = win.images_tab
it.b_ovl.setChecked(True)
it.ovl_slider.setValue(30)
qa.processEvents()
it.ovl_view.fit()
print("mezcla:", it.ovl_lbl.text(), "| opacidad adelante:", round(it.ovl_front.opacity(), 2))
shot("n1_superponer.png")
it.b_swap.click()
print("invertida:", it.ovl_lbl.text())
it.b_swap.click()

# ---- 2. pines libres + deshacer
bt = win.board_tab
win.tabs.setCurrentWidget(bt)
qa.processEvents()
bt.free_comp = M.new_component("X9")
bt.set_tool("free")
for i in range(3):
    bt.add_free_pin(QPointF(200 + 60 * i, 1050))
win.undo()
x9 = M.find_component(win.project, bt.free_comp["id"])
print("deshacer pin libre:", len(x9["pins"]), "pines")
bt.add_free_pin(QPointF(500, 1050))
x9 = M.find_component(win.project, bt.free_comp["id"])
print("después de agregar otro:", [q["num"] for q in x9["pins"]], "(esperado 1, 2, 3)")
for _ in range(3):
    win.undo()
print("deshacer todo: componente existe:", M.find_component(win.project, x9["id"]) is not None)
bt.add_free_pin(QPointF(200, 1050))
x9 = M.find_component(win.project, bt.free_comp["id"])
print("volver a empezar:", [q["num"] for q in x9["pins"]])
bt.a_select.trigger()
print("botón seleccionar termina pines libres:", bt.tool, bt.free_comp is None)

# ---- 3. calibración
QInputDialog.getDouble = staticmethod(lambda *a, **k: (2.54, True))
bt.start_calib()
bt.calib_click(QPointF(100, 100))
bt.calib_click(QPointF(200, 100))
print("calibrada: px/mm =", round(win.px_per_mm(), 2), "esperado", round(100 / 2.54, 2), "| herramienta:", bt.tool)

# ---- 4. Ctrl + rueda sobre el seleccionado
u1 = next(c for c in win.project["components"] if c["ref"] == "U1")
bt.select(u1["id"])
d0 = math.dist((u1["pins"][0]["x"], u1["pins"][0]["y"]), (u1["pins"][1]["x"], u1["pins"][1]["y"]))
vp = bt.view.viewport()
ev = QWheelEvent(QPointF(300, 300), vp.mapToGlobal(QPointF(300, 300)), QPoint(), QPoint(0, 120), Qt.NoButton,
                 Qt.ControlModifier, Qt.NoScrollPhase, False)
QApplication.sendEvent(vp, ev)
u1 = M.find_component(win.project, u1["id"])
d1 = math.dist((u1["pins"][0]["x"], u1["pins"][0]["y"]), (u1["pins"][1]["x"], u1["pins"][1]["y"]))
print("Ctrl+rueda escala U1:", round(d1 / d0, 3))
win.undo()

# ---- 5. panel de pin
u1 = next(c for c in win.project["components"] if c["ref"] == "U1")
p6 = next(q for q in u1["pins"] if q["num"] == "6")
bt.select(u1["id"], p6["id"])
print("panel:", bt.pin_title.text(), "| info:", bt.s_info.text())
bt.s_name.setText("IN-")
bt.s_net.setCurrentText("Nodo-2")
bt.s_net.lineEdit().editingFinished.emit()
for _ in range(5):
    qa.processEvents()
_, p6 = M.find_pin(win.project, p6["id"])
print("panel aplicó:", p6["name"], p6["net"])

# ---- 6. quiebres en una conexión (arrastre real con el mouse)
bt.view.fit(bt.board_rect())
qa.processEvents()
key, pts = next((k, p) for k, p, f in bt.route_geo if not f and len(p) == 2 and math.dist((p[0].x(), p[0].y()),
                                                                              (p[1].x(), p[1].y())) > 250)
mid = QPointF((pts[0].x() + pts[1].x()) / 2, (pts[0].y() + pts[1].y()) / 2)
a = bt.view.mapFromScene(mid)
bt.set_tool("select")
QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, a)
for i in range(1, 8):
    QTest.mouseMove(vp, a + QPoint(0, 8 * i))
QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, a + QPoint(0, 56))
print("quiebre creado:", len(win.project["routes"].get(key, [])), "punto(s)")
b = bt.view.mapFromScene(QPointF(*win.project["routes"][key][0]))
QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, b)
for i in range(1, 6):
    QTest.mouseMove(vp, b + QPoint(10 * i, 0))
QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, b + QPoint(50, 0))
print("quiebre movido a:", [round(v) for v in win.project["routes"][key][0]])
# la conexión se mantiene aunque haya otra más corta posible
print("conexión conservada:", any(g[0] == key for g in bt.route_geo))
# segundo quiebre en otro tramo de la misma línea
seg = bt.route_geo[[g[0] for g in bt.route_geo].index(key)][1]
m2 = QPointF((seg[0].x() + seg[1].x()) / 2, (seg[0].y() + seg[1].y()) / 2)
c2 = bt.view.mapFromScene(m2)
QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, c2)
for i in range(1, 6):
    QTest.mouseMove(vp, c2 + QPoint(-8 * i, 0))
QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, c2 + QPoint(-40, 0))
print("dos quiebres:", len(win.project["routes"][key]))
shot("n2_quiebres.png")
bt.set_view("both")
bt.view.fit(bt.board_rect())
shot("n3_doble_faz.png")
bt.set_view("top")
d = bt.view.mapFromScene(QPointF(*win.project["routes"][key][0]))
QTest.mouseDClick(vp, Qt.LeftButton, Qt.NoModifier, d)
print("doble clic quita un quiebre:", len(win.project["routes"].get(key, [])))
win.undo()
print("deshacer:", len(win.project["routes"].get(key, [])))
path = os.path.join(OUT, "prueba2.rpcb")
win.write(path)
win.dirty = False
win.open_project(path)
print("guardado con quiebres:", len(win.project["routes"].get(key, [])), "| escala:", round(win.px_per_mm(), 2))
print("excepciones:", "ninguna" if not errors else len(errors))
win.processor.pool.waitForDone(10000)
