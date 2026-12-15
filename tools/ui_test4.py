"""Prueba de la pestaña 4 (esquemático) con mouse y teclado reales."""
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
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

errors = []
sys.excepthook = lambda *a: (errors.append("".join(traceback.format_exception(*a))), print(errors[-1]))
from revpcb import app as A  # noqa: E402
from revpcb import kicad as K  # noqa: E402
from revpcb import model as M  # noqa: E402
from revpcb import schematic as S  # noqa: E402
from revpcb import sch_tab as T  # noqa: E402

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


def shot(name):
    wait(0.2)
    win.grab().save(os.path.join(OUT, name))


win.open_project(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ejemplo",
                              "ejemplo_doble_faz.rpcb"))
wait(1.5)
st = win.schematic_tab
win.tabs.setCurrentWidget(st)
wait(0.6)
p = win.project
a = st.analysis
print("al abrir: ubicados", len(p["schematic"]["placed"]), "de", len(p["components"]), "| violetas", a.pending,
      "| errores", len(a.errors), "| bibliotecas:", K.LIBS.describe()[:60])
shot("e1_inicial.png")
V = st.view


def vp(x, y):
    return V.mapFromScene(QPointF(x, y))


# ---- cablear con el mouse: clic en un pin, clic en el otro
st.view.set_zoom(6)
done = 0
for net, pa, pb in list(a.rats):
    trial = json.loads(json.dumps(p))
    trial["schematic"]["wires"] += T.S_route((pa.x, pa.y), (pb.x, pb.y), abs(pa.ox) >= abs(pa.oy))
    S.clean(trial, st.resolver)
    if S.analyze(trial, st.resolver).errors:
        continue
    V.centerOn(QPointF((pa.x + pb.x) / 2, (pa.y + pb.y) / 2))
    wait(0.05)
    before = st.analysis.pending
    QTest.mouseClick(V.viewport(), Qt.LeftButton, Qt.NoModifier, vp(pa.x, pa.y))
    QTest.mouseMove(V.viewport(), vp(pb.x, pb.y))
    QTest.mouseClick(V.viewport(), Qt.LeftButton, Qt.NoModifier, vp(pb.x, pb.y))
    wait(0.05)
    print(f"cable {pa.label()} → {pb.label()} ({net}): violetas {before} → {st.analysis.pending}")
    done += 1
    if done == 2:
        break
# ---- etiqueta con la herramienta L sobre un pin
a = st.analysis
pr = next(q for net, q, _ in a.rats if not S.power_symbol(net))
st.set_tool("label")
V.centerOn(QPointF(pr.x, pr.y))
wait(0.05)
n0 = len(p["schematic"]["labels"])
QTest.mouseClick(V.viewport(), Qt.LeftButton, Qt.NoModifier, vp(pr.x, pr.y))
lb = p["schematic"]["labels"][-1] if len(p["schematic"]["labels"]) > n0 else None
print("etiqueta en", pr.label(), "→", lb and (lb["net"], lb["kind"]))
other = next(q for q in st.analysis.pins if q.net == pr.net and q.key != pr.key)
V.centerOn(QPointF(other.x, other.y))
wait(0.05)
QTest.mouseClick(V.viewport(), Qt.LeftButton, Qt.NoModifier, vp(other.x, other.y))
print("segunda etiqueta: violetas de", pr.net, "=", sum(1 for n, _, _ in st.analysis.rats if n == pr.net))
st.set_tool("select")
# ---- alimentaciones automáticas
st.auto_power()
wait(0.1)
print("alimentaciones: violetas", st.analysis.pending, "| errores", len(st.analysis.errors))
# ---- arrastrar un símbolo: los cables pegados lo acompañan
r1 = next(c for c in p["components"] if c["ref"] == "R1")
pl = p["schematic"]["placed"][r1["id"]]["1"]
pins_before = [(q.x, q.y) for q in st.analysis.pins if q.comp is r1]
attached = [w for w in p["schematic"]["wires"] if any(S.key(w[0], w[1]) == S.key(*xy) or S.key(w[2], w[3]) == S.key(*xy)
                                                      for xy in pins_before)]
x0 = pl["x"]
V.centerOn(QPointF(pl["x"], pl["y"]))
wait(0.05)
c0 = vp(pl["x"], pl["y"])
QTest.mousePress(V.viewport(), Qt.LeftButton, Qt.NoModifier, c0)
for i in range(1, 6):
    QTest.mouseMove(V.viewport(), c0 + QPoint(0, 6 * i))
