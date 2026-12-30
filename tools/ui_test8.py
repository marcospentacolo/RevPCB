"""Etapa 2: panel «Colocar» (recuerda tipo / encapsulado / medidas), encapsulados estándar con pads y cuerpo,
rueda para ajustar medidas, calibración con un encapsulado, medidas de un componente ya puesto, matrices N × M,
selección múltiple, recuadro, mover en grupo, copiar / pegar y arrastrar con el botón derecho."""
import math
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = sys.argv[1]
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPalette, QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

errors = []
sys.excepthook = lambda *a: (errors.append("".join(traceback.format_exception(*a))), print(errors[-1]))
from revpcb import app as A  # noqa: E402
from revpcb import board_tab as BT  # noqa: E402
from revpcb import model as M  # noqa: E402
from revpcb import packages as P  # noqa: E402

qa = QApplication(sys.argv)
qa.setOrganizationName("RevPCB-pruebas")       # ajustes aparte de los del programa
qa.setApplicationName("ui_test8")
QSettings().clear()
import testkit  # noqa: E402
testkit.guard(qa)
qa.setStyle("Fusion")
pal = QPalette()
for role, col in A.DARK.items():
    pal.setColor(role, QColor(col))
qa.setPalette(pal)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
menus = []


class FakeMenu(BT.QMenu):
    def exec(self, *a, **k):
        menus.append([x.text() for x in self.actions()])
        return None


BT.QMenu = FakeMenu
win = A.MainWindow()
win.resize(1700, 950)
win.show()
res = []


def check(name, cond):
    res.append(bool(cond))
    print(("OK   " if cond else "FALLA") + " " + name)


def wait(n=0.3):
    t = time.time()
    while time.time() - t < n:
        qa.processEvents()
        time.sleep(0.02)


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
win.open_project(os.path.join(ROOT, "ejemplo", "placa_superior.jpg") if False else
                 os.path.join(ROOT, "ejemplo", "ejemplo_doble_faz.rpcb"))
wait(1.5)
p = win.project
p["board"]["ppm"] = 0.0           # empezar sin escala
p["board"]["width_mm"] = 0.0
bt = win.board_tab
win.tabs.setCurrentWidget(bt)
bt.set_view("top")
wait(0.4)
V, vp = bt.view, bt.view.viewport()
V.set_zoom(1.0)
V.centerOn(QPointF(800, 500))
wait(0.2)
pan = bt.panel


def wheel(steps, pos=QPoint(400, 300), mods=Qt.NoModifier):
    for _ in range(abs(steps)):
        e = QWheelEvent(QPointF(pos), V.mapToGlobal(pos).toPointF(), QPoint(0, 0),
                        QPoint(0, 120 if steps > 0 else -120), Qt.NoButton, mods, Qt.NoScrollPhase, False)
        qa.sendEvent(vp, e)
    wait(0.05)


def dist(a, b):
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def pin(c, num):
    return next(q for q in c["pins"] if q["num"] == num)


# ---- 1. colocar sin diálogo: arranca en pines libres sin escala (lo recomendado)
bt.add_component()
wait(0.2)
check("«+ Componente» abre el panel (sin diálogo) y sin escala arranca en pines libres",
      pan.isVisible() and bt.tool == "free" and pan.tpl.itemData(0) == "free")
check("«Pines libres» es la primera opción y dice que se recomienda sin calibrar",
      "recomendado" in pan.tpl.itemText(0))
check("tipo y encapsulado en una ventana aparte (no en el costado)",
      pan.win.isVisible() and pan.win.isWindow() and pan.kind.window() is pan.win and pan.pkg.window() is pan.win)
check("las medidas en una ventanita flotante sobre la foto",
      pan.float.isVisible() and pan.float.parentWidget() is bt.view and pan.spin["size"].window() is win
      and pan.float.geometry().intersects(bt.view.rect()))
pan.win.hide()
wait(0.1)
check("cerrar la ventana deja seguir colocando con la ventanita", bt.tool == "free" and pan.float.isVisible())
pan.b_win.click()
wait(0.1)
check("«Tipo y encapsulado…» la vuelve a abrir", pan.win.isVisible())

# ---- 2. elegir un encapsulado estándar: SOIC-8 con pads y cuerpo
pan.pkg.setCurrentIndex(pan.pkg.findData("SOIC-8"))
wait(0.2)
g = bt.ghost_comp
check("elegir SOIC-8 pasa a ubicar con 8 pines y pads rectangulares",
      bt.tool == "place" and len(g["pins"]) == 8 and all(q.get("pad") for q in g["pins"]))
check("el fantasma dibuja el cuerpo del encapsulado", bt.ghost is not None and bt.ghost.bpath is not None)
k0 = bt.guess_ppm()
d12 = dist(pin(g, "1"), pin(g, "2"))
check(f"paso 1,27 mm a la escala supuesta ({d12:.2f} px ≈ {1.27 * k0:.2f})", abs(d12 - 1.27 * k0) < 1e-6)
# rueda sobre el valor marcado: paso entre pines
pan.rad["pitch"].setChecked(True)
QTest.mouseMove(vp, QPoint(400, 300))
wait(0.1)
zoom0 = V.zoom
wheel(3)
g = bt.ghost_comp
d12b = dist(pin(g, "1"), pin(g, "2"))
check(f"la rueda con ◉ «Paso» agranda el paso ({d12:.1f} → {d12b:.1f} px) sin hacer zoom",
      d12b > d12 * 1.05 and abs(V.zoom - zoom0) < 1e-9)
pan.rad["span"].setChecked(True)
s0 = dist(pin(g, "1"), pin(g, "8"))
wheel(-2)
s1 = dist(pin(bt.ghost_comp, "1"), pin(bt.ghost_comp, "8"))
check(f"◉ «Separación»: la distancia entre filas cambia ({s0:.1f} → {s1:.1f})", s1 < s0)
pan.rad["n"].setChecked(True)
wheel(1)
check("en un encapsulado fijo (SOIC-8) la cantidad de pines no se puede tocar",
      len(bt.ghost_comp["pins"]) == 8 and not pan.rad["n"].isEnabled())
pan.r_zoom.setChecked(True)
wheel(1)
check("con ◉ «Rueda = zoom» vuelve a hacer zoom", V.zoom > zoom0)
V.set_zoom(1.0)
V.centerOn(QPointF(800, 500))
wait(0.1)

