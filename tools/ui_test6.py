"""Etapa 2: panel de capas (ver / ocultar por montaje, por tipo de componente y por elemento)."""
import json
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = sys.argv[1]
from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPalette  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

errors = []
sys.excepthook = lambda *a: (errors.append("".join(traceback.format_exception(*a))), print(errors[-1]))
from revpcb import app as A  # noqa: E402
from revpcb import model as M  # noqa: E402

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
res = []


def check(name, cond):
    res.append(bool(cond))
    print(("OK   " if cond else "FALLA") + " " + name)


def wait(n=0.3):
    t = time.time()
    while time.time() - t < n:
        qa.processEvents()
        time.sleep(0.02)


win.open_project(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ejemplo",
                              "ejemplo_doble_faz.rpcb"))
wait(1.2)
bt = win.board_tab
win.tabs.setCurrentWidget(bt)
bt.set_view("both")
wait(0.5)
bt.fit_all()
wait(0.3)
p = win.project
print("componentes:", [(c["ref"], c["side"], bt.kind_of(c)) for c in p["components"]])
bt.left_tabs.setCurrentIndex(1)
wait(0.2)
tr = bt.layer_tree


def find_item(kind, key):
    for i in range(tr.topLevelItemCount()):
        g = tr.topLevelItem(i)
        for j in range(g.childCount()):
            it = g.child(j)
            if it.data(0, Qt.UserRole) == (kind, key):
                return it
    return None


def edges():
    return sum(len(it.edges) for it in bt.ratsnest if hasattr(it, "edges"))


e0 = edges()
vis0 = sum(1 for it in bt.items.values() if it.isVisible())
th = next(c for c in p["components"] if c["side"] == "TH")
it_th = bt.items[th["id"]]
center = it_th.mapRectToScene(it_th.rect).center()
vpos = bt.view.mapFromScene(center)
pin, comp = bt.view.hit(QPointF(vpos))
check(f"antes: el TH {th['ref']} se puede tocar", comp is not None or pin is not None)
# destildar «Pasantes (TH)» en la lista
find_item("layer", "TH").setCheckState(0, Qt.Unchecked)
wait(0.2)
n_th = sum(1 for c in p["components"] if c["side"] == "TH")
vis1 = sum(1 for it in bt.items.values() if it.isVisible())
check(f"ocultar TH: visibles {vis0} → {vis1} (hay {n_th} TH)", vis1 == vis0 - n_th)
pin, comp = bt.view.hit(QPointF(bt.view.mapFromScene(center)))
check("lo oculto no se puede tocar con el mouse", comp is None and pin is None)
check(f"sus conexiones tampoco se dibujan ({e0} → {edges()} tramos)", edges() < e0)
check("queda guardado en el proyecto", p["layers"].get("TH") is False)
find_item("layer", "TH").setCheckState(0, Qt.Checked)
wait(0.2)
check("volver a mostrar TH", sum(1 for it in bt.items.values() if it.isVisible()) == vis0 and edges() == e0)
# tipos: solo uno
kinds = sorted({bt.kind_of(c) for c in p["components"]})
k0 = kinds[0]
bt.on_layer_double(find_item("kind", k0))
wait(0.2)
shown = sorted({bt.kind_of(it.comp) for it in bt.items.values() if it.isVisible()})
check(f"doble clic en «{k0}» deja solo ese tipo (visibles: {shown})", shown == [k0])
win.tabs.setCurrentWidget(bt)
wait(0.1)
win.grab().save(os.path.join(OUT, "c1_capas_solo_tipo.png"))
# grupo «Tipos de componente»: tildar todo
g = next(tr.topLevelItem(i) for i in range(tr.topLevelItemCount())
         if tr.topLevelItem(i).data(0, Qt.UserRole) == ("kinds", None))
g.setCheckState(0, Qt.Checked)
wait(0.2)
check("tildar el grupo de tipos muestra todos", sum(1 for it in bt.items.values() if it.isVisible()) == vis0)
# elementos: pines, referencias, contornos, nodos, conexiones, quiebres, fotos
find_item("layer", "pins").setCheckState(0, Qt.Unchecked)
wait(0.1)
check("ocultar pines", all(not pi.isVisible() for it in bt.items.values() for pi in it.pins))
find_item("layer", "refs").setCheckState(0, Qt.Unchecked)
wait(0.1)
check("ocultar referencias", all(not it.label.isVisible() for it in bt.items.values()))
find_item("layer", "rats").setCheckState(0, Qt.Unchecked)
wait(0.1)
check("ocultar conexiones (y el botón de la barra se destilda)", edges() == 0 and not bt.a_rats.isChecked())
bt.a_rats.trigger()
wait(0.1)
check("el botón «Conexiones» de la barra también actualiza la capa",
      edges() == e0 and find_item("layer", "rats").checkState(0) == Qt.Checked)
find_item("layer", "img_top").setCheckState(0, Qt.Unchecked)
find_item("layer", "img_bot").setCheckState(0, Qt.Unchecked)
wait(0.2)
win.grab().save(os.path.join(OUT, "c2_capas_sin_fotos.png"))
check("fotos ocultas guardadas", p["layers"]["img_top"] is False and p["layers"]["img_bot"] is False)
# guardar y volver a abrir
path = os.path.join(OUT, "capas.rpcb")
win.write(path)
import zipfile  # noqa: E402
sp = json.loads(zipfile.ZipFile(path).read("project.json"))
check("las capas se guardan en el archivo", sp.get("layers", {}).get("pins") is False)
bt.show_all_layers()
wait(0.2)
check("«Mostrar todo»", all(it.isVisible() and it.label.isVisible() for it in bt.items.values()) and
      all(pi.isVisible() for it in bt.items.values() for pi in it.pins))
# deshacer no toca las capas (no son una edición), pero no rompe
win.tabs.setCurrentWidget(bt)
wait(0.2)
win.grab().save(os.path.join(OUT, "c3_capas.png"))
print("excepciones:", "ninguna" if not errors else len(errors))
print("RESULTADO:", sum(res), "/", len(res))