QTest.mouseRelease(V.viewport(), Qt.LeftButton, Qt.NoModifier, c0 + QPoint(0, 30))
wait(0.05)
pl = p["schematic"]["placed"][r1["id"]]["1"]
a = st.analysis
print("arrastre R1: y", round(pl["y"] - 0, 2), "| cables pegados", len(attached), "| violetas", a.pending,
      "| errores", len(a.errors))
# ---- girar y espejar con teclas
st.selection = {("sym", r1["id"], 1)}
V.setFocus()
QTest.keyClick(V.viewport(), Qt.Key_R)
QTest.keyClick(V.viewport(), Qt.Key_Y)
pl = p["schematic"]["placed"][r1["id"]]["1"]
print("R + Y:", pl["rot"], pl["mirror"])
win.undo()
win.undo()
pl = p = win.project
print("deshacer 2 veces:", win.project["schematic"]["placed"][r1["id"]]["1"]["rot"],
      repr(win.project["schematic"]["placed"][r1["id"]]["1"]["mirror"]))
p = win.project
# ---- cambiar el símbolo de U1 por un LM358 de KiCad (3 unidades)
u1 = next(c for c in p["components"] if c["ref"] == "U1")
orig_map = QMessageBox  # noqa
T.PinMapDialog.exec = lambda self: 0     # que no se abra la ventana en la prueba
st.set_symbol(u1, "Amplifier_Operational:LM358")
u1 = next(c for c in win.project["components"] if c["ref"] == "U1")
sym = st.resolver(u1)
miss, unused = S.comp_status(u1, sym)
print("U1 → LM358: unidades ubicadas", sorted(win.project["schematic"]["placed"][u1["id"]]),
      "| pines sin asignar", [s.num for s in miss], "| sobran", [q["num"] for q in unused])
# ---- diálogo de pines con un transistor
d = T.PinMapDialog(st, u1, sym)
d.by_number()
print("diálogo de pines (por número):", list(d.pinmap().items())[:4])
q = M.new_component("Q1")
q["pins"] = [M.new_pin(n, 100 + 20 * i, 100) for i, n in enumerate("123")]
q["symbol"] = "Device:Q_NPN"
qs = K.LIBS.symbol("Device:Q_NPN")
d = T.PinMapDialog(st, q, qs)
print("orden por defecto (C-B-E):", {k: [x["num"] for x in q["pins"] if x["id"] == v][0]
                                     for k, v in d.pinmap().items()})
d.order.setCurrentIndex(d.order.findText("1-2-3  =  E-B-C"))
print("orden E-B-C:", {k: [x["num"] for x in q["pins"] if x["id"] == v][0] for k, v in d.pinmap().items()})
# ---- buscador de símbolos
T.SymbolDialog.exec = lambda self: 0
sd = T.SymbolDialog(st, u1, "Amplifier_Operational:LM358")
sd.search.setText("pic16f877a")
sd.do_search()
print("buscador 'pic16f877a':", sd.list.count(), "resultados, primero:", sd.list.item(0).data(Qt.UserRole))
st.fit()
shot("e2_cableado.png")
# zoom a una zona
V.set_zoom(9)
V.centerOn(QPointF(110, 40))
shot("e3_zoom.png")
# ---- exportar
d = os.path.join(OUT, "kicad_ui")
os.makedirs(d, exist_ok=True)
for f in os.listdir(d):
    os.remove(os.path.join(d, f))
files = S.export_kicad_files(win.project, st.resolver, os.path.join(d, "ui.kicad_sch"))
for kind in ("pdf", "png", "svg"):
    st.export_image_to(os.path.join(OUT, f"esquema.{kind}"), kind)
    print(kind, os.path.getsize(os.path.join(OUT, f"esquema.{kind}")) // 1024, "KB")
from kicad_cli import CLI, cmd  # noqa: E402  (None si KiCad no está instalado)
if CLI is None:
    print("kicad-cli no encontrado: se saltea la lectura con KiCad")
r = None if CLI is None else subprocess.run(cmd(CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", os.path.join(d, "ui.net"),
                    os.path.join(d, "ui.kicad_sch")), capture_output=True, text=True)
if r is not None:
    print("kicad-cli lee el archivo:", r.returncode == 0, r.stderr.strip()[:200])
r = None if CLI is None else subprocess.run(cmd(CLI, "sch", "export", "pdf", "-o", os.path.join(OUT, "kicad_render.pdf"),
                    os.path.join(d, "ui.kicad_sch")), capture_output=True, text=True)
if r is not None:
    print("kicad-cli PDF:", r.returncode == 0)
win.save_as_path = None
print("excepciones:", "ninguna" if not errors else len(errors))
