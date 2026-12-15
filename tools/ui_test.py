import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = sys.argv[1]
EJ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ejemplo")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

errors = []
sys.excepthook = lambda *a: (errors.append("".join(traceback.format_exception(*a))), print(errors[-1]))

from revpcb import app as A
from revpcb import model as M
from revpcb.board_tab import AddComponentDialog

qa = QApplication(sys.argv)
import testkit  # noqa: E402
testkit.guard(qa)
qa.setStyle("Fusion")
from PySide6.QtGui import QColor, QPalette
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


win.load_image("top", os.path.join(EJ, "placa_superior.jpg"))
win.load_image("bottom", os.path.join(EJ, "placa_inferior.jpg"))
wait()
it = win.images_tab
it.select_side("top")
it.detect()
wait()
print("esquinas superior:", [[round(v) for v in p] for p in win.project["images"]["top"]["quad"]])
it.b_geo.setChecked(True)
it.fit()
shot("1_geometria.png")
it.b_res.setChecked(True)
for k, v in (("contrast", 30), ("clahe", 5), ("sharpness", 80), ("saturation", 25), ("denoise", "bilateral")):
    it.set_param(k, v)
wait()
it.show_params(win.project["images"]["top"]["params"])
it.fit()
shot("2_resultado.png")
it.select_side("bottom")
it.detect()
wait()
print("esquinas inferior:", [[round(v) for v in p] for p in win.project["images"]["bottom"]["quad"]])
it.mm_w.setValue(150)
it.mm_h.setValue(100)
wait()
print("plano:", win.board_size(), "px/mm:", round(win.px_per_mm() or 0, 2))

bt = win.board_tab
win.tabs.setCurrentWidget(bt)
qa.processEvents()
bw, bh = win.board_size()
sx, sy = bw / 1500, bh / 1000


def add(kind, ref, center, pitch=None, span=None, count=None, side="TH", value="", name=""):
    dlg = AddComponentDialog(bt, win.project, win.px_per_mm(), side)
    dlg.kind.setCurrentIndex(next(i for i in range(dlg.kind.count()) if dlg.kind.itemText(i).startswith(kind + " (") or dlg.kind.itemText(i).startswith(kind)))
    dlg.ref.setText(ref)
    dlg.value.setText(value)
    dlg.name.setText(name)
    if count:
        dlg.count.setValue(count)
    if pitch:
        dlg.pitch.setValue(pitch)
    if span:
        dlg.span.setValue(span)
    comp, free = dlg.component()
    bt.ghost_comp = comp
    bt.set_tool("place")
    bt.place_at(QPointF(center[0] * sx, center[1] * sy))
    return M.find_component(win.project, bt.sel_comp)


ppm = win.px_per_mm()
u1 = add("Circuito integrado (2 filas)", "U1", (750, 500), pitch=100 / ppm * sx, span=300 / ppm * sx, count=8,
         name="LM358", value="")
r1 = add("Resistencia", "R1", (250, 500), span=400 / ppm * sy, value="10k")
M.rotate_component(r1)
r2 = add("Resistencia", "R2", (1250, 400), span=200 / ppm * sx, value="4k7")
j1 = add("Conector", "J1", (1300, 700), pitch=50 / ppm * sx, count=3)
c1 = add("Capacitor", "C1", (1000, 150), span=60 / ppm * sx, side="BOTTOM", value="100nF")
c1["package"] = "0805"
bt.changed()
print("componentes:", [(c["ref"], len(c["pins"]), c["side"]) for c in win.project["components"]])
print("U1 pines:", [(q["num"], round(q["x"] / sx), round(q["y"] / sy)) for q in u1["pins"]])

pin = {f"{c['ref']}-{q['num']}": (c, q) for c in win.project["components"] for q in c["pins"]}
for net, members in {"GND": ["U1-4", "J1-1", "C1-2"], "VCC": ["U1-8", "J1-3", "C1-1"],
                     "Nodo-1": ["R1-1", "U1-1"], "Nodo-2": ["U1-2", "R1-2"], "SALIDA": ["U1-7", "R2-1"],
                     "Nodo-3": ["R2-2", "J1-2"]}.items():
    for m in members:
        bt.assign_net(*pin[m], net)