# ---- 3. ubicar: guarda las medidas para cambiarlas después
target = QPointF(700, 450)
bt.place_at(target)
u = M.find_component(p, bt.sel_comp)
check("al ubicarlo queda con su encapsulado y sus medidas guardadas",
      u and u["package"] == "SOIC-8" and u.get("gen", {}).get("tpl") == "dual" and bt.tool == "select")
check("el panel se cierra al terminar", not pan.isVisible() and bt.props.isVisible())

# ---- 4. el siguiente arranca igual: mismo encapsulado y medidas, aunque cambie el tipo
bt.add_component()
wait(0.1)
same = bt.ghost_comp and abs(dist(pin(bt.ghost_comp, "1"), pin(bt.ghost_comp, "2")) - d12b) < 1e-6
check("el próximo arranca con el último encapsulado y medidas (sin elegir nada)",
      bt.tool == "place" and pan.gen.get("pkg") == "SOIC-8" and same)
pan.kind.setCurrentIndex(pan.kind.findData("Capacitor"))
wait(0.1)
check("cambiar el tipo mantiene la disposición y las medidas (y cambia la referencia a C…)",
      pan.gen.get("tpl") == "dual" and abs(dist(pin(bt.ghost_comp, "1"), pin(bt.ghost_comp, "2")) - d12b) < 1e-6
      and pan.info["ref"].startswith("C"))
size_before = pan.gen["size"]
pan.tpl.setCurrentIndex(pan.tpl.findData("free"))
wait(0.1)
check("pasar a pines libres mantiene el tamaño del pin",
      bt.tool == "free" and abs(bt.free_comp["pin_size"] - size_before) < 1e-6)
pan.tpl.setCurrentIndex(pan.tpl.findData("sip"))
wait(0.1)
check("y volver a 1 × N mantiene el paso", bt.tool == "place" and abs(pan.gen["pitch"] - d12b) < 1e-6
      and abs(dist(pin(bt.ghost_comp, "1"), pin(bt.ghost_comp, "2")) - d12b) < 1e-6)
bt.set_tool("select")

# ---- 5. matriz de conectores N × M
bt.add_component()
pan.pkg.setCurrentIndex(pan.pkg.findData("Matriz N × M paso 2,54"))
wait(0.1)
pan.spin["rows"].setValue(3)
pan.spin["cols"].setValue(5)
wait(0.1)
g = bt.ghost_comp
check(f"matriz 3 × 5: {len(g['pins'])} pines", len(g["pins"]) == 15)
check("numeración por filas: el 2 está al lado del 1", abs(pin(g, "2")["y"] - pin(g, "1")["y"]) < 1e-6)
pan.order.setCurrentIndex(pan.order.findData("cols"))
wait(0.1)
g = bt.ghost_comp
check("numeración por columnas: el 2 está debajo del 1", abs(pin(g, "2")["x"] - pin(g, "1")["x"]) < 1e-6)
bt.place_at(QPointF(1000, 300))
j = M.find_component(p, bt.sel_comp)
check("la matriz se ubica como conector (J…)", j["ref"].startswith("J") and len(j["pins"]) == 15)

# ---- 6. medidas de un componente ya ubicado (cambian en vivo, conservan los nodos)
bt.select(u["id"])
bt.assign_net(u, pin(u, "1"), "VCC")
bt.assign_net(u, pin(u, "8"), "GND")
bt.select(u["id"])
a_r = u.get("angle", 0.0)
win.activateWindow()
V.setFocus()
wait(0.2)
QTest.keyClick(V, Qt.Key_R)
wait(0.1)
p = win.project
u = M.find_component(p, u["id"])
check("R gira 90° lo seleccionado", abs((u.get("angle", 0.0) - a_r) % 360 - 90) < 1e-6)
from PySide6.QtWidgets import QInputDialog  # noqa: E402
_gd = QInputDialog.getDouble
QInputDialog.getDouble = staticmethod(lambda *a, **k: (12.5, True))
bt.rotate_ask()
QInputDialog.getDouble = _gd
p = win.project
u = M.find_component(p, u["id"])
check("«Girar…» lo inclina los grados pedidos", abs((u.get("angle", 0.0) - a_r) % 360 - 102.5) < 1e-6)
wait(0.1)
o0 = P.frame(u)
bt.edit_geometry()
wait(0.1)
check("«Medidas» abre el panel con el componente", pan.isVisible() and pan.mode == "edit" and bt.edit_id == u["id"])
pan.rad["pitch"].setChecked(True)
QTest.mouseMove(vp, QPoint(400, 300))
d_before = dist(pin(u, "1"), pin(u, "2"))
wheel(2)
u = M.find_component(p, u["id"])
check(f"la rueda cambia el paso del componente puesto ({d_before:.1f} → {dist(pin(u, '1'), pin(u, '2')):.1f})",
      dist(pin(u, "1"), pin(u, "2")) > d_before)
o1 = P.frame(u)
check("sin moverlo de lugar ni de giro", abs(o0[0] - o1[0]) < 1e-6 and abs(o0[1] - o1[1]) < 1e-6
      and abs(u["angle"] - 102.5) < 1e-6)
pan.pkg.setCurrentIndex(pan.pkg.findData("SOIC-14"))
wait(0.1)
u = M.find_component(p, u["id"])
check("cambiarle el encapsulado a SOIC-14: 14 pines y los nodos de 1 y 8 siguen",
      len(u["pins"]) == 14 and pin(u, "1")["net"] == "VCC" and pin(u, "8")["net"] == "GND")
win.undo()
wait(0.1)
p = win.project                   # deshacer reemplaza el proyecto por la copia anterior
u = M.find_component(p, u["id"])
check("Ctrl+Z deshace el cambio de medidas", len(u["pins"]) == 8)
pan.finished.emit()
wait(0.1)
check("«Listo» cierra el panel", not pan.isVisible() and bt.edit_id is None)

# ---- 7. calibrar con un encapsulado de referencia (no agrega componentes)
check("todavía sin escala", not win.px_per_mm())
n_comps = len(win.project["components"])
bt.start_calib_pkg()
wait(0.1)
pan.pkg.setCurrentIndex(pan.pkg.findData("Chip 1206"))
wait(0.1)
ref = bt.calib_item
check("calibrar: herramienta aparte con la referencia sobre la foto (no es el fantasma de colocar)",
      pan.mode == "calib" and bt.tool == "calibpkg" and bt.place_calib and ref is not None
      and len(ref.comp["pins"]) == 2 and bt.ghost is None)
