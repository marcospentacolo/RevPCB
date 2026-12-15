"""Pruebas de las vistas «Lado a lado» y «Transparencia» con miniaturas."""
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = sys.argv[1]
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

errors = []
sys.excepthook = lambda *a: (errors.append("".join(traceback.format_exception(*a))), print(errors[-1]))
from revpcb import app as A
from revpcb import model as M
from revpcb.board_tab import PinItem, shown_on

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
win.resize(1700, 950)
win.show()


def wait(n=1.0):
    t = time.time()
    while (win.processor.running or win.processor.again or time.time() - t < n) and time.time() - t < 60:
        qa.processEvents()
        time.sleep(0.02)


def shot(name):
    for _ in range(5):
        qa.processEvents()
    win.grab().save(os.path.join(OUT, name))


win.open_project(os.path.join(OUT, "prueba2.rpcb"))
wait()
bt = win.board_tab
win.tabs.setCurrentWidget(bt)
wait(0.3)

# ---- lado a lado
bt.set_view("side")
wait(0.3)
print("lado a lado: panel 2 visible:", bt.view2.isVisible(), "| caras:", bt.view.face, bt.view2.face,
      "| miniaturas ocultas:", not bt.mini_box.isVisible())
print("panel inferior espejado:", bt.view2.sx == -1)
bt.view.set_zoom(1.0)
bt.view.centerOn(700, 500)
qa.processEvents()
c1 = bt.view.mapToScene(bt.view.viewport().rect().center())
c2 = bt.view2.mapToScene(bt.view2.viewport().rect().center())
print("sincronizados: zoom", bt.view2.zoom == bt.view.zoom, "| centro", round(c1.x()), round(c1.y()), "≈",
      round(c2.x()), round(c2.y()))
# un componente movido en un panel se ve movido en el otro (misma escena)
u1 = next(c for c in win.project["components"] if c["ref"] == "U1")
print("misma escena:", bt.view.scene() is bt.view2.scene() is bt.mini_top.scene())
# SMD inferior: no aparece en la cara superior
c1c = next(c for c in win.project["components"] if c["ref"] == "C1")
print("C1 (SMD inf.) en cara superior:", shown_on(c1c["side"], "top"), "| en inferior:", shown_on(c1c["side"], "bottom"))
p = c1c["pins"][0]
vp_top = bt.view.mapFromScene(QPointF(p["x"], p["y"]))
vp_bot = bt.view2.mapFromScene(QPointF(p["x"], p["y"]))
print("clic en C1 desde el panel superior lo encuentra:", bt.view.hit(QPointF(vp_top))[0] is not None,
      "| desde el inferior:", bt.view2.hit(QPointF(vp_bot))[0] is not None)
# marcar desde el panel inferior (clic real con la herramienta de nodos)
q = next(x for x in u1["pins"] if x["num"] == "6")
old = q["net"]
bt.set_current_net("GND")
bt.set_tool("net")
QTest.mouseClick(bt.view2.viewport(), Qt.LeftButton, Qt.NoModifier, bt.view2.mapFromScene(QPointF(q["x"], q["y"])))
print("clic en el panel inferior asigna U1-6 →", q["net"])
bt.set_tool("select")
from PySide6.QtGui import QMouseEvent
from PySide6.QtCore import QEvent
lp = QPointF(bt.view2.mapFromScene(QPointF(u1["pins"][0]["x"], u1["pins"][0]["y"])))
QApplication.sendEvent(bt.view2.viewport(), QMouseEvent(QEvent.MouseMove, lp, bt.view2.viewport().mapToGlobal(lp),
                                                        Qt.NoButton, Qt.NoButton, Qt.NoModifier))
print("cursor espejado en la otra cara:", bt.cursor_view is bt.view2, bt.cursor_pos is not None)
bt.fit_all()
shot("s1_lado_a_lado.png")

# ---- transparencia con miniaturas
bt.set_view("both")
win.set_overlay(mix=35)
wait(0.3)
bt.select(u1["id"])
print("transparencia: miniaturas visibles:", bt.mini_box.isVisible(), "| caras:", bt.mini_top.face, bt.mini_bot.face,
      "| panel 2 oculto:", not bt.view2.isVisible())
bt.view.fit(bt.board_rect())
bt.view.set_zoom(bt.view.zoom * 1.8)
bt.view.centerOn(750, 500)
shot("s2_transparencia.png")
# arrastrar un componente en la vista grande: la miniatura muestra el cambio (misma escena)
x0 = u1["pins"][0]["x"]
cx, cy = M.comp_center(u1)
a = bt.view.mapFromScene(QPointF(cx, cy))
QTest.mousePress(bt.view.viewport(), Qt.LeftButton, Qt.NoModifier, a)
for i in range(1, 6):
    QTest.mouseMove(bt.view.viewport(), a + QPoint(8 * i, 0))
QTest.mouseRelease(bt.view.viewport(), Qt.LeftButton, Qt.NoModifier, a + QPoint(40, 0))
it = bt.items[u1["id"]]
print("arrastre en tiempo real: modelo movió", round(u1["pins"][0]["x"] - x0), "px; ítem compartido:",
      it.scene() is bt.mini_top.scene())
win.undo()
bt.a_minis.setChecked(False)
bt.set_view("both")
print("miniaturas apagadas:", not bt.mini_box.isVisible())
bt.a_minis.setChecked(True)
bt.set_view("top")
print("superior con miniaturas:", bt.mini_box.isVisible())
print("excepciones:", "ninguna" if not errors else len(errors))
win.processor.pool.waitForDone(10000)
