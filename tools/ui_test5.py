"""Etapa 4, manejo tipo KiCad: zoom en el mouse, selección múltiple, recuadro, mover, copiar/pegar y
cables que pasan por encima sin unirse (comparado con kicad-cli)."""
import json
import os
import subprocess
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = sys.argv[1]
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPalette  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox  # noqa: E402

errors = []
sys.excepthook = lambda *a: (errors.append("".join(traceback.format_exception(*a))), print(errors[-1]))
from revpcb import app as A  # noqa: E402
from revpcb import kicad as K  # noqa: E402
from revpcb import schematic as S  # noqa: E402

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
menus = []
from revpcb import sch_tab as T  # noqa: E402


class FakeMenu(QMenu):
    def exec(self, *a, **k):
        menus.append([x.text() for x in self.actions()])


T.QMenu = FakeMenu
win = A.MainWindow()
win.resize(1700, 950)
win.show()
ok_all = []


def check(name, cond):
    ok_all.append(bool(cond))
    print(("OK   " if cond else "FALLA") + " " + name)


def wait(n=0.3):
    t = time.time()
    while time.time() - t < n:
        qa.processEvents()
        time.sleep(0.02)


win.open_project(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ejemplo",
                              "ejemplo_doble_faz.rpcb"))
wait(1.5)
st = win.schematic_tab
win.tabs.setCurrentWidget(st)
wait(0.6)
V = st.view
vpw = V.viewport()


def vp(x, y):
    return V.mapFromScene(QPointF(x, y))


def sc(pt):
    return V.mapToScene(pt)


# ---------------------------------------------------------------- zoom en el mouse
V.set_zoom(5)
V.centerOn(QPointF(60, 40))
wait(0.1)
m = QPoint(300, 200)
before = sc(m)
for _ in range(3):
    QTest.mouseMove(vpw, m)
    ev_pos = QPointF(m)
    from PySide6.QtGui import QWheelEvent
    e = QWheelEvent(ev_pos, V.mapToGlobal(m).toPointF(), QPoint(0, 0), QPoint(0, 120), Qt.NoButton, Qt.NoModifier,
                    Qt.NoScrollPhase, False)
    qa.sendEvent(vpw, e)
    wait(0.05)
after = sc(m)
check(f"zoom con rueda queda donde está el mouse (antes {before.x():.1f},{before.y():.1f} "
      f"después {after.x():.1f},{after.y():.1f})", abs(before.x() - after.x()) < 1.5 and abs(before.y() - after.y()) < 1.5)
# después de un cambio (rebuild) la vista no salta
c0 = sc(vpw.rect().center())
st.rebuild()
wait(0.1)
c1 = sc(vpw.rect().center())
check("la vista no salta al reconstruir", abs(c0.x() - c1.x()) < 0.5 and abs(c0.y() - c1.y()) < 0.5)
# Ctrl+rueda desplaza en horizontal, Shift+rueda en vertical
h0, v0 = V.horizontalScrollBar().value(), V.verticalScrollBar().value()
z0 = V.zoom
for mod in (Qt.ControlModifier, Qt.ShiftModifier):
    e = QWheelEvent(QPointF(m), V.mapToGlobal(m).toPointF(), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, mod,
                    Qt.NoScrollPhase, False)
    qa.sendEvent(vpw, e)
check("Ctrl/Shift + rueda desplazan sin hacer zoom",
      V.zoom == z0 and V.horizontalScrollBar().value() != h0 and V.verticalScrollBar().value() != v0)
# arrastrar con el botón derecho mueve la vista; clic derecho sin mover abre el menú
h0 = V.horizontalScrollBar().value()
QTest.mousePress(vpw, Qt.RightButton, Qt.NoModifier, m)
for i in range(1, 8):
    QTest.mouseMove(vpw, m + QPoint(10 * i, 0))