check("calibrando sólo se ve la referencia: componentes y conexiones ocultos",
      all(not it.isVisible() for it in bt.items.values()) and not bt.ratsnest)
check("en calibración las medidas estándar quedan fijas (solo escala y giro)",
      not pan.spin["span"].isEnabled() and pan.rad["scale"].isEnabled() and not pan.rad["pitch"].isVisible())
check("al empezar la rueda hace zoom (primero se navega)", pan.r_zoom.isChecked() and not bt.calib_placed)
k_before = pan.gen["k"]
z0 = V.zoom
QTest.mouseMove(vp, QPoint(420, 320))
wait(0.05)
wheel(3)
check(f"rueda: zoom ({z0:.2f} → {V.zoom:.2f}), sin cambiar la referencia", V.zoom > z0 * 1.05
      and pan.gen["k"] == k_before)
from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402


def hover(pt):
    """Mover el mouse sobre la vista sin mover el cursor real (con ventanas reales QTest.mouseMove lo mueve)."""
    qa.sendEvent(vp, QMouseEvent(QEvent.MouseMove, QPointF(pt), QPointF(vp.mapToGlobal(pt)), Qt.NoButton,
                                 Qt.NoButton, Qt.NoModifier))
    wait(0.05)


hover(QPoint(400, 300))
fc = bt.calib_item.rect.center()
check("antes del clic la referencia sigue al mouse",
      (V.mapFromScene(fc) - QPoint(400, 300)).manhattanLength() < 6)
h0 = V.horizontalScrollBar().value()
QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, QPoint(400, 300))
wait(0.05)
check("clic: la deja ahí (sin calibrar ni agregar nada)", bt.calib_placed and not win.px_per_mm()
      and len(win.project["components"]) == n_comps)
hover(QPoint(600, 450))
check("ya ubicada, no sigue al mouse", bt.calib_item.rect.center() == fc)
# arrastrar en vacío mueve la vista (con el botón izquierdo)
from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402


def ldrag(a, b, n=6):
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, a)
    for i in range(1, n + 1):
        pt = a + (b - a) * i / n
        ev = QMouseEvent(QEvent.MouseMove, QPointF(pt), QPointF(vp.mapToGlobal(pt)), Qt.NoButton,
                         Qt.LeftButton, Qt.NoModifier)
        QApplication.sendEvent(vp, ev)
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, b)
    wait(0.05)


V.set_zoom(V.zoom * 3)
wait(0.1)
h0, v0 = V.horizontalScrollBar().value(), V.verticalScrollBar().value()
fc = bt.calib_item.rect.center()
empty = V.mapFromScene(fc) + QPoint(150, 120)
ldrag(empty, empty + QPoint(-120, -80))
h1, v1 = V.horizontalScrollBar().value(), V.verticalScrollBar().value()
check(f"arrastrar en vacío mueve la vista ({h1 - h0}, {v1 - v0}) y no la referencia",
      (h1 - h0) > 50 and bt.calib_item.rect.center() == fc)
pan.rad["scale"].setChecked(True)
QTest.mouseMove(vp, V.mapFromScene(fc))
body0 = bt.calib_item.bpath.boundingRect().width()
wheel(6)
k_after = pan.gen["k"]
check(f"la rueda agranda el encapsulado ({k_before:.2f} → {k_after:.2f} px/mm)", k_after > k_before * 1.05)
body1 = bt.calib_item.bpath.boundingRect().width()
check(f"y agranda también el cuerpo, no sólo los pads ({body0:.1f} → {body1:.1f} px)",
      abs(body1 / body0 - k_after / k_before) < 1e-3)
check("la ventanita muestra las medidas del cuerpo", pan.body_lbl.text().startswith("Cuerpo: 3,20 × 1,60 mm"))
pan.pkg.setCurrentIndex(pan.pkg.findData("LED 5 mm"))
wait(0.1)
check("un LED de 5 mm muestra su cuerpo redondo",
      "Ø 5,80 mm" in pan.body_lbl.text() and bt.calib_item.bpath is not None)
pan.pkg.setCurrentIndex(pan.pkg.findData("Chip 1206"))
wait(0.1)
wheel(6)
k_after = pan.gen["k"]
# arrastrar la referencia la mueve; un clic en vacío la trae, sin calibrar ni agregar nada
c0 = bt.calib_item.rect.center()
start = V.mapFromScene(c0)
ldrag(start, start + QPoint(50, 20))
c1 = bt.calib_item.rect.center()
check(f"arrastrar mueve la referencia ({c1.x() - c0.x():.1f}, {c1.y() - c0.y():.1f})",
      c1.x() - c0.x() > 1 and c1.y() - c0.y() > 0.3)
QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, QPoint(300, 250))
wait(0.1)
check("un clic en vacío la trae ahí, sin calibrar ni agregar componentes",
      bt.tool == "calibpkg" and not win.px_per_mm() and len(win.project["components"]) == n_comps
      and (V.mapFromScene(bt.calib_item.rect.center()) - QPoint(300, 250)).manhattanLength() < 6)
a0 = pan.info.get("angle", 0.0)
win.activateWindow()
V.setFocus()
wait(0.2)
QTest.keyClick(V, Qt.Key_R)
wait(0.1)
check("R gira la referencia 90°", abs((pan.info.get("angle", 0.0) - a0) % 360 - 90) < 1e-6)
QTest.keyClick(V, Qt.Key_R)
QTest.keyClick(V, Qt.Key_R)
QTest.keyClick(V, Qt.Key_R)
wait(0.1)
span_px = dist(pin(bt.calib_item.comp, "1"), pin(bt.calib_item.comp, "2"))
pan.b_cal.click()
wait(0.1)
ppm = win.px_per_mm()
check(f"«Calibrar»: escala = {ppm:.3f} px/mm (los pads del 1206 a 3,0 mm = {span_px / 3.0:.3f})",
      ppm and abs(ppm - k_after) < 1e-6 and abs(span_px / 3.0 - ppm) < 1e-6)
check("y termina: no queda ningún componente nuevo, vuelve a seleccionar y se ve todo otra vez",
      bt.tool == "select" and bt.calib_item is None and not pan.isVisible()
      and len(win.project["components"]) == n_comps and all(it.isVisible() for it in bt.items.values()))