# clic real con la herramienta de nodos
bt.set_current_net("Nodo-3")
bt.set_tool("net")
q = pin["U1-3"][1]
vp = bt.view.mapFromScene(QPointF(q["x"], q["y"]))
QTest.mouseClick(bt.view.viewport(), Qt.LeftButton, Qt.NoModifier, vp)
print("clic en U1-3 →", q["net"])
# arrastre real de un componente
bt.set_tool("select")
c = pin["R2-1"][0]
cx, cy = M.comp_center(c)
x0 = c["pins"][0]["x"]
a = bt.view.mapFromScene(QPointF(cx, cy))
QTest.mousePress(bt.view.viewport(), Qt.LeftButton, Qt.NoModifier, a)
for i in range(1, 6):
    QTest.mouseMove(bt.view.viewport(), a + QPoint(6 * i, 0))
QTest.mouseRelease(bt.view.viewport(), Qt.LeftButton, Qt.NoModifier, a + QPoint(30, 0))
print("arrastre R2: movió", round(c["pins"][0]["x"] - x0, 1), "px del plano")
win.undo()
c = M.find_component(win.project, c["id"])
print("deshacer arrastre:", abs(c["pins"][0]["x"] - x0) < 0.01)

# pines libres
bt.free_comp = M.new_component("TP1")
bt.set_tool("free")
bt.add_free_pin(QPointF(100 * sx, 900 * sy))
bt.add_free_pin(QPointF(160 * sx, 900 * sy))
bt.finish_free()
tp = next(c for c in win.project["components"] if c["ref"] == "TP1")
print("pines libres:", [q["num"] for q in tp["pins"]], "herramienta:", bt.tool)
# nodo desde la tabla de propiedades
bt.select(u1["id"])
cb = bt.pins_table.cellWidget(4, 2)
cb.setCurrentText("VCC")
cb.activated.emit(0)
for _ in range(5):
    qa.processEvents()
u1 = M.find_component(win.project, u1["id"])
print("tabla: U1-5 →", next(q["net"] for q in u1["pins"] if q["num"] == "5"),
      "| widgets col 0:", sum(1 for r in range(bt.pins_table.rowCount()) if bt.pins_table.cellWidget(r, 0)))
# unir nodos
before = len(M.pins_by_net(win.project)["Nodo-3"]) + len(M.pins_by_net(win.project)["SALIDA"])
win.push_undo()
M.rename_net(win.project, "Nodo-3", "SALIDA")
print("unir Nodo-3 en SALIDA:", len(M.pins_by_net(win.project)["SALIDA"]) == before,
      "Nodo-3 existe:", "Nodo-3" in win.project["nets"])
win.undo()
print("deshacer unión:", "Nodo-3" in win.project["nets"])
dlg = AddComponentDialog(bt, win.project, win.px_per_mm(), "TH")
dlg.kind.setCurrentIndex([k[0] for k in M.KINDS].index("Circuito integrado (4 lados)"))
dlg.show()
qa.processEvents()
dlg.grab().save(os.path.join(OUT, "7_dialogo.png"))
dlg.close()

bt.select(win.project["components"][0]["id"])
bt.set_highlight("GND")
bt.a_names.setChecked(True)
bt.toggle_names()
bt.view.fit(bt.board_rect())
shot("3_superior.png")
bt.set_view("bottom")
bt.view.fit(bt.board_rect())
shot("4_inferior.png")
bt.set_view("both")
bt.set_highlight(None)
bt.view.fit(bt.board_rect())
shot("5_doble_faz.png")
bt.set_view("top")

win.tabs.setCurrentWidget(win.netlist_tab)
shot("6_netlist.png")
for key, label, ext, fn in M.FORMATS:
    txt = fn(win.project)
    open(os.path.join(OUT, f"netlist_{key}.{ext}"), "w", encoding="utf-8").write(txt)
print("avisos:", M.check(win.project))

path = os.path.join(OUT, "prueba.rpcb")
win.write(path)
n = len(win.project["components"])
win.dirty = False
win.open_project(path)
wait()
print("reabrir:", len(win.project["components"]) == n, "imágenes:", sorted(win.blobs),
      "tamaño archivo:", os.path.getsize(path) // 1024, "KB")
print("excepciones:", "ninguna" if not errors else len(errors))
win.processor.pool.waitForDone(10000)