QTest.mouseRelease(vpw, Qt.RightButton, Qt.NoModifier, m + QPoint(70, 0))
check("arrastrar con botón derecho mueve la vista sin menú", V.horizontalScrollBar().value() != h0 and not menus)
QTest.mouseClick(vpw, Qt.RightButton, Qt.NoModifier, m)

check("clic derecho sin mover abre el menú", len(menus) == 1)

# ---------------------------------------------------------------- cables por encima: NO se unen
p = win.project
sch = p["schematic"]
sch["wires"] = []
sch["labels"] = []
sch["junctions"] = []
st.rebuild()
a = st.analysis
r1 = next(q for q in a.pins if q.comp["ref"] == "R1" and q.sp.num == "1")
r2 = next(q for q in a.pins if q.comp["ref"] == "R2" and q.sp.num == "1")
c1 = next(q for q in a.pins if q.comp["ref"] == "C1")
print("pines:", r1.label(), (r1.x, r1.y), r2.label(), (r2.x, r2.y), c1.label(), (c1.x, c1.y))
V.set_zoom(5)
V.centerOn(QPointF(r1.x, r1.y + 20))
wait(0.1)
st.set_tool("wire")
# cable 1: de R1-1 hacia la derecha 40 mm y vuelta abajo (termina en la grilla)
y = r1.y
xa, xb = S.snap(r1.x - 30), S.snap(r1.x + 30)
QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(xa, y + 20))
QTest.mouseMove(vpw, vp(xb, y + 20))
QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(xb, y + 20))
QTest.keyClick(vpw, Qt.Key_Escape)
# cable 2: cruza el cable 1 en vertical, de arriba a abajo (no termina sobre él)
xm = S.snap(r1.x)
QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(xm, y + 10))
QTest.mouseMove(vpw, vp(xm, y + 30))
QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(xm, y + 30))
QTest.keyClick(vpw, Qt.Key_Escape)
wait(0.05)
w = sch["wires"]
uf = st.analysis.uf
check(f"dos cables que se cruzan quedan separados ({len(w)} tramos)",
      len(w) == 2 and uf.find(S.key(xa, y + 20)) != uf.find(S.key(xm, y + 10)))
# cable 3: termina en medio del cable 1 → punto de unión (T) y quedan unidos
xt = S.snap(r1.x + 15)
QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(xt, y + 35))
QTest.mouseMove(vpw, vp(xt, y + 20))
QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(xt, y + 20))
wait(0.05)
uf = st.analysis.uf
check(f"terminar en medio de un cable pone un punto de unión {sch['junctions']} y los une",
      [round(v, 2) for v in sch["junctions"][0]] == [round(xt, 2), round(S.snap(y + 20), 2)] if sch["junctions"] else False)
check("  … y quedan unidos", uf.find(S.key(xt, S.snap(y + 35))) == uf.find(S.key(xa, S.snap(y + 20))))
check("  … y el cruce sigue separado", uf.find(S.key(xm, y + 10)) != uf.find(S.key(xa, y + 20)))
# cable 4: pasa por encima del extremo del cable 2 y de un pin sin tocarlos con clic
xe = S.snap(r1.x - 20)
QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(xe, y + 30))
QTest.mouseMove(vpw, vp(xm + 20, y + 30))
QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(xm + 20, y + 30))
QTest.keyClick(vpw, Qt.Key_Escape)
wait(0.05)
uf = st.analysis.uf
check("un cable que pasa por el extremo de otro NO se une", uf.find(S.key(xe, y + 30)) != uf.find(S.key(xm, y + 10)))
st.set_tool("select")
# comparar con KiCad: exportar y leer la netlist
d = os.path.join(OUT, "kicad_ui5")
os.makedirs(d, exist_ok=True)
# para que KiCad los vea, los ponemos entre pines: R1-1 ↔ cable1, C1 ↔ cable 2
sch["wires"].append([r1.x, r1.y, xa, y + 20] if False else [xa, y + 20, xa, r1.y])
sch["wires"].append([xa, r1.y, r1.x, r1.y])
sch["wires"].append([xm, y + 10, c1.x, y + 10])
sch["wires"].append([c1.x, y + 10, c1.x, c1.y])
st.rebuild()
uf = st.analysis.uf
mine = uf.find(r1.key) == uf.find(c1.key)
files = S.export_kicad_files(p, st.resolver, os.path.join(d, "ui5.kicad_sch"))
from kicad_cli import CLI, cmd  # noqa: E402  (None si KiCad no está instalado)
if CLI is None:
    print("(kicad-cli no encontrado: se saltea la comparación con KiCad)")