# ---- 8. selección múltiple, recuadro y mover en grupo
p = win.project
comps = [c for c in p["components"] if bt.shows(c)][:3]
bt.fit_all()
wait(0.2)


def vpt(c):
    it = bt.items[c["id"]]
    return V.mapFromScene(it.rect.center())


a, b = comps[0], comps[1]
QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, vpt(a))
QTest.mouseClick(vp, Qt.LeftButton, Qt.ShiftModifier, vpt(b))
check("clic + Shift+clic: dos seleccionados", bt.sel_ids == {a["id"], b["id"]})
QTest.mouseClick(vp, Qt.LeftButton, Qt.ControlModifier, vpt(a))
check("Ctrl+clic saca uno", bt.sel_ids == {b["id"]})
QTest.mouseClick(vp, Qt.LeftButton, Qt.ControlModifier, vpt(a))
check("Ctrl+clic lo vuelve a agregar", bt.sel_ids == {a["id"], b["id"]})
# mover en grupo
pa, pb = (pin(a, a["pins"][0]["num"])["x"], pin(b, b["pins"][0]["num"])["x"])
start = vpt(a)
QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, start)
QTest.mouseMove(vp, start + QPoint(10, 0))
QTest.mouseMove(vp, start + QPoint(40, 0))
QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, start + QPoint(40, 0))
wait(0.1)
dxa = a["pins"][0]["x"] - pa
dxb = b["pins"][0]["x"] - pb
check(f"arrastrar mueve a los dos juntos ({dxa:.1f} y {dxb:.1f})", dxa > 1 and abs(dxa - dxb) < 1e-6)
# recuadro de ventana (→) y de cruce (←) alrededor del componente a
it = bt.items[a["id"]]
r = it.rect
tl = V.mapFromScene(r.topLeft()) + QPoint(-14, -14)
br = V.mapFromScene(r.bottomRight()) + QPoint(14, 14)
mid = QPoint(V.mapFromScene(r.center()).x(), br.y())
print("al empezar el recuadro hay:", V.hit(QPointF(tl)), bt.route_hit(V.mapToScene(tl), V.zoom, V.face))
bt.select(None)
QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, tl)
QTest.mouseMove(vp, tl + QPoint(8, 8))
QTest.mouseMove(vp, mid)
QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, mid)
check("recuadro → que lo cubre a medias no lo selecciona", a["id"] not in bt.sel_ids)
QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, tl)
QTest.mouseMove(vp, tl + QPoint(8, 8))
QTest.mouseMove(vp, br)
QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, br)
check("recuadro → que lo cubre completo lo selecciona", a["id"] in bt.sel_ids)
bt.select(None)
right = QPoint(br.x(), tl.y())
QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, right)
QTest.mouseMove(vp, right + QPoint(-8, 8))
QTest.mouseMove(vp, mid)
QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, mid)
check("recuadro ← que lo toca lo selecciona", a["id"] in bt.sel_ids)

# ---- 9. copiar y pegar (el pegado sigue al mouse; Shift+clic sigue pegando)
bt.select_many([a["id"], b["id"]])
n0 = len(p["components"])
V.setFocus()
QTest.keyClick(vp, Qt.Key_C, Qt.ControlModifier)
QTest.keyClick(vp, Qt.Key_V, Qt.ControlModifier)
wait(0.1)
check("Ctrl+C / Ctrl+V: el pegado sigue al mouse", bt.tool == "paste" and len(bt.paste_items) == 2)
spot = V.mapFromScene(QPointF(300, 300))
QTest.mouseMove(vp, spot)
QTest.mouseClick(vp, Qt.LeftButton, Qt.ShiftModifier, spot)
QTest.mouseMove(vp, spot + QPoint(60, 0))
QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, spot + QPoint(60, 0))
wait(0.1)
new = p["components"][n0:]
refs = [c["ref"] for c in p["components"]]
check(f"Shift+clic pega y sigue, clic pega y termina: {len(new)} nuevos ({', '.join(c['ref'] for c in new)})",
      len(new) == 4 and bt.tool == "select")
src_nets = sorted(q["net"] for c in (a, b) for q in c["pins"])
check(f"los pegados tienen referencias nuevas y conservan los nodos ({', '.join(n for n in src_nets if n)})",
      len(set(refs)) == len(refs) and any(src_nets)
      and sorted(q["net"] for c in new[2:] for q in c["pins"]) == src_nets)
check("los pegados quedan seleccionados para cambiarles los datos", bt.sel_ids == {c["id"] for c in new[2:]})
QTest.keyClick(vp, Qt.Key_Delete)
check("Supr borra los dos seleccionados", len(p["components"]) == n0 + 2)
win.undo()
p = win.project
check("Ctrl+Z los vuelve", len(p["components"]) == n0 + 4)
# «Limpiar pines»: borra de una vez nodos y/o nombres de lo seleccionado
pasted = p["components"][n0 + 2:n0 + 4]
for q in pasted[0]["pins"]:
    q["name"] = "P" + q["num"]
bt.select_many([c["id"] for c in pasted])
bt.clear_pins("nets")
p = win.project
pasted = [M.find_component(p, c["id"]) for c in pasted]
check("«Quitar todos los nodos» deja los pegados sin nodos y los nombres igual",
      all(not q["net"] for c in pasted for q in c["pins"]) and all(q["name"] for q in pasted[0]["pins"]))
check("y no toca los originales", sorted(q["net"] for c in (M.find_component(p, a["id"]), M.find_component(p, b["id"]))
                                      for q in c["pins"]) == src_nets)
bt.clear_pins("names")
pasted = [M.find_component(p, c["id"]) for c in pasted]
check("«Borrar los nombres de los pines»", all(not q["name"] for q in pasted[0]["pins"]))
win.undo()
win.undo()
p = win.project
pasted = [M.find_component(p, c["id"]) for c in pasted]
check("Ctrl+Z devuelve nodos y nombres", all(q["name"] for q in pasted[0]["pins"])
      and sorted(q["net"] for c in pasted for q in c["pins"]) == src_nets)
bt.select_many([c["id"] for c in pasted])
bt.clear_pins("all")
p = win.project
pasted = [M.find_component(p, c["id"]) for c in pasted]
check("«Borrar todo»", all(not q["name"] and not q["net"] for c in pasted for q in c["pins"]))

# ---- 10. botón derecho: arrastrar mueve la vista, clic abre el menú
bt.select(None)
h0, v0 = V.horizontalScrollBar().value(), V.verticalScrollBar().value()
V.set_zoom(2.0)
wait(0.1)
h0, v0 = V.horizontalScrollBar().value(), V.verticalScrollBar().value()
menus.clear()
pt = QPoint(500, 400)
QTest.mousePress(vp, Qt.RightButton, Qt.NoModifier, pt)
# QTest.mouseMove no lleva botones apretados: mandar el evento a mano
from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
for i in range(1, 6):
    q = pt + QPoint(12 * i, 8 * i)
    qa.sendEvent(vp, QMouseEvent(QEvent.MouseMove, QPointF(q), V.mapToGlobal(q).toPointF(), Qt.NoButton,
                                 Qt.RightButton, Qt.NoModifier))
QTest.mouseRelease(vp, Qt.RightButton, Qt.NoModifier, pt + QPoint(60, 40))
wait(0.1)
moved = (V.horizontalScrollBar().value(), V.verticalScrollBar().value()) != (h0, v0)
check("arrastrar con el botón derecho mueve la vista sin abrir menú", moved and not menus)
QTest.mouseClick(vp, Qt.RightButton, Qt.NoModifier, pt)
check("clic derecho sin mover abre el menú", len(menus) == 1)

# ---- 11. colocar en dos pasos: clic lo deja quieto, se ajusta cada medida y Enter / «Colocar» lo agrega
bt.select(None)
bt.fit_all()
wait(0.1)
p = win.project
n0 = len(p["components"])
bt.add_component(free=True)
wait(0.1)
pan.pkg.setCurrentIndex(pan.pkg.findData("LQFP / TQFP-144"))
wait(0.1)
check("LQFP-144 con cuerpo: se ve «Ancho del cuerpo» y pasa a integrado (U…)", len(bt.ghost_comp["pins"]) == 144
      and bt.ghost_comp["ref"].startswith("U")
      and pan.rad["body"].isVisible() and pan.b_place.isVisible())
win.activateWindow()
V.setFocus()
wait(0.1)
QTest.mouseMove(vp, QPoint(380, 300))
wait(0.05)
QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, QPoint(380, 300))
wait(0.05)
gc = bt.ghost.rect.center()
check("clic: queda quieto para ajustarlo (no agrega nada todavía)", bt.ghost_placed
      and len(win.project["components"]) == n0 and bt.tool == "place")
QTest.mouseMove(vp, QPoint(600, 450))
wait(0.05)
check("ya no sigue al mouse", bt.ghost.rect.center() == gc)


def pads(c):
    return [tuple(q.get("pad") or ()) for q in c["pins"]]


g0 = bt.ghost_comp
pads0, span0 = pads(g0), pan.gen["span"]
body_0 = P.body_size(pan.gen)
pan.rad["body"].setChecked(True)
wheel(5, pos=V.mapFromScene(gc))
b1 = P.body_size(pan.gen)
check(f"◉ cuerpo + rueda: agranda sólo el cuerpo ({body_0[0]:.1f} → {b1[0]:.1f} px), pads y separación igual",
      b1[0] > body_0[0] * 1.05 and abs(b1[0] / body_0[0] - b1[1] / body_0[1]) < 1e-6
      and pads(bt.ghost_comp) == pads0 and pan.gen["span"] == span0)
check("y no lo mueve de donde quedó", abs(bt.ghost.rect.center().x() - gc.x()) < 1e-6)
pan.rad["span"].setChecked(True)
wheel(-3, pos=V.mapFromScene(gc))
check(f"◉ distancia entre lados: {span0:.1f} → {pan.gen['span']:.1f} px", pan.gen["span"] < span0)
pan.rad["pitch"].setChecked(True)
p0 = pan.gen["pitch"]
wheel(2, pos=V.mapFromScene(gc))
check("◉ paso + rueda", pan.gen["pitch"] > p0)
pan.rad["size"].setChecked(True)
s0 = P.pad_size(pan.gen)
wheel(-2, pos=V.mapFromScene(gc))
check("◉ tamaño del pin + rueda", P.pad_size(pan.gen) < s0)
pan.r_zoom.setChecked(True)
z0 = V.zoom
wheel(2, pos=V.mapFromScene(gc))
check("«Rueda = zoom»: hace zoom sin tocar las medidas", V.zoom > z0 and pan.gen["pitch"] > p0)
gc = bt.ghost.rect.center()
a = V.mapFromScene(gc)
ldrag(a, a + QPoint(40, 30))
gc2 = bt.ghost.rect.center()
check("arrastrarlo lo mueve", gc2.x() - gc.x() > 1 and len(win.project["components"]) == n0)
want = dict(pitch=pan.gen["pitch"], span=pan.gen["span"])
QTest.keyClick(V, Qt.Key_Return)
wait(0.1)
p = win.project
new = p["components"][n0:]
check("Enter lo agrega donde quedó, con las medidas ajustadas", len(new) == 1 and len(new[0]["pins"]) == 144
      and abs(new[0]["gen"]["span"] - want["span"]) < 1e-6 and abs(M.comp_center(new[0])[0] - gc2.x()) < 1)
check("y sigue con otro igual que sigue al mouse", bt.tool == "place" and not bt.ghost_placed
      and pan.gen["span"] == want["span"] and bt.ghost_comp["ref"] != new[0]["ref"])
QTest.mouseMove(vp, QPoint(250, 200))
QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, QPoint(250, 200))
QTest.keyClick(V, Qt.Key_Escape)
wait(0.05)
check("Esc con el componente quieto: vuelve a seguir al mouse (no cancela)", bt.tool == "place"
      and not bt.ghost_placed)
QTest.mouseMove(vp, QPoint(250, 200))
QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, QPoint(250, 200))
pan.b_place.click()
wait(0.05)
QTest.mouseMove(vp, QPoint(500, 200))
QTest.mouseClick(vp, Qt.LeftButton, Qt.ShiftModifier, QPoint(500, 200))
wait(0.05)
QTest.mouseDClick(vp, Qt.LeftButton, Qt.NoModifier, QPoint(300, 420))
wait(0.05)
p = win.project
check(f"«Colocar», Shift+clic y doble clic también agregan: {len(p['components']) - n0} en total",
      len(p["components"]) - n0 == 4)
bt.set_tool("select")