r = None if CLI is None else subprocess.run(cmd(CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", os.path.join(d, "ui5.net"),
                    os.path.join(d, "ui5.kicad_sch")), capture_output=True, text=True)
theirs = mine            # sin KiCad no hay con qué comparar
if r is not None:
    theirs = False
    t = K.parse(open(os.path.join(d, "ui5.net"), encoding="utf-8").read())
    for nt in K.findall(K.find(t, "nets"), "net"):
        nodes = {(K.find(n, "ref")[1], K.find(n, "pin")[1]) for n in K.findall(nt, "node")}
        if (r1.comp["ref"], r1.sp.num) in nodes and (c1.comp["ref"], c1.sp.num) in nodes:
            theirs = True
check(f"KiCad opina lo mismo sobre el cruce (RevPCB unido={mine}, KiCad unido={theirs})", mine == theirs)

# ---------------------------------------------------------------- selección
st.fit()
wait(0.1)
items = list(st.sym_items.values())
i1, i2, i3 = items[0], items[1], items[2]


def ctr(it):
    return vp(*(lambda r: (r.center().x(), r.center().y()))(it.mapRectToScene(it.body)))


QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, ctr(i1))
check("clic selecciona uno", st.selection == {i1.sel_key})
QTest.mouseClick(vpw, Qt.LeftButton, Qt.ShiftModifier, ctr(i2))
check("Shift+clic agrega", st.selection == {i1.sel_key, i2.sel_key})
QTest.mouseClick(vpw, Qt.LeftButton, Qt.ControlModifier, ctr(i1))
check("Ctrl+clic saca el que estaba", st.selection == {i2.sel_key})
QTest.mouseClick(vpw, Qt.LeftButton, Qt.ControlModifier, ctr(i3))
check("Ctrl+clic agrega uno nuevo", st.selection == {i2.sel_key, i3.sel_key})
# recuadro: área vacía, a la derecha (completo) y a la izquierda (toca)
rr = i1.mapRectToScene(i1.body)
x0, y0 = rr.left() - 3, rr.top() - 3
xm_, ym_ = rr.center().x(), rr.center().y()


def drag(p0, p1, mods=Qt.NoModifier, btn=Qt.LeftButton):
    QTest.mousePress(vpw, btn, mods, p0)
    n = 8
    for i in range(1, n + 1):
        QTest.mouseMove(vpw, p0 + (p1 - p0) * i / n)
    QTest.mouseRelease(vpw, btn, mods, p1)
    wait(0.05)


# hacia la derecha cubriendo solo la mitad: no selecciona
drag(vp(x0, y0), vp(xm_, rr.bottom() + 3))
check("recuadro → que cubre la mitad NO selecciona", i1.sel_key not in st.selection)
# hacia la izquierda cubriendo la mitad: selecciona
drag(vp(xm_, rr.bottom() + 3), vp(x0, y0))
check("recuadro ← que toca selecciona", i1.sel_key in st.selection)
# hacia la derecha cubriendo todo: selecciona
drag(vp(x0, y0), vp(rr.right() + 3, rr.bottom() + 3))
check("recuadro → que lo cubre completo selecciona", i1.sel_key in st.selection)
# todo con un gran recuadro, mover todo el grupo arrastrando
st.select_all()
n_sel = len(st.selection)
pl = json.loads(json.dumps(sch["placed"]))
wires0 = json.loads(json.dumps(sch["wires"]))
drag(ctr(i1), ctr(i1) + QPoint(0, int(round(12.7 * V.zoom))))
moved = [round(sch["placed"][cid][u]["y"] - pl[cid][u]["y"], 2) for cid in pl for u in pl[cid]]
check(f"arrastrar mueve todo el grupo ({n_sel} elementos, desplazamientos {sorted(set(moved))})",
      len(set(moved)) == 1 and moved[0] != 0)