# ---- 12. «Matriz de conectores N × M» (en la lista de tipos): se calza en paso X, paso Y, pads y forma
kinds = [pan.kind.itemData(i) for i in range(pan.kind.count())]
check("en la lista de tipos: «Matriz de conectores N × M» en lugar de 1 fila / 2 filas",
      M.CONN_MATRIX in kinds and "Conector 1 fila" not in kinds and "Conector 2 filas" not in kinds
      and M.kind_info("Conector 1 fila") is not None)
p = win.project
n0 = len(p["components"])
win.activateWindow()
V.setFocus()
bt.add_component()
wait(0.1)
pan.kind.setCurrentIndex(pan.kind.findData(M.CONN_MATRIX))
wait(0.1)
g = bt.ghost_comp
check(f"elegir el tipo abre una matriz de conector ({pan.gen.get('rows')} × {pan.gen.get('cols')}, {g['ref']})",
      bt.tool == "place" and pan.gen["tpl"] == "matrix" and g["ref"].startswith("J")
      and len(g["pins"]) == pan.gen["rows"] * pan.gen["cols"])
acts = [a.text() for a in bt.findChildren(BT.QToolBar)[0].actions()] if bt.findChildren(BT.QToolBar) else []
check("sin botones aparte de «Pines libres» ni «Matriz» en la barra",
      not any("Pines libres" in t or "Matriz" in t for t in acts) and bt.a_add.text() == "+ Componente")
check("la ventanita muestra filas, columnas, paso X, paso Y, pad y forma",
      all(pan.rad[k].isVisible() for k in ("rows", "cols", "pitch", "span", "size"))
      and pan.lbl["pitch"].text().startswith("Paso en X") and pan.lbl["span"].text().startswith("Paso en Y")
      and pan.shape.isVisible())
QTest.mouseMove(vp, QPoint(420, 320))
QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, QPoint(420, 320))
wait(0.05)
gc = V.mapFromScene(bt.ghost.rect.center())
for key, steps in (("rows", 2), ("cols", 3)):
    pan.rad[key].setChecked(True)
    wheel(steps, pos=gc)
rows, cols = pan.gen["rows"], pan.gen["cols"]
g = bt.ghost_comp
check(f"◉ filas / columnas + rueda: {rows} × {cols} = {len(g['pins'])} pines", len(g["pins"]) == rows * cols
      and rows >= 4 and cols >= 8)
px, py = pan.gen["pitch"], pan.gen["span"]
pan.rad["pitch"].setChecked(True)
wheel(3, pos=gc)
pan.rad["span"].setChecked(True)
wheel(-2, pos=gc)
g = bt.ghost_comp
right, below = ("2", str(cols + 1)) if pan.gen.get("order") != "cols" else (str(rows + 1), "2")
dx = abs(pin(g, right)["x"] - pin(g, "1")["x"])
dy = abs(pin(g, below)["y"] - pin(g, "1")["y"])
check(f"paso X y paso Y por separado ({px:.2f}→{dx:.2f}, {py:.2f}→{dy:.2f})", dx > px * 1.03 and dy < py * 0.98
      and abs(dx - pan.gen["pitch"]) < 1e-6 and abs(dy - pan.gen["span"]) < 1e-6)
pan.shape.setCurrentIndex(pan.shape.findData("rect"))
wait(0.05)
check("forma del pad: cuadrado", all((q.get("pad") or [0, 0, ""])[2] == "rect" for q in bt.ghost_comp["pins"]))
QTest.keyClick(V, Qt.Key_Return)
wait(0.05)
j = win.project["components"][-1]
check(f"en KiCad es una tira con todos los pines: {j['symbol']}", j["kind"] == M.CONN_MATRIX
      and j["symbol"] == f"Connector_Generic:Conn_01x{rows * cols:02d}"
      and sorted(int(q["num"]) for q in j["pins"]) == list(range(1, rows * cols + 1)))
bt.set_tool("select")
bt.add_component()
wait(0.1)
pan.kind.setCurrentIndex(pan.kind.findData("Resistencia"))
wait(0.05)
pan.kind.setCurrentIndex(pan.kind.findData(M.CONN_MATRIX))
wait(0.1)
bt.set_tool("select")
bt.add_component()
wait(0.1)
pan.kind.setCurrentIndex(pan.kind.findData("Resistencia"))
wait(0.05)
pan.tpl.setCurrentIndex(pan.tpl.findData("two"))
wait(0.05)
pan.kind.setCurrentIndex(pan.kind.findData(M.CONN_MATRIX))
wait(0.05)
check("elegir «Matriz de conectores N × M» en la lista pasa a la última matriz",
      pan.gen["tpl"] == "matrix" and pan.gen["rows"] == rows and pan.gen["cols"] == cols
      and bt.ghost_comp["ref"].startswith("J"))
bt.set_tool("select")
bt.add_component()
wait(0.1)
pan.kind.setCurrentIndex(pan.kind.findData("Resistencia"))
wait(0.05)
pan.kind.setCurrentIndex(pan.kind.findData(M.CONN_MATRIX))
wait(0.1)
check("la próxima matriz arranca con la última (filas, columnas, pasos y forma)",
      pan.gen["rows"] == rows and pan.gen["cols"] == cols and abs(pan.gen["pitch"] - dx) < 1e-6
      and pan.gen["pad"][2] == "rect" and len(win.project["components"]) == n0 + 1)
bt.set_tool("select")

# ---- 13. vía: como un punto de prueba pero aparte (anillo con agujero, no va al esquemático ni a la BOM)
from revpcb import schematic as S  # noqa: E402
bt.add_component()
wait(0.1)
pan.kind.setCurrentIndex(pan.kind.findData(M.VIA))
wait(0.05)
g = bt.ghost_comp
check(f"«Vía» en la lista: un solo pad redondo ({g['ref']}, {pan.gen.get('pkg')})", len(g["pins"]) == 1
      and g["ref"].startswith("VIA") and g["pins"][0]["pad"][2] == "round" and pan.gen["pkg"].startswith("Vía"))
pan.kind.setCurrentIndex(pan.kind.findData("Punto de prueba"))
wait(0.05)
check("«Punto de prueba» queda aparte (TP…)", bt.ghost_comp["ref"].startswith("TP")
      and pan.gen["pkg"].startswith("Punto de prueba"))
pan.kind.setCurrentIndex(pan.kind.findData(M.VIA))
wait(0.05)
QTest.mouseMove(vp, QPoint(350, 260))
QTest.mouseDClick(vp, Qt.LeftButton, Qt.NoModifier, QPoint(350, 260))
wait(0.05)
bt.set_tool("select")
p = win.project
via = p["components"][-1]
via["pins"][0]["net"] = "GND"
check("la vía se agrega con su nodo", M.is_via(via) and via["ref"].startswith("VIA"))
before = set(p["schematic"]["placed"])
S.auto_place(p, S.Resolver())
check("no va al esquemático", via["id"] not in p["schematic"]["placed"])
check("ni a la lista de materiales", via["ref"] not in M.export_bom(p))

# ---- 14. barra de arriba más corta
tb = bt.findChildren(BT.QToolBar)[0]
texts = [a.text() for a in tb.actions() if a.isVisible() and a.text()]
check(f"vistas «Sup.», «Inf.», «Par»: {texts[:4]}", texts[:4] == ["Sup.", "Inf.", "Par", "Transparencia"])
check("sin «Conexiones», «Nodos en pines», «Ajustar» ni «Miniaturas» en la barra",
      not any(t in texts for t in ("Conexiones", "Nodos en pines", "Ajustar", "Miniaturas"))
      and not hasattr(bt, "op_lbl"))
bt.set_view("both")
wait(0.05)
check(f"los porcentajes de la mezcla en el tooltip de la barrita ({bt.opacity.toolTip()})",
      "%" in bt.opacity.toolTip() and "Sup." in bt.opacity.toolTip())
bt.set_view("top")
wait(0.1)
check("con las miniaturas a la vista no hay botón «◀»", bt.mini_box.isVisible() and not bt.minis_btn.isVisible())
w = sum(bt.center_split.sizes())
bt.center_split.setSizes([w, 0])
bt.on_minis_moved()
wait(0.05)
check("arrastrar el divisor a la derecha las esconde y aparece «◀» en el borde",
      bt.center_split.sizes()[1] == 0 and bt.minis_btn.isVisible() and not bt.a_minis.isChecked()
      and bt.minis_btn.geometry().right() <= bt.view.width())
bt.minis_btn.click()
wait(0.1)
check("«◀» las vuelve a mostrar", bt.center_split.sizes()[1] > 100 and not bt.minis_btn.isVisible()
      and bt.a_minis.isChecked())

# ---- 15. sin «Seleccionar» / «Asignar nodos» / «Nodo:» en la barra: se asigna desde la lista de nodos
texts = [a.text() for a in tb.actions() if a.isVisible() and a.text()]
check("la barra no tiene «Seleccionar», «Asignar nodos», «+ Nodo» ni el combo de nodo",
      not any(t in texts for t in ("Seleccionar", "Asignar nodos", "+ Nodo"))
      and not bt.net_combo.isVisible())
p = win.project
bt.set_tool("select")
c0 = next(c for c in p["components"] if c["pins"] and bt.shows(c) and not M.is_via(c))
pin0 = c0["pins"][0]
net_name = M.add_net(p, "PRUEBA_LISTA")
bt.refresh_nets()
row = next(i for i in range(bt.net_list.count()) if bt.net_list.item(i).data(Qt.UserRole) == net_name)
bt.net_list.setCurrentRow(row)
bt.on_net_list(bt.net_list.item(row))
wait(0.05)
check("clic en un nodo de la lista: entra a asignarlo", bt.tool == "net" and bt.current_net == net_name
      and bt.highlight_net == net_name)
bt.fit_all()
wait(0.1)
pt = V.mapFromScene(QPointF(pin0["x"], pin0["y"]))
hit_pin = V.hit(QPointF(pt))[0]
pin0 = hit_pin.pin if hit_pin is not None else pin0      # el pin que de verdad está bajo el mouse
QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, pt)
wait(0.05)
p = win.project
pin0 = next(q for c in p["components"] for q in c["pins"] if q["id"] == pin0["id"])
check(f"clic en un pin le asigna ese nodo ({pin0['net']})", pin0["net"] == net_name)
menus.clear()
QTest.mouseClick(vp, Qt.RightButton, Qt.NoModifier, pt)
wait(0.05)
check("clic derecho en la placa vuelve a seleccionar (sin abrir menú)", bt.tool == "select" and not menus
      and bt.highlight_net is None)
bt.on_net_list(bt.net_list.item(row))
wait(0.05)
V.setFocus()
QTest.keyClick(V, Qt.Key_Escape)
wait(0.05)
check("Esc también vuelve a seleccionar", bt.tool == "select")
bt.on_net_list(bt.net_list.item(row))
bt.on_net_list(bt.net_list.item(row))
check("otro clic en el mismo nodo de la lista termina", bt.tool == "select")

# ---- 15b. barra, panel derecho y clic derecho
from PySide6.QtWidgets import QGroupBox, QLabel, QPushButton, QToolButton  # noqa: E402
labels = [w.text() for w in tb.findChildren(QLabel)]
btns = [w.text() for w in tb.findChildren(QToolButton) if w.isVisible()]
check(f"«Vista:», «+ Componente» y «Calibrar ▾» como botones ({btns})", "Vista: " in "".join(labels)
      and "+ Componente" in btns and "Calibrar ▾" in btns and "Escala ▾" not in btns)
check("sin la nota de controles arriba de la foto", not bt.hint.isVisible())
groups = [g.title() for g in bt.props.findChildren(QGroupBox)]
check(f"panel derecho agrupado en «Características» y «Pines» ({groups})",
      "Características" in groups and "Pines" in groups)
pbtns = [b.text() for b in bt.props.findChildren(QPushButton)]
check("sin los botones de acciones (están en el clic derecho), queda «Limpiar pines»",
      not any(t in pbtns for t in ("Medidas…", "Rotar 90°", "Girar…", "Espejar", "Duplicar", "Eliminar"))
      and bt.b_clear.isVisible())
cc = next(c for c in win.project["components"] if bt.shows(c) and not M.is_via(c))
bt.select(cc["id"])
menus.clear()
bt.comp_menu(cc, QPoint(0, 0), QPointF(0, 0))
items = menus[-1] if menus else []
check(f"clic derecho: acciones con la tecla entre paréntesis ({items[:5]})",
      "Dimensiones (E)" in items and "Rotar 90° (R)" in items and "Espejar (M)" in items
      and "Eliminar (Supr)" in items and "Limpiar pines" in items)