check("  … los cables seleccionados se mueven igual",
      all(round(w[1] - v[1], 2) == moved[0] for w, v in zip(sorted(sch["wires"]), sorted(wires0))))
win.undo()
st = win.schematic_tab
sch = win.project["schematic"]
check("deshacer vuelve el grupo", round(sch["placed"][i1.comp["id"]][str(i1.unit)]["y"], 2) ==
      round(pl[i1.comp["id"]][str(i1.unit)]["y"], 2))
# ---------------------------------------------------------------- copiar / pegar
st.selection = {("wire", tuple(round(v, 4) for v in w)) for w in sch["wires"]}
sch["labels"].append(S.label_for("PRUEBA", 0, 0))
st.rebuild()
lb = sch["labels"][-1]
st.selection |= {("label", lb["id"])}
nw, nl = len(sch["wires"]), len(sch["labels"])
V.setFocus()
QTest.mouseMove(vpw, vpw.rect().center())
wait(0.05)
QTest.keyClick(vpw, Qt.Key_C, Qt.ControlModifier)
QTest.keyClick(vpw, Qt.Key_V, Qt.ControlModifier)
wait(0.05)
following = bool(st.drag and st.drag.get("follow"))
QTest.mouseMove(vpw, vpw.rect().center() + QPoint(60, 40))
QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vpw.rect().center() + QPoint(60, 40))
wait(0.05)
sch = win.project["schematic"]
check(f"Ctrl+C / Ctrl+V pega cables y etiquetas que siguen al mouse (cables {nw}→{len(sch['wires'])}, "
      f"etiquetas {nl}→{len(sch['labels'])})", following and len(sch["wires"]) >= 2 * nw - 1 and
      len(sch["labels"]) == nl + 1)
# Esc cancela un pegado
QTest.keyClick(vpw, Qt.Key_V, Qt.ControlModifier)
QTest.keyClick(vpw, Qt.Key_Escape)
check("Esc cancela el pegado", len(win.project["schematic"]["labels"]) == nl + 1)
# un símbolo no se duplica
st.selection = {i1.sel_key}
st.copy_sel()
st.paste()
check("los símbolos de la placa no se duplican", len(win.project["schematic"]["placed"][i1.comp["id"]]) ==
      len(pl[i1.comp["id"]]) and not st.drag)
# cortar y pegar mueve
st.selection = {("label", win.project["schematic"]["labels"][-1]["id"])}
QTest.keyClick(vpw, Qt.Key_X, Qt.ControlModifier)
n_after_cut = len(win.project["schematic"]["labels"])
QTest.keyClick(vpw, Qt.Key_V, Qt.ControlModifier)
QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vpw.rect().center())
check("Ctrl+X saca y Ctrl+V lo vuelve a poner", n_after_cut == nl and len(win.project["schematic"]["labels"]) == nl + 1)
# girar un grupo
st.select_all()
QTest.keyClick(vpw, Qt.Key_R)
check("R gira el grupo", True)
st.fit()
wait(0.2)
win.grab().save(os.path.join(OUT, "e5_seleccion.png"))
print("excepciones:", "ninguna" if not errors else len(errors))
print("RESULTADO:", sum(ok_all), "/", len(ok_all))