menus.clear()
bt.pin_menu(cc, cc["pins"][0], QPoint(0, 0))
check("y en el menú de un pin, el submenú del componente", any(t.startswith("Componente ") for t in menus[-1]))
check("la ventanita no muestra teclas", not pan.hint_lbl.isVisible())

# ---- 15c. unidades: mm con escala, px sin escala · «(Sin calibrar)» en el botón
b = win.project["board"]
saved = (b.get("ppm"), b.get("width_mm"))
cc = next(c for c in win.project["components"] if bt.shows(c) and not M.is_via(c))
b["ppm"], b["width_mm"] = None, 0
win.update_info()
bt.select(cc["id"])
check(f"sin escala: «(Sin calibrar)» en rojo y tamaño de pin en px ({bt.p_size.text()})",
      "Sin calibrar" in bt.calib_lbl.text() and "ff5252" in bt.calib_lbl.text()
      and bt.p_size.suffix() == " px")
b["ppm"] = 10.0
win.update_info()
bt.select(cc["id"])
size0 = cc["pin_size"]
check(f"con escala: sin el aviso y el tamaño de pin en mm ({bt.p_size.text()})",
      "Sin calibrar" not in bt.calib_lbl.text() and bt.p_size.suffix() == " mm"
      and abs(bt.p_size.value() - size0 / 10) < 0.01)
bt.on_props()
check("si no se toca el número, el tamaño de pin no cambia", cc["pin_size"] == size0)
bt.p_size.setValue(2.0)
bt.on_props()
cc = M.find_component(win.project, cc["id"])
check(f"2,00 mm con 10 px/mm = 20 px ({cc['pin_size']})", abs(cc["pin_size"] - 20) < 1e-6)
pan.open("place", dict(pan.gen or {"tpl": "two", "pitch": 50, "size": 10}), dict(pan.info or {}))
check(f"la ventanita muestra mm ({pan.spin['size'].suffix()})", pan.spin["size"].suffix() == " mm")
pan.hide()
b["ppm"], b["width_mm"] = saved
win.update_info()

# ---- 15d. la escala no se pierde con deshacer · símbolo dentro del cuerpo · menú «Vista»
from revpcb import body_symbols as BS  # noqa: E402
b = win.project["board"]
win.push_undo()
b["ppm"] = 7.5
win.set_dirty(False)
bt.start_calib_pkg()
wait(0.05)
if bt.panel.gen.get("pkg"):
    bt.do_calibrate()
k_cal = win.project["board"]["ppm"]
check(f"calibrar marca el proyecto como modificado ({k_cal:.2f} px/mm)", win.dirty)
win.undo()
win.undo()
check(f"deshacer no borra la escala calibrada ({win.project['board'].get('ppm')})",
      win.project["board"].get("ppm") == k_cal)
win.redo()
check("rehacer tampoco", win.project["board"].get("ppm") == k_cal)
bt.set_tool("select")
kinds = {}
for kind, pkg in (("Resistencia", "Chip 1206"), ("Capacitor electrolítico", "Chip 1206"),
                  ("Diodo", "Diodo DO-41 (1N4007)"), ("LED", "LED 5 mm"), ("Transistor NPN", "TO-220"),
                  ("MOSFET canal P", "TO-220"), ("Integrado", "SOIC-8")):
    if kind not in [x[0] for x in M.KINDS]:
        continue
    pan.info = dict(kind=kind, ref="X1", side="TH", angle=0)
    pan.gen = P.gen_from_package(pkg, 10.0) if pkg in P.BY_NAME else pan.gen
    kinds[kind] = BS.symbol_kind(bt.build_comp())
check(f"símbolos según el tipo ({kinds})", kinds.get("Resistencia") == "R"
      and kinds.get("Capacitor electrolítico") == "CP" and kinds.get("Diodo") == "D" and kinds.get("LED") == "LED"
      and kinds.get("Transistor NPN") == "NPN" and kinds.get("MOSFET canal P") == "PMOS"
      and kinds.get("Integrado") is None)
sw4 = next((c for c in win.project["components"] if len(c["pins"]) == 4 and (c.get("kind") or "").startswith("Pulsador")),
           None)
pan.info = dict(kind="Pulsador", ref="SW9", side="TH", angle=0)
pan.gen = P.gen_from_package("Chip 1206", 10.0)
check(f"pulsadores: 2 pines y 4 pines (1-4 / 2-3) ({BS.symbol_kind(bt.build_comp())}, "
      f"{sw4 and BS.symbol_kind(sw4)})", BS.symbol_kind(bt.build_comp()) == "SW"
      and (sw4 is None or BS.symbol_kind(sw4) == "SW4"))
check("capa «Símbolo» en Capas", any(k == "symbol" for _, ents in bt.LAYERS for k, _ in ents)
      and bt.layer("symbol"))
names = [t for _, t, _, _ in win.blocks()]
check(f"menú «Vista» con los bloques ({len(names)})", "Vista" in [m.title().replace("&", "")
      for m in win.menuBar().findChildren(BT.QMenu) if m.title()] or win.view_menu.title() == "&Vista")
win.fill_view_menu()
acts = {a.text(): a for a in win.view_menu.actions()}
a_nets = acts.get("Componentes y nodos: Nodos")
a_nets.setChecked(False)
check("destildar «Nodos» lo esconde", not bt.nets_box.isVisibleTo(bt) and bt.right_split.isVisibleTo(bt))
acts["Componentes y nodos: Componente seleccionado"].setChecked(False)
check("sin los dos, se va toda la columna derecha", not bt.right_split.isVisibleTo(bt))
acts["Componentes y nodos: Barra de herramientas"].setChecked(False)
check("y la barra de herramientas", not bt.toolbar.isVisibleTo(bt))
win.show_all_blocks()
wait(0.1)
check("«Mostrar todo» vuelve a mostrar todo", all(v() for _, _, v, _ in win.blocks()))

# ---- 16. la ventana entra en pantallas chicas (o con la escala de Windows alta)
ms = win.minimumSizeHint()
real = QApplication.platformName() != "offscreen"     # sin pantalla las letras miden distinto
check(f"tamaño mínimo de la ventana {ms.width()} × {ms.height()} (entra en una pantalla chica)",
      ms.height() <= 780 and (ms.width() <= 1100 or not real))

win.grab().save(os.path.join(OUT, "d1_colocar.png"))
print("excepciones:", errors[0] if errors else "ninguna")
print(f"RESULTADO: {sum(res)} / {len(res)}")
QSettings().clear()
win.set_dirty(False)
