"""Módulo 4 — Editor de esquemático con símbolos de KiCad y referencias violetas de las conexiones de la placa.

Manejo parecido a KiCad: rueda = zoom donde está el mouse · botón del medio o derecho arrastrando = mover la vista ·
Ctrl/Shift + rueda = desplazar · clic = seleccionar (Shift agrega, Ctrl invierte) · arrastrar en vacío = recuadro
(hacia la derecha: lo que entra completo; hacia la izquierda: lo que toca) · arrastrar lo seleccionado = mover ·
M = mover siguiendo al mouse · R gira · X / Y espejan · Ctrl+C / X / V / D · Supr borra · F o Inicio = ver todo.
"""
import copy
import json
import math
import os

from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSize, QSizeF, Qt, QTimer
from PySide6.QtGui import (QAction, QActionGroup, QColor, QImage, QKeySequence, QPageLayout, QPageSize, QPainter,
                           QPainterPath, QPdfWriter, QPen, QTransform)
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QGraphicsItem, QGraphicsScene, QGroupBox, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QPushButton, QSplitter, QToolBar, QToolButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from . import kicad as K
from . import model as M
from . import schematic as S
from .sch_dialogs import PinMapDialog, SymbolDialog
from .sch_draw import C, draw_text, paint_symbol, pen
from .views import ZoomView

WORLD = QRectF(-600, -600, 2400, 1800)      # mm: espacio fijo para que el zoom no salte al centro


def qt_transform(pl):
    e1, e2 = S.tv(pl, 1, 0), S.tv(pl, 0, 1)
    return QTransform(e1[0], e1[1], e2[0], e2[1], 0, 0)


def wkey(w):
    return tuple(round(float(v), 4) for v in w)


def seg_in_rect(w, r):
    """¿El tramo toca el rectángulo? (Liang-Barsky)"""
    x1, y1, x2, y2 = w
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - r.left()), (dx, r.right() - x1), (-dy, y1 - r.top()), (dy, r.bottom() - y1)):
        if abs(p) < 1e-12:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


# ===================================================================== ítems

class _Shaped(QGraphicsItem):
    def boundingRect(self):
        return self.br

    def shape(self):
        p = QPainterPath()
        p.addRect(self.body)
        return p

    def draw_sel(self, p):
        q = QPen(QColor(C["sel"]), 1.6, Qt.DashLine)
        q.setCosmetic(True)
        p.setPen(q)
        p.setBrush(QColor(42, 127, 255, 28))
        p.drawRect(self.body)


class SymItem(_Shaped):
    def __init__(self, tab, comp, unit, sym, pl):
        super().__init__()
        self.tab, self.comp, self.unit, self.sym, self.pl = tab, comp, unit, sym, pl
        self.sel_key = ("sym", comp["id"], unit)
        self.setPos(pl["x"], pl["y"])
        self.setTransform(qt_transform(pl))
        self.setZValue(10)
        b = sym.bbox(unit)
        xs, ys = [b[0], b[2]], [b[1], b[3]]
        for f in sym.fields.values():
            xs.append(f.x)
            ys.append(f.y)
        self.body = QRectF(QPointF(b[0], b[1]), QPointF(b[2], b[3])).adjusted(-0.6, -0.6, 0.6, 0.6)
        self.br = QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys))).adjusted(-14, -4, 14, 4)

    def paint(self, p, option, widget=None):
        t = self.tab
        paint_symbol(p, self.sym, self.unit, show_fields=False)
        pl = dict(self.pl, x=self.pos().x(), y=self.pos().y())     # sigue al símbolo mientras se arrastra
        for which, (x, y, h) in S.field_positions(self.sym, self.unit, pl).items():
            txt = S.field_text(self.comp, self.sym, which, self.unit)
            f = self.sym.fields.get(which)
            lp = self.mapFromScene(QPointF(x, y))
            draw_text(p, txt, lp.x(), lp.y(), f.size if f else 1.27, C["ref"] if which == "Reference" else C["field"],
                      h, "center")
        if t.is_sel(self.sel_key) and not t.exporting:
            self.draw_sel(p)


class PowerItem(_Shaped):
    def __init__(self, tab, lb, sym):
        super().__init__()
        self.tab, self.lb, self.sym = tab, lb, sym
        self.sel_key = ("label", lb["id"])
        self.setPos(lb["x"], lb["y"])
        self.setTransform(qt_transform(lb))
        self.setZValue(11)
        b = sym.bbox(1)
        self.body = QRectF(QPointF(b[0], b[1]), QPointF(b[2], b[3])).adjusted(-0.8, -0.8, 0.8, 0.8)
        self.br = self.body.adjusted(-10, -4, 10, 4)

    def paint(self, p, option, widget=None):
        paint_symbol(p, self.sym, 1, "", self.lb["net"])
        if self.tab.is_sel(self.sel_key) and not self.tab.exporting:
            self.draw_sel(p)


class NetLabelItem(_Shaped):
    def __init__(self, tab, lb):
        super().__init__()
        self.tab, self.lb = tab, lb
        self.sel_key = ("label", lb["id"])
        self.setPos(lb["x"], lb["y"])
        self.setZValue(11)
        w = max(2.0, len(lb["net"]) * 1.0 + 0.6)
        r = int(lb.get("rot", 0)) % 360
        self.body = {0: QRectF(0, -1.9, w, 1.9), 180: QRectF(-w, -1.9, w, 1.9),
                     90: QRectF(-1.9, -w, 1.9, w), 270: QRectF(-1.9, 0, 1.9, w)}[r].adjusted(-0.4, -0.4, 0.4, 0.4)
        self.br = self.body.adjusted(-2, -2, 2, 2)

    def paint(self, p, option, widget=None):
        r = int(self.lb.get("rot", 0)) % 360
        h = "start" if r in (0, 90) else "end"
        draw_text(p, self.lb["net"], 0.25 if r == 0 else (-0.25 if r == 180 else 0),
                  -0.25 if r == 90 else (0.25 if r == 270 else 0), 1.27, C["label"], h, "above", r in (90, 270),
                  min_px=2.5)
        p.setPen(pen(C["label"], 0.12, p))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(-0.3, -0.3, 0.6, 0.6))
        if self.tab.is_sel(self.sel_key) and not self.tab.exporting:
            self.draw_sel(p)


class Overlay(QGraphicsItem):
    """Cables, uniones, referencias violetas, avisos, recuadro de selección y el cable que se está dibujando."""

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.setZValue(20)

    def boundingRect(self):
        return WORLD

    def paint(self, p, option, widget=None):
        t = self.tab
        a = t.analysis
        if a is None:
            return
        sch = t.project["schematic"]
        mv = t.moving_keys()
        dx, dy = t.drag["delta"] if t.drag else (0, 0)

        def mp(x, y):
            return (x + dx, y + dy) if mv and S.key(x, y) in mv else (x, y)

        # cables
        for w in sch["wires"]:
            sel = t.is_sel(("wire", wkey(w))) and not t.exporting
            a1, a2 = mp(w[0], w[1]), mp(w[2], w[3])
            p.setPen(pen(C["sel"] if sel else C["wire"], 0.35 if sel else 0.2, p))
            p.drawLine(QPointF(*a1), QPointF(*a2))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C["junction"]))
        for x, y in a.junctions:
            p.drawEllipse(QPointF(*mp(x, y)), 0.46, 0.46)
        # pines sin conexión en la placa (X azul, como en KiCad)
        if not t.drag:
            p.setPen(pen(C["nc"], 0.16, p))
            for pr in a.nc_pins:
                d = 0.65
                p.drawLine(QPointF(pr.x - d, pr.y - d), QPointF(pr.x + d, pr.y + d))
                p.drawLine(QPointF(pr.x - d, pr.y + d), QPointF(pr.x + d, pr.y - d))
        if t.exporting:
            return
        if not t.drag:
            self.paint_hints(p, t, a)
        # cable en curso
        d = t.drawing
        if d:
            p.setPen(pen(C["wire"], 0.2, p))
            for s in d["segs"]:
                p.drawLine(QPointF(s[0], s[1]), QPointF(s[2], s[3]))
            q = QPen(QColor(C["wire"]), 1.4, Qt.DashLine)
            q.setCosmetic(True)
            p.setPen(q)
            for s in S_route(d["pts"][-1], t.cursor, d["hfirst"]):
                p.drawLine(QPointF(s[0], s[1]), QPointF(s[2], s[3]))
        if t.snap_mark:
            x, y, kind = t.snap_mark
            q = QPen(QColor(C["sel"]), 1.4)
            q.setCosmetic(True)
            p.setPen(q)
            p.setBrush(Qt.NoBrush)
            s = 6 / max(t.view.zoom, 1e-6)
            p.drawRect(QRectF(x - s / 2, y - s / 2, s, s))
        # recuadro de selección: azul (hacia la derecha, entra completo) / verde punteado (hacia la izquierda, toca)
        if t.box:
            p0, p1 = t.box
            window = p1.x() >= p0.x()
            q = QPen(QColor("#1E6FD9" if window else "#2E9D3A"), 1.2, Qt.SolidLine if window else Qt.DashLine)
            q.setCosmetic(True)
            p.setPen(q)
            p.setBrush(QColor(30, 111, 217, 30) if window else QColor(46, 157, 58, 30))
            p.drawRect(QRectF(p0, p1).normalized())

    def paint_hints(self, p, t, a):
        hov = t.hover_net
        if t.show_rats:
            for net, pa, pb in a.rats:
                hl = hov == net
                q = QPen(QColor(C["rats"]), 2.6 if hl else 1.3, Qt.DashLine)
                q.setCosmetic(True)
                p.setPen(q)
                p.drawLine(QPointF(pa.x, pa.y), QPointF(pb.x, pb.y))
        p.setBrush(Qt.NoBrush)
        p.setPen(pen(C["rats"], 0.16, p))
        for pr in a.open_pins:
            p.drawRect(QRectF(pr.x - 0.5, pr.y - 0.5, 1.0, 1.0))
        q = QPen(QColor(C["error"]), 2.2)
        q.setCosmetic(True)
        p.setPen(q)
        for pr in a.pins:
            if pr.key in a.error_keys:
                p.drawEllipse(QPointF(pr.x, pr.y), 1.0, 1.0)
        if hov:
            q = QPen(QColor(C["rats"]), 2.0)
            q.setCosmetic(True)
            p.setPen(q)
            for pr in a.pins:
                if pr.net == hov:
                    p.drawEllipse(QPointF(pr.x, pr.y), 0.9, 0.9)
        if t.show_hints:
            for pr in a.pins:
                if not pr.net:
                    continue
                ox, oy = pr.ox, pr.oy
                horiz = abs(ox) >= abs(oy)
                h = "start" if (ox > 0 if horiz else oy < 0) else "end"
                draw_text(p, pr.net, pr.x + ox * 0.5, pr.y + oy * 0.5, 0.95, C["hint"], h, "below", not horiz,
                          min_px=6)


def S_route(a, b, hfirst):
    """Tramo en L de a hacia b (primero horizontal o primero vertical)."""
    (x1, y1), (x2, y2) = a, b
    c = (x2, y1) if hfirst else (x1, y2)
    out = []
    for p, q in ((a, c), (c, b)):
        if abs(p[0] - q[0]) + abs(p[1] - q[1]) > 1e-6:
            out.append([round(p[0], 4), round(p[1], 4), round(q[0], 4), round(q[1], 4)])
    return out


# ===================================================================== vista

class SchView(ZoomView):
    def __init__(self, tab):
        super().__init__(QGraphicsScene())
        self.tab = tab
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setBackgroundBrush(QColor(C["paper"]))
        self.scene().setSceneRect(WORLD)
        self.zoom = 4.0
        self._rpress = None
        self.apply_transform()

    def drawBackground(self, p, rect):
        p.fillRect(rect, QColor(C["paper"]))
        g = 2.54
        if self.zoom * g < 7:
            g = 12.7 if self.zoom * 12.7 >= 7 else 0
        if not g:
            return
        x0, y0 = math.floor(rect.left() / g) * g, math.floor(rect.top() / g) * g
        nx, ny = int(rect.width() / g) + 2, int(rect.height() / g) + 2
        if nx * ny > 60000:
            return
        q = QPen(QColor(C["grid"]), 1.6)
        q.setCosmetic(True)
        p.setPen(q)
        p.drawPoints([QPointF(x0 + i * g, y0 + j * g) for i in range(nx) for j in range(ny)])

    def wheelEvent(self, e):
        m = e.modifiers()
        d = e.angleDelta().y() or e.angleDelta().x()
        if m & Qt.ControlModifier:          # como KiCad: Ctrl + rueda = izquierda / derecha
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d)
            return
        if m & Qt.ShiftModifier:            # Shift + rueda = arriba / abajo
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d)
            return
        super().wheelEvent(e)               # zoom donde está el mouse
        self.tab.update_coords()

    def zoom_step(self, f):
        """Zoom con teclado, centrado en el mouse si está sobre la vista."""
        pos = self.viewport().mapFromGlobal(self.cursor().pos())
        if not self.viewport().rect().contains(pos):
            pos = self.viewport().rect().center()
        self.zoom_at(pos, self.zoom * f)

    def mousePressEvent(self, e):
        if e.button() == Qt.MiddleButton:
            self.start_pan(e)
            return
        if e.button() == Qt.RightButton:
            self._rpress = e.position()      # si se arrastra, mueve la vista; si no, menú
            return
        self.tab.on_press(e, self.mapToScene(e.position().toPoint()))

    def mouseMoveEvent(self, e):
        if self._rpress is not None and self._pan is None and \
                (e.position() - self._rpress).manhattanLength() > 5:
            self._pan = self._rpress
            self.viewport().setCursor(Qt.ClosedHandCursor)
        if self._pan is not None:
            super().mouseMoveEvent(e)
            return
        self.tab.on_move(e, self.mapToScene(e.position().toPoint()))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.RightButton:
            was_pan = self._pan is not None
            self._rpress = None
            if was_pan:
                super().mouseReleaseEvent(e)
                self.tab.restore_cursor()
            else:
                self.tab.on_right_click(self.mapToScene(e.position().toPoint()), e.globalPosition().toPoint())
            return
        if self._pan is not None:
            super().mouseReleaseEvent(e)
            self.tab.restore_cursor()
            return
        self.tab.on_release(e, self.mapToScene(e.position().toPoint()))

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.tab.on_double(e, self.mapToScene(e.position().toPoint()))

    def keyPressEvent(self, e):
        if not self.tab.on_key(e):
            super().keyPressEvent(e)


# ===================================================================== pestaña

class SchematicTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.resolver = S.Resolver()
        self.analysis = None
        self.tool = "select"
        self.drawing = None
        self.cursor = (0.0, 0.0)
        self.snap_mark = None
        self.selection = set()
        self.press = None
        self.drag = None
        self.box = None
        self.clip = None
        self.hover_net = None
        self.show_rats = True
        self.show_hints = True
        self.exporting = False
        self.dirty = True
        self.libs_ready = False
        self._building = False
        self.sym_items, self.label_items = {}, {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        tb = QToolBar()
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        lay.addWidget(tb)

        def act(text, slot, key=None, tip=None, checkable=False, add=True):
            a = QAction(text, self)
            a.setCheckable(checkable)
            a.triggered.connect(slot)
            if key:
                a.setShortcuts([QKeySequence(k) for k in (key if isinstance(key, (list, tuple)) else [key])])
                a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
                self.addAction(a)
            if tip:
                k0 = key[0] if isinstance(key, (list, tuple)) else key
                a.setToolTip(f"{tip} ({k0})" if key else tip)
            return a

        g = QActionGroup(self)
        self.a_tools = {}
        for tool, txt, key, tip in (
                ("select", "Seleccionar", "S", "Seleccionar y mover; clic en la punta de un pin = empezar un cable"),
                ("wire", "Cable", "W", "Clic en un pin y clic en otro (o en un cable). Espacio cambia la forma de la L"),
                ("label", "Etiqueta de nodo", "L", "Clic en un pin o un cable: pone la etiqueta (o el símbolo de "
                                                  "alimentación) de su nodo")):
            a = act(txt, lambda _=False, t=tool: self.set_tool(t), key, tip, True)
            g.addAction(a)
            tb.addAction(a)
            self.a_tools[tool] = a
        self.a_tools["select"].setChecked(True)
        tb.addSeparator()
        tb.addAction(act("Girar", lambda: self.transform_sel("rot"), "R", "Girar 90° lo seleccionado"))
        tb.addAction(act("Espejar ↔", lambda: self.transform_sel("my"), "Y", "Espejar horizontalmente"))
        tb.addAction(act("Espejar ↕", lambda: self.transform_sel("mx"), "X", "Espejar verticalmente"))
        tb.addAction(act("Mover", self.start_follow, "M", "Lo seleccionado sigue al mouse hasta el próximo clic"))
        tb.addSeparator()
        tb.addAction(act("Alimentaciones automáticas", self.auto_power, "P",
                         "Pone GND, VCC, 5V… en todos los pines de esos nodos que todavía no estén conectados"))
        tb.addAction(act("Ubicar pendientes", self.place_pending, None,
                         "Agrega al esquemático los componentes que todavía no están"))
        tb.addSeparator()
        self.a_rats = act("Referencias violetas", self.toggle_rats, "V",
                          "Líneas violetas: lo que falta conectar según la placa", True)
        self.a_rats.setChecked(True)
        self.a_hints = act("Nodos en pines", self.toggle_hints, "N", "Nombre del nodo de la placa en cada pin", True)
        self.a_hints.setChecked(True)
        tb.addAction(self.a_rats)
        tb.addAction(self.a_hints)
        tb.addAction(act("Ajustar", self.fit, ["F", "Home"], "Ver todo el esquemático"))
        tb.addSeparator()
        exp = QToolButton()
        exp.setText("Exportar ▾")
        exp.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(exp)
        m.addAction("Proyecto de KiCad (.kicad_sch)…", self.export_kicad)
        m.addSeparator()
        m.addAction("PDF…", lambda: self.export_image("pdf"))
        m.addAction("Imagen PNG…", lambda: self.export_image("png"))
        m.addAction("SVG…", lambda: self.export_image("svg"))
        exp.setMenu(m)
        tb.addWidget(exp)
        # atajos sin botón (como en KiCad)
        act("Copiar", self.copy_sel, "Ctrl+C")
        act("Cortar", self.cut_sel, "Ctrl+X")
        act("Pegar", self.paste, "Ctrl+V")
        act("Duplicar", self.duplicate, "Ctrl+D")
        act("Seleccionar todo", self.select_all, "Ctrl+A")
        act("Acercar", lambda: self.view.zoom_step(1.35), ["F1", "Ctrl++", "Ctrl+="])
        act("Alejar", lambda: self.view.zoom_step(1 / 1.35), ["F2", "Ctrl+-"])

        split = QSplitter(Qt.Horizontal)
        lay.addWidget(split, 1)
        # izquierda: componentes
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Componente", "Símbolo", "Estado"])
        self.tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.itemClicked.connect(self.on_tree)
        self.tree.itemDoubleClicked.connect(self.on_tree_double)
        ll.addWidget(self.tree, 1)
        for row in ((("Ubicar", self.place_selected), ("Quitar", self.unplace_selected)),
                    (("Cambiar símbolo…", self.change_symbol), ("Asignar pines…", self.map_pins)),
                    (("Bloque genérico", self.make_generic), ("Símbolo automático", self.auto_symbol))):
            hl = QHBoxLayout()
            for txt, slot in row:
                b = QPushButton(txt)
                b.clicked.connect(slot)
                hl.addWidget(b)
            ll.addLayout(hl)
        split.addWidget(left)
        # centro
        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("background:#2a2d33; color:#ddd; padding:5px; border-radius:3px")
        top.addWidget(self.hint, 1)
        self.coords = QLabel("X    0.00  Y    0.00 mm\nzoom   4.0")
        self.coords.setFixedWidth(200)      # tamaño fijo: si cambiara al escribir, movería la vista
        self.coords.setStyleSheet("background:#2a2d33; color:#aaa; padding:5px; border-radius:3px;"
                                  "font-family:Consolas,'DejaVu Sans Mono',Menlo,monospace")
        top.addWidget(self.coords)
        cl.addLayout(top)
        self.view = SchView(self)
        self.scene = self.view.scene()
        cl.addWidget(self.view, 1)
        split.addWidget(center)
        # derecha: verificación y bibliotecas
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        gb = QGroupBox("Verificación contra la placa")
        gbl = QVBoxLayout(gb)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        gbl.addWidget(self.summary)
        self.checks = QListWidget()
        self.checks.itemDoubleClicked.connect(self.on_check)
        gbl.addWidget(self.checks, 1)
        rl.addWidget(gb, 1)
        lb = QGroupBox("Bibliotecas de símbolos (KiCad)")
        lbl = QVBoxLayout(lb)
        self.lib_info = QLabel()
        self.lib_info.setWordWrap(True)
        self.lib_info.setStyleSheet("color:#999")
        lbl.addWidget(self.lib_info)
        b = QPushButton("Agregar carpeta de bibliotecas…")
        b.clicked.connect(self.add_lib_dir)
        lbl.addWidget(b)
        rl.addWidget(lb)
        split.addWidget(right)
        split.setSizes([300, 1000, 330])
        split.setStretchFactor(1, 1)
        self.update_hint()

    @property
    def project(self):
        return self.app.project

    # ------------------------------------------------------------ bibliotecas
    def ensure_libs(self):
        if not self.libs_ready:
            dirs = self.app.settings.value("kicad_dirs", []) or []
            if isinstance(dirs, str):
                dirs = [dirs]
            K.LIBS.configure(dirs)
            self.libs_ready = True
            self.lib_info.setText(K.LIBS.describe())

    def add_lib_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Carpeta con bibliotecas de símbolos (.kicad_sym)")
        if not d:
            return
        dirs = self.app.settings.value("kicad_dirs", []) or []
        if isinstance(dirs, str):
            dirs = [dirs]
        if d not in dirs:
            dirs.insert(0, d)
        self.app.settings.setValue("kicad_dirs", dirs)
        self.libs_ready = False
        self.resolver = S.Resolver()
        self.ensure_libs()
        self.rebuild()

    # ------------------------------------------------------------ refresco
    def on_show(self):
        self.ensure_libs()
        first = not self.project["schematic"]["placed"] and self.project["components"]
        if first:
            before = json.dumps(self.project)
            S.auto_place(self.project, self.resolver)
            self.app.push_undo(before)
        self.rebuild()
        if first or not getattr(self, "_fitted", False):
            self._fitted = True
            QTimer.singleShot(0, self.fit)
        self.view.setFocus()

    def refresh(self):
        if self.isVisible():
            self.rebuild()
        else:
            self.dirty = True

    def rebuild(self):
        if self._building:
            return
        self._building = True
        try:
            self.ensure_libs()
            S.clean(self.project, self.resolver)
            self.analysis = S.analyze(self.project, self.resolver)
            self.validate_sel()
            self.scene.clear()
            self.sym_items = {}
            comps = {c["id"]: c for c in self.project["components"]}
            for cid, units in self.project["schematic"]["placed"].items():
                c = comps.get(cid)
                if not c:
                    continue
                sym = self.resolver(c)
                for u, pl in units.items():
                    it = SymItem(self, c, int(u), sym, pl)
                    self.scene.addItem(it)
                    self.sym_items[(cid, int(u))] = it
            self.label_items = {}
            for lb in self.project["schematic"]["labels"]:
                if lb.get("kind") == "power":
                    sym = K.LIBS.symbol(lb.get("symbol") or S.power_symbol(lb["net"]) or "power:VCC")
                    it = PowerItem(self, lb, sym) if sym else NetLabelItem(self, lb)
                else:
                    it = NetLabelItem(self, lb)
                self.scene.addItem(it)
                self.label_items[lb["id"]] = it
            self.overlay = Overlay(self)
            self.scene.addItem(self.overlay)
            self.refresh_tree()
            self.refresh_checks()
            self.dirty = False
        finally:
            self._building = False

    def validate_sel(self):
        sch = self.project["schematic"]
        wires = {wkey(w) for w in sch["wires"]}
        labels = {lb["id"] for lb in sch["labels"]}
        ok = set()
        for s in self.selection:
            if (s[0] == "sym" and str(s[2]) in sch["placed"].get(s[1], {})) or \
                    (s[0] == "wire" and s[1] in wires) or (s[0] == "label" and s[1] in labels):
                ok.add(s)
        self.selection = ok

    def is_sel(self, k):
        return k in self.selection

    def changed(self, before):
        self.app.push_undo(before)
        self.rebuild()

    def refresh_tree(self):
        cur = self.selected_comp()
        self.tree.blockSignals(True)
        self.tree.clear()
        placed = self.project["schematic"]["placed"]
        for c in M.sorted_components(self.project):
            sym, warn = self.resolver.get(c)
            miss, unused = S.comp_status(c, sym)
            lost = [q for q in unused if q["net"]]
            st = "✓" if c["id"] in placed else "sin ubicar"
            if warn:
                st = "⚠ símbolo no encontrado"
            elif miss or lost:
                st = f"⚠ {len(miss)} pines del símbolo sin asignar" if miss else f"⚠ {len(lost)} pines con nodo afuera"
            it = QTreeWidgetItem([c["ref"] + (f"  {c['value'] or c['name']}" if (c['value'] or c['name']) else ""),
                                  sym.lib_id.replace("RevPCB:", "bloque genérico · "), st])
            it.setData(0, Qt.UserRole, c["id"])
            it.setForeground(2, QColor("#FFB74D" if st.startswith("⚠") else
                                       ("#90A4AE" if st == "sin ubicar" else "#8BC34A")))
            self.tree.addTopLevelItem(it)
            if c["id"] == cur:
                it.setSelected(True)
                self.tree.setCurrentItem(it)
        self.tree.blockSignals(False)

    def refresh_checks(self):
        a = self.analysis
        self.checks.clear()
        nets = sorted({n for n, _, _ in a.rats})
        unplaced = [c for c in self.project["components"] if c["id"] not in self.project["schematic"]["placed"]
                    and not M.is_via(c)]
        bad = []
        for c in self.project["components"]:
            if M.is_via(c):            # las vías no van al esquemático
                continue
            sym, warn = self.resolver.get(c)
            miss, unused = S.comp_status(c, sym)
            lost = [q for q in unused if q["net"]]
            if warn or miss or lost:
                bad.append((c, warn, miss, lost))
        ok = not a.rats and not a.errors and not unplaced and not bad
        self.summary.setText(
            ("<b style='color:#8BC34A'>✓ El esquemático coincide con la placa.</b>" if ok else
             f"<b>{a.pending}</b> conexiones pendientes (líneas violetas) en <b>{len(nets)}</b> nodos · "
             f"<b style='color:#EF5350'>{len(a.errors)}</b> errores · {len(unplaced)} sin ubicar"))

        def add(txt, pos=None, color=None):
            it = QListWidgetItem(txt)
            it.setData(Qt.UserRole, pos)
            if color:
                it.setForeground(QColor(color))
            self.checks.addItem(it)

        for msg, pos in a.errors:
            add("✖ " + msg, pos, "#EF5350")
        for c, warn, miss, lost in bad:
            m = f"⚠ {c['ref']}: " + (warn or "")
            if miss:
                m += f" pines del símbolo sin pin de placa: {', '.join(sp.num for sp in miss[:8])}"
            if lost:
                m += f" pines con nodo que el símbolo no usa: {', '.join(q['num'] for q in lost[:8])}"
            add(m + " → «Asignar pines…»", ("comp", c["id"]), "#FFB74D")
        for net in nets:
            rs = [(pa, pb) for n, pa, pb in a.rats if n == net]
            add(f"⋯ {net}: faltan {len(rs)} — " + ", ".join(f"{pa.label()}↔{pb.label()}" for pa, pb in rs[:3]) +
                ("…" if len(rs) > 3 else ""), (rs[0][0].x, rs[0][0].y), "#CE93D8")
        for c in unplaced:
            add(f"○ {c['ref']} sin ubicar (doble clic para ubicarlo)", ("place", c["id"]), "#90A4AE")

    # ------------------------------------------------------------ herramientas
    def update_hint(self):
        t = {"select": "<b>Seleccionar</b>: clic elige (Shift agrega, Ctrl invierte) · arrastrar en vacío: recuadro "
                       "(→ lo que entra completo, ← lo que toca) · arrastrar lo elegido: mover · Ctrl+C/X/V/D · "
                       "R gira, X/Y espejan, M mueve, Supr borra · clic en la punta de un pin: cable.",
             "wire": "<b>Cable</b>: clic en un pin para empezar, clic para hacer quiebres, clic en otro pin o cable "
                     "para terminar (si termina en medio de un cable se pone un punto de unión) · Espacio: cambia la "
                     "L · Esc o doble clic: termina. Cruzar cables o pasar por encima de un pin NO los une.",
             "label": "<b>Etiqueta de nodo</b>: clic en la punta de un pin o en un cable. Si el nodo es GND, VCC, 5V… "
                      "pone el símbolo de alimentación; si no, una etiqueta con su nombre (las etiquetas con el mismo "
                      "nombre quedan unidas)."}[self.tool]
        self.hint.setText(t + "  <span style='color:#CE93D8'>Violeta</span>: lo que falta unir según la placa. "
                              "Rueda: zoom · botón del medio o derecho: mover la vista.")

    def set_tool(self, tool):
        if self.drawing:
            self.finish_wire()
        self.tool = tool
        self.a_tools[tool].setChecked(True)
        self.restore_cursor()
        self.update_hint()

    def restore_cursor(self):
        self.view.viewport().setCursor(Qt.CrossCursor if self.tool != "select" else Qt.ArrowCursor)

    def toggle_rats(self):
        self.show_rats = self.a_rats.isChecked()
        self.scene.update()

    def toggle_hints(self):
        self.show_hints = self.a_hints.isChecked()
        self.scene.update()

    def fit(self):
        b = S.placed_bounds(self.project, self.resolver)
        if b:
            self.view.fit(QRectF(b[0] - 10, b[1] - 10, b[2] - b[0] + 20, b[3] - b[1] + 20))

    def update_coords(self):
        x, y = self.cursor
        self.coords.setText(f"X {x:7.2f}  Y {y:7.2f} mm\nzoom {self.view.zoom:5.1f}")

    # ------------------------------------------------------------ búsqueda de cosas bajo el mouse
    def tol(self, px=7):
        return px / max(self.view.zoom, 1e-6)

    def pin_at(self, pos, px=7):
        best, bd = None, self.tol(px)
        for pr in (self.analysis.pins if self.analysis else []):
            d = math.hypot(pr.x - pos.x(), pr.y - pos.y())
            if d <= bd:
                best, bd = pr, d
        return best

    def snap(self, pos):
        """Punto donde engancha el cable: pin, extremo de cable, etiqueta, cable o la grilla."""
        tol = self.tol(8)
        best = None
        for pr in self.analysis.pins:
            d = math.hypot(pr.x - pos.x(), pr.y - pos.y())
            if d <= tol and (best is None or d < best[0]):
                best = (d, (pr.x, pr.y), "pin")
        for w in self.project["schematic"]["wires"]:
            for x, y in ((w[0], w[1]), (w[2], w[3])):
                d = math.hypot(x - pos.x(), y - pos.y())
                if d <= tol and (best is None or d < best[0]):
                    best = (d, (x, y), "wire_end")
        for lb in self.project["schematic"]["labels"]:
            d = math.hypot(lb["x"] - pos.x(), lb["y"] - pos.y())
            if d <= tol and (best is None or d < best[0]):
                best = (d, (lb["x"], lb["y"]), "label")
        if best:
            return best[1], best[2]
        tol = self.tol(4)      # sobre un cable: hay que apuntar bien para engancharse
        for w in self.project["schematic"]["wires"]:
            d, (cx, cy) = S.seg_dist(pos.x(), pos.y(), w)
            if d <= tol:
                if abs(w[0] - w[2]) < 1e-6:
                    pt = (w[0], S.snap(cy))
                elif abs(w[1] - w[3]) < 1e-6:
                    pt = (S.snap(cx), w[1])
                else:
                    pt = (round(cx, 4), round(cy, 4))
                if S.on_segment(pt[0], pt[1], w):
                    return pt, "wire"
        return (S.snap(pos.x()), S.snap(pos.y())), "grid"

    def wire_at(self, pos):
        tol = self.tol(5)
        for w in self.project["schematic"]["wires"]:
            if S.seg_dist(pos.x(), pos.y(), w)[0] <= tol:
                return w
        return None

    def item_at(self, pos):
        for it in self.scene.items(pos):
            if isinstance(it, (SymItem, PowerItem, NetLabelItem)):
                return it
        return None

    def hit(self, pos):
        it = self.item_at(pos)
        if it is not None:
            return it.sel_key
        w = self.wire_at(pos)
        return ("wire", wkey(w)) if w is not None else None

    # ------------------------------------------------------------ mouse
    def on_press(self, e, pos):
        self.view.setFocus()
        if e.button() != Qt.LeftButton:
            return
        if self.drag and self.drag.get("follow"):
            self.commit_drag()
            return
        if self.tool == "wire" or self.drawing:
            self.wire_click(pos)
            return
        if self.tool == "label":
            self.label_click(pos)
            return
        mods = e.modifiers()
        add, toggle = bool(mods & Qt.ShiftModifier), bool(mods & Qt.ControlModifier)
        h = self.hit(pos)
        pr = self.pin_at(pos, 6)
        if pr is not None and not (add or toggle) and (h is None or h[0] == "sym"):
            # clic justo en la punta de un pin: empieza un cable (si se arrastra, mueve el símbolo)
            self.press = {"pos": pos, "vpos": e.position(), "hit": h, "pin": pr, "mods": (add, toggle)}
            return
        if h is not None:
            if toggle:
                self.selection ^= {h}
            elif add:
                self.selection.add(h)
            elif h not in self.selection:
                self.selection = {h}
            if h[0] == "sym":
                self.select_tree(h[1])
        elif not (add or toggle):
            self.selection = set()
        self.press = {"pos": pos, "vpos": e.position(), "hit": h, "mods": (add, toggle)}
        self.scene.update()

    def on_move(self, e, pos):
        self.cursor = (pos.x(), pos.y())
        self.update_coords()
        pr0 = self.press
        if pr0:
            far = (e.position() - pr0["vpos"]).manhattanLength() > 4
            if pr0.get("pin") is not None and far:
                h = pr0["hit"]
                if h is not None:              # arrastre que empezó sobre un pin: mueve el símbolo
                    if h not in self.selection:
                        self.selection = {h}
                    self.start_drag(pr0["pos"])
                    self.press = None
                else:
                    self.press = None
            elif pr0["hit"] is None and far:
                self.box = (pr0["pos"], pos)
                self.scene.update()
                return
            elif pr0["hit"] is not None and far and pr0["hit"] in self.selection:
                self.start_drag(pr0["pos"])
                self.press = None
        if self.drag:
            d = pos - self.drag["start"]
            self.drag["delta"] = (S.snap(d.x()), S.snap(d.y()))
            for it, orig in self.drag["items"]:
                it.setPos(orig + QPointF(*self.drag["delta"]))
            self.scene.update()
            return
        if self.drawing or self.tool in ("wire", "label"):
            pt, kind = self.snap(pos)
            self.cursor = pt
            self.snap_mark = (pt[0], pt[1], kind) if kind != "grid" else None
            self.scene.update()
        elif self.snap_mark:
            self.snap_mark = None
            self.scene.update()
        pr = self.pin_at(pos, 6)
        net = pr.net if pr else None
        if net != self.hover_net:
            self.hover_net = net
            self.scene.update()
        if pr:
            n = sum(1 for nn, _, _ in self.analysis.rats if nn == pr.net)
            self.app.status(f"{pr.label()} · nodo de la placa: {pr.net or 'sin nodo'}" +
                            (f" · faltan {n} conexiones de ese nodo" if n else (" · completo" if pr.net else "")), 4000)

    def on_release(self, e, pos):
        pr0, self.press = self.press, None
        if self.drag and not self.drag.get("follow"):
            self.commit_drag()
            return
        if self.box:
            p0, p1 = self.box
            self.box = None
            self.select_box(p0, p1, *(pr0["mods"] if pr0 else (False, False)))
            return
        if pr0 and pr0.get("pin") is not None:
            pr = pr0["pin"]
            self.drawing = {"pts": [(pr.x, pr.y)], "segs": [], "hfirst": abs(pr.ox) >= abs(pr.oy), "temp": True,
                            "junctions": []}
            self.cursor = (pr.x, pr.y)
            self.scene.update()

    def on_double(self, e, pos):
        if self.drawing:
            self.finish_wire()
            return
        it = self.item_at(pos)
        if isinstance(it, SymItem):
            self.map_pins(it.comp)
        elif isinstance(it, (NetLabelItem, PowerItem)):
            self.rename_label(it.lb)

    def on_right_click(self, pos, gpos):
        if self.drawing:
            self.finish_wire()
            return
        if self.drag and self.drag.get("follow"):
            self.cancel_drag()
            return
        self.context_menu(pos, gpos)

    def on_key(self, e):
        k = e.key()
        if k == Qt.Key_Escape:
            if self.drag:
                self.cancel_drag()
            elif self.drawing:
                self.finish_wire()
            elif self.tool != "select":
                self.set_tool("select")
            else:
                self.selection = set()
                self.scene.update()
            return True
        if k == Qt.Key_Space and self.drawing:
            self.drawing["hfirst"] = not self.drawing["hfirst"]
            self.scene.update()
            return True
        if k in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_sel()
            return True
        if k in (Qt.Key_Return, Qt.Key_Enter) and self.drawing:
            self.finish_wire()
            return True
        return False

    # ------------------------------------------------------------ selección
    def select_box(self, p0, p1, add=False, toggle=False):
        r = QRectF(p0, p1).normalized()
        window = p1.x() >= p0.x()
        found = set()
        for it in list(self.sym_items.values()) + list(self.label_items.values()):
            rr = it.mapRectToScene(it.body)
            if (r.contains(rr) if window else r.intersects(rr)):
                found.add(it.sel_key)
        for w in self.project["schematic"]["wires"]:
            inside = r.contains(QPointF(w[0], w[1])) and r.contains(QPointF(w[2], w[3]))
            if inside or (not window and seg_in_rect(w, r)):
                found.add(("wire", wkey(w)))
        if toggle:
            self.selection ^= found
        elif add:
            self.selection |= found
        else:
            self.selection = found
        self.app.status(f"Seleccionados: {len(self.selection)}")
        self.scene.update()

    def select_all(self):
        self.selection = {it.sel_key for it in list(self.sym_items.values()) + list(self.label_items.values())}
        self.selection |= {("wire", wkey(w)) for w in self.project["schematic"]["wires"]}
        self.scene.update()

    def sel_or_hover(self):
        if self.selection:
            return set(self.selection)
        h = self.hit(QPointF(*self.cursor))
        return {h} if h else set()

    # ------------------------------------------------------------ mover
    def moving_keys(self):
        return self.drag["keys"] if self.drag else None

    def sel_points(self, sel):
        """Puntos de conexión que se mueven con la selección (pines, anclas de etiquetas, extremos de cables)."""
        keys = set()
        syms = {(s[1], s[2]) for s in sel if s[0] == "sym"}
        for pr in self.analysis.pins:
            if (pr.comp["id"], pr.unit) in syms:
                keys.add(pr.key)
        for lb in self.project["schematic"]["labels"]:
            if ("label", lb["id"]) in sel:
                keys.add(S.key(lb["x"], lb["y"]))
        for w in self.project["schematic"]["wires"]:
            if ("wire", wkey(w)) in sel:
                keys.add(S.key(w[0], w[1]))
                keys.add(S.key(w[2], w[3]))
        return keys

    def start_drag(self, start, follow=False, before=None):
        sel = self.selection
        items = [(it, it.pos()) for it in list(self.sym_items.values()) + list(self.label_items.values())
                 if it.sel_key in sel]
        self.drag = {"start": start, "delta": (0.0, 0.0), "items": items, "keys": self.sel_points(sel),
                     "before": before or json.dumps(self.project), "follow": follow}

    def start_follow(self):
        if not self.selection:
            h = self.hit(QPointF(*self.cursor))
            if not h:
                return
            self.selection = {h}
        self.start_drag(QPointF(S.snap(self.cursor[0]), S.snap(self.cursor[1])), follow=True)
        self.app.status("Mové el mouse y hacé clic para soltar (Esc cancela)")

    def commit_drag(self):
        d, self.drag = self.drag, None
        dx, dy = d["delta"]
        if not dx and not dy:
            if d.get("restore"):          # pegado sin mover: igual queda pegado
                self.changed(d["before"])
            else:
                self.scene.update()
            return
        sch = self.project["schematic"]
        sel = self.selection
        for s in sel:
            if s[0] == "sym":
                pl = sch["placed"].get(s[1], {}).get(str(s[2]))
                if pl:
                    pl["x"], pl["y"] = round(pl["x"] + dx, 4), round(pl["y"] + dy, 4)
        for lb in sch["labels"]:
            if ("label", lb["id"]) in sel:
                lb["x"], lb["y"] = round(lb["x"] + dx, 4), round(lb["y"] + dy, 4)
        keys = d["keys"]
        new_sel = {s for s in sel if s[0] != "wire"}
        for w in sch["wires"]:
            was = ("wire", wkey(w)) in sel
            if S.key(w[0], w[1]) in keys:
                w[0], w[1] = round(w[0] + dx, 4), round(w[1] + dy, 4)
            if S.key(w[2], w[3]) in keys:
                w[2], w[3] = round(w[2] + dx, 4), round(w[3] + dy, 4)
            if was:
                new_sel.add(("wire", wkey(w)))
        for j in sch.get("junctions", []):
            if S.key(*j) in keys:
                j[0], j[1] = round(j[0] + dx, 4), round(j[1] + dy, 4)
        self.selection = new_sel
        self.changed(d["before"])

    def cancel_drag(self):
        d, self.drag = self.drag, None
        if d.get("restore"):              # se canceló un pegado: vuelve todo como estaba
            self.app.project = json.loads(d["before"])
            self.selection = set()
            self.rebuild()
            return
        for it, orig in d["items"]:
            it.setPos(orig)
        self.scene.update()

    # ------------------------------------------------------------ girar / espejar / borrar
    def transform_sel(self, kind):
        """Gira (rot) o espeja (mx: arriba-abajo, my: izquierda-derecha) la selección o lo que está bajo el mouse.
        Un elemento solo gira sobre su ancla; un grupo, alrededor de su centro. Los cables pegados acompañan."""
        if self.drawing:
            if kind == "rot":
                self.drawing["hfirst"] = not self.drawing["hfirst"]
                self.scene.update()
            return
        sel = self.sel_or_hover()
        if not sel:
            return
        before = json.dumps(self.project)
        sch = self.project["schematic"]
        syms = [(s, sch["placed"].get(s[1], {}).get(str(s[2]))) for s in sel if s[0] == "sym"]
        syms = [(s, pl) for s, pl in syms if pl]
        labels = [lb for lb in sch["labels"] if ("label", lb["id"]) in sel]
        wires = [w for w in sch["wires"] if ("wire", wkey(w)) in sel]
        anchors = [(pl["x"], pl["y"]) for _, pl in syms] + [(lb["x"], lb["y"]) for lb in labels]
        if len(anchors) == 1 and not wires:
            cx, cy = anchors[0]
        else:
            xs = [x for x, _ in anchors] + [w[0] for w in wires] + [w[2] for w in wires]
            ys = [y for _, y in anchors] + [w[1] for w in wires] + [w[3] for w in wires]
            cx, cy = S.snap((min(xs) + max(xs)) / 2), S.snap((min(ys) + max(ys)) / 2)

        def T(x, y):
            dx, dy = x - cx, y - cy
            if kind == "rot":
                dx, dy = dy, -dx
            elif kind == "my":
                dx = -dx
            else:
                dy = -dy
            return round(cx + dx, 4), round(cy + dy, 4)

        old_pins = {}
        symset = {(s[1], s[2]) for s, _ in syms}
        for pr in self.analysis.pins:
            if (pr.comp["id"], pr.unit) in symset:
                old_pins[pr.key] = (pr.comp["id"], pr.unit, pr.sp)
        for s, pl in syms:
            pl["x"], pl["y"] = T(pl["x"], pl["y"])
            m = pl.get("mirror", "")
            if kind == "rot":
                pl["rot"] = (int(pl.get("rot", 0)) + (270 if m else 90)) % 360
            else:
                axis = "y" if kind == "my" else "x"
                if m == axis:
                    pl["mirror"] = ""
                elif m:
                    pl["mirror"] = ""
                    pl["rot"] = (int(pl.get("rot", 0)) + 180) % 360
                else:
                    pl["mirror"] = axis
        moved = {}
        for k, (cid, unit, sp) in old_pins.items():
            pl = sch["placed"][cid][str(unit)]
            moved[k] = S.tf(pl, sp.x, sp.y)
        for lb in labels:
            k = S.key(lb["x"], lb["y"])
            lb["x"], lb["y"] = T(lb["x"], lb["y"])
            moved[k] = (lb["x"], lb["y"])
            r = int(lb.get("rot", 0)) % 360
            lb["rot"] = (r + 90) % 360 if kind == "rot" else ((180 - r) % 360 if kind == "my" else (-r) % 360)
        new_sel = {s for s in sel if s[0] != "wire"}
        for w in sch["wires"]:
            if ("wire", wkey(w)) in sel:
                ends = [T(w[0], w[1]), T(w[2], w[3])]
                for (ox, oy), n in zip(((w[0], w[1]), (w[2], w[3])), ends):
                    moved.setdefault(S.key(ox, oy), n)
                w[0], w[1] = ends[0]
                w[2], w[3] = ends[1]
                new_sel.add(("wire", wkey(w)))
            else:
                for i in (0, 2):
                    k = S.key(w[i], w[i + 1])
                    if k in moved:
                        w[i], w[i + 1] = round(moved[k][0], 4), round(moved[k][1], 4)
        for j in sch.get("junctions", []):
            k = S.key(*j)
            if k in moved:
                j[0], j[1] = round(moved[k][0], 4), round(moved[k][1], 4)
        self.selection = new_sel if self.selection else set()
        self.changed(before)

    def rotate_sel(self):
        self.transform_sel("rot")

    def mirror_sel(self, axis):
        self.transform_sel("my" if axis == "y" else "mx")

    def delete_sel(self, sel=None, push=True):
        sel = sel if sel is not None else set(self.selection)
        if not sel:
            return
        before = json.dumps(self.project)
        sch = self.project["schematic"]
        for s in sel:
            if s[0] == "sym":
                units = sch["placed"].get(s[1], {})
                units.pop(str(s[2]), None)
                if not units:
                    sch["placed"].pop(s[1], None)
        sch["wires"] = [w for w in sch["wires"] if ("wire", wkey(w)) not in sel]
        sch["labels"] = [lb for lb in sch["labels"] if ("label", lb["id"]) not in sel]
        self.selection = set()
        if push:
            self.changed(before)

    # ------------------------------------------------------------ copiar / pegar
    def copy_sel(self):
        sel = self.selection
        if not sel:
            return False
        sch = self.project["schematic"]
        clip = {"syms": [], "labels": [], "wires": [], "junctions": []}
        xs, ys = [], []
        for s in sel:
            if s[0] == "sym":
                pl = sch["placed"].get(s[1], {}).get(str(s[2]))
                if pl:
                    clip["syms"].append({"cid": s[1], "unit": s[2], "pl": dict(pl)})
                    xs.append(pl["x"])
                    ys.append(pl["y"])
        for lb in sch["labels"]:
            if ("label", lb["id"]) in sel:
                clip["labels"].append(dict(lb))
                xs.append(lb["x"])
                ys.append(lb["y"])
        ends = set()
        for w in sch["wires"]:
            if ("wire", wkey(w)) in sel:
                clip["wires"].append(list(w))
                xs += [w[0], w[2]]
                ys += [w[1], w[3]]
                ends |= {S.key(w[0], w[1]), S.key(w[2], w[3])}
        clip["junctions"] = [list(j) for j in sch.get("junctions", []) if S.key(*j) in ends]
        clip["origin"] = (S.snap(min(xs)), S.snap(min(ys))) if xs else (0, 0)
        self.clip = clip
        self.app.status(f"Copiado: {len(clip['syms'])} símbolos, {len(clip['wires'])} cables, "
                        f"{len(clip['labels'])} etiquetas")
        return True

    def cut_sel(self):
        if self.copy_sel():
            self.delete_sel()

    def duplicate(self):
        if self.copy_sel():
            self.paste()

    def paste(self):
        """Pega lo copiado bajo el mouse y lo deja siguiendo al mouse hasta el próximo clic (como KiCad).
        Los componentes vienen de la placa: un símbolo solo se pega si esa unidad no está ya en el esquemático."""
        c = self.clip
        if not c:
            self.app.status("No hay nada copiado")
            return
        before = json.dumps(self.project)
        sch = self.project["schematic"]
        cx, cy = S.snap(self.cursor[0]), S.snap(self.cursor[1])
        dx, dy = cx - c["origin"][0], cy - c["origin"][1]
        new_sel = set()
        skipped = 0
        ids = {x["id"] for x in self.project["components"]}
        for s in c["syms"]:
            units = sch["placed"].setdefault(s["cid"], {}) if s["cid"] in ids else None
            if units is None or str(s["unit"]) in units:
                skipped += 1
                if units == {}:
                    sch["placed"].pop(s["cid"], None)
                continue
            pl = dict(s["pl"], x=round(s["pl"]["x"] + dx, 4), y=round(s["pl"]["y"] + dy, 4))
            units[str(s["unit"])] = pl
            new_sel.add(("sym", s["cid"], s["unit"]))
        for lb in c["labels"]:
            n = dict(lb, id=M.uid(), x=round(lb["x"] + dx, 4), y=round(lb["y"] + dy, 4))
            sch["labels"].append(n)
            new_sel.add(("label", n["id"]))
        for w in c["wires"]:
            n = [round(w[0] + dx, 4), round(w[1] + dy, 4), round(w[2] + dx, 4), round(w[3] + dy, 4)]
            sch["wires"].append(n)
            new_sel.add(("wire", wkey(n)))
        sch.setdefault("junctions", [])
        for j in c["junctions"]:
            sch["junctions"].append([round(j[0] + dx, 4), round(j[1] + dy, 4)])
        self.selection = new_sel
        self.rebuild()
        self.selection = new_sel
        if not new_sel:
            self.app.status("Los componentes vienen de la placa y ya están en el esquemático: no se duplican")
            return
        self.start_drag(QPointF(cx, cy), follow=True, before=before)
        self.drag["restore"] = True
        msg = "Pegado: mové el mouse y hacé clic para soltar (Esc cancela)"
        if skipped:
            msg += f" · {skipped} símbolos no se duplican (cada componente de la placa va una sola vez)"
        self.app.status(msg, 8000)

    # ------------------------------------------------------------ cables
    def wire_click(self, pos):
        pt, kind = self.snap(pos)
        d = self.drawing
        if d is None:
            self.drawing = {"pts": [pt], "segs": [], "hfirst": True, "temp": False,
                            "junctions": [pt] if kind == "wire" else []}
            pr = self.pin_at(QPointF(*pt), 1)
            if pr:
                self.drawing["hfirst"] = abs(pr.ox) >= abs(pr.oy)
            self.scene.update()
            return
        last = d["pts"][-1]
        if pt == last:
            return
        d["segs"] += S_route(last, pt, d["hfirst"])
        d["pts"].append(pt)
        if kind in ("pin", "wire_end", "wire", "label") and pt != d["pts"][0]:
            if kind == "wire":
                d["junctions"].append(pt)       # termina en medio de un cable: punto de unión (T)
            self.finish_wire()
        else:
            self.scene.update()

    def finish_wire(self):
        d = self.drawing
        self.drawing = None
        self.snap_mark = None
        if d and d["segs"]:
            before = json.dumps(self.project)
            sch = self.project["schematic"]
            sch["wires"] += d["segs"]
            sch.setdefault("junctions", [])
            for j in d.get("junctions", []):
                if list(j) not in sch["junctions"]:
                    sch["junctions"].append([j[0], j[1]])
            self.changed(before)
        else:
            self.scene.update()
        self.restore_cursor()

    # ------------------------------------------------------------ etiquetas
    def ask_net(self, default=""):
        nets = M.all_nets(self.project)
        items = ([default] if default else []) + [n for n in nets if n != default]
        net, ok = QInputDialog.getItem(self, "Etiqueta de nodo", "Nombre del nodo:", items or [""], 0, True)
        return net.strip() if ok else ""

    def label_click(self, pos):
        pt, kind = self.snap(pos)
        before = json.dumps(self.project)
        if kind == "pin":
            pr = self.pin_at(QPointF(*pt), 1)
            net = pr.net or self.ask_net()
            if not net:
                return
            S.add_label_at_pin(self.project, pr, net)
        elif kind in ("wire", "wire_end", "label"):
            nets = S.cluster_nets(self.analysis, *pt)
            net = nets[0] if len(nets) == 1 else self.ask_net(nets[0] if nets else "")
            if not net:
                return
            self.project["schematic"]["labels"].append(S.label_for(net, pt[0], pt[1]))
        else:
            self.app.status("Hacé clic sobre la punta de un pin o sobre un cable")
            return
        self.changed(before)

    def rename_label(self, lb):
        net = self.ask_net(lb["net"])
        if net and net != lb["net"]:
            before = json.dumps(self.project)
            lb["net"] = net
            if lb.get("kind") == "power":
                lb["symbol"] = S.power_symbol(net) or lb.get("symbol")
            self.changed(before)

    def auto_power(self):
        before = json.dumps(self.project)
        n = S.auto_power(self.project, self.resolver)
        if n:
            self.changed(before)
        self.app.status(f"Símbolos de alimentación agregados: {n}")

    # ------------------------------------------------------------ componentes
    def selected_comp(self):
        it = self.tree.currentItem() if hasattr(self, "tree") else None
        if it:
            return it.data(0, Qt.UserRole)
        syms = [s for s in self.selection if s[0] == "sym"]
        return syms[0][1] if syms else None

    def comp(self, cid=None):
        cid = cid or self.selected_comp()
        return M.find_component(self.project, cid) if cid else None

    def select_tree(self, cid):
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if it.data(0, Qt.UserRole) == cid:
                self.tree.blockSignals(True)
                self.tree.setCurrentItem(it)
                self.tree.blockSignals(False)
                return

    def on_tree(self, item, col=0):
        cid = item.data(0, Qt.UserRole)
        units = self.project["schematic"]["placed"].get(cid)
        if units:
            self.selection = {("sym", cid, int(u)) for u in units}
            it = self.sym_items.get((cid, int(sorted(units)[0])))
            if it:
                self.view.centerOn(it)
            self.scene.update()

    def on_tree_double(self, item, col=0):
        cid = item.data(0, Qt.UserRole)
        if cid not in self.project["schematic"]["placed"]:
            self.place_selected()
        else:
            self.map_pins(self.comp(cid))

    def place_selected(self):
        c = self.comp()
        if not c or c["id"] in self.project["schematic"]["placed"]:
            return
        before = json.dumps(self.project)
        ctr = self.view.mapToScene(self.view.viewport().rect().center())
        S.auto_place(self.project, self.resolver, [c], origin=(S.snap(ctr.x(), 2.54), S.snap(ctr.y(), 2.54)))
        self.selection = {("sym", c["id"], int(u)) for u in self.project["schematic"]["placed"][c["id"]]}
        self.changed(before)

    def place_pending(self):
        before = json.dumps(self.project)
        n = S.auto_place(self.project, self.resolver)
        if n:
            self.changed(before)
            self.fit()
        self.app.status(f"Ubicados: {n}")

    def unplace_selected(self):
        c = self.comp()
        if c and c["id"] in self.project["schematic"]["placed"]:
            before = json.dumps(self.project)
            self.project["schematic"]["placed"].pop(c["id"])
            self.selection = set()
            self.changed(before)

    def set_symbol(self, c, sid):
        """Cambia el símbolo conservando la ubicación (las unidades que sobran se quitan)."""
        before = json.dumps(self.project)
        c["symbol"] = sid
        sym = self.resolver(c)
        c["pinmap"] = M.default_pinmap(sym.lib_id, c["pins"])
        units = self.project["schematic"]["placed"].get(c["id"])
        if units:
            valid = {str(u) for u in S.unit_list(sym)}
            first = units[sorted(units)[0]]
            new = {u: pl for u, pl in units.items() if u in valid}
            x = first["x"]
            for u in sorted(valid, key=int):
                if u not in new:
                    x += 25.4
                    new[u] = {"x": S.snap(x, 2.54), "y": first["y"], "rot": 0, "mirror": ""}
            self.project["schematic"]["placed"][c["id"]] = new
        self.changed(before)
        miss, unused = S.comp_status(c, sym)
        if miss or any(q["net"] for q in unused):
            self.map_pins(c)

    def change_symbol(self):
        c = self.comp()
        if not c:
            self.app.status("Elegí un componente de la lista")
            return
        self.ensure_libs()
        dlg = SymbolDialog(self, c, M.comp_symbol_id(c))
        if dlg.exec() and dlg.chosen is not None:
            self.set_symbol(c, dlg.chosen)

    def make_generic(self):
        c = self.comp()
        if c:
            self.set_symbol(c, "")

    def auto_symbol(self):
        c = self.comp()
        if c:
            self.set_symbol(c, None)

    def map_pins(self, c=None):
        c = c if isinstance(c, dict) else self.comp()
        if not c:
            self.app.status("Elegí un componente de la lista")
            return
        sym = self.resolver(c)
        dlg = PinMapDialog(self, c, sym)
        if dlg.exec():
            before = json.dumps(self.project)
            c["pinmap"] = dlg.pinmap()
            self.changed(before)

    # ------------------------------------------------------------ menú contextual
    def context_menu(self, pos, gpos):
        m = QMenu(self)
        pr = self.pin_at(pos, 6)
        h = self.hit(pos)
        if h and h not in self.selection:
            self.selection = {h}
            self.scene.update()
        if pr is not None:
            m.addAction(f"{pr.label()} · nodo {pr.net or '—'}").setEnabled(False)
            m.addAction("Cablear desde acá", lambda: self.start_from(pr))
            if pr.net:
                m.addAction(f"Poner etiqueta «{pr.net}»", lambda: self.pin_label(pr))
            m.addSeparator()
        if self.selection:
            n = len(self.selection)
            syms = [s for s in self.selection if s[0] == "sym"]
            if n > 1:
                m.addAction(f"{n} elementos seleccionados").setEnabled(False)
            m.addAction("Mover  (M)", self.start_follow)
            m.addAction("Girar 90°  (R)", lambda: self.transform_sel("rot"))
            m.addAction("Espejar ↔  (Y)", lambda: self.transform_sel("my"))
            m.addAction("Espejar ↕  (X)", lambda: self.transform_sel("mx"))
            m.addSeparator()
            m.addAction("Copiar  (Ctrl+C)", self.copy_sel)
            m.addAction("Cortar  (Ctrl+X)", self.cut_sel)
            m.addAction("Duplicar  (Ctrl+D)", self.duplicate)
            if self.clip:
                m.addAction("Pegar  (Ctrl+V)", self.paste)
            if len(syms) == 1 and n == 1:
                c = self.comp(syms[0][1])
                self.select_tree(c["id"])
                m.addSeparator()
                m.addAction("Cambiar símbolo…", self.change_symbol)
                m.addAction("Asignar pines…", lambda: self.map_pins(c))
                m.addAction("Bloque genérico", self.make_generic)
            labels = [lb for lb in self.project["schematic"]["labels"] if ("label", lb["id"]) in self.selection]
            if len(labels) == 1 and n == 1:
                m.addAction("Cambiar nombre…", lambda: self.rename_label(labels[0]))
            m.addSeparator()
            m.addAction("Borrar  (Supr)" if not syms else "Quitar del esquemático  (Supr)", self.delete_sel)
        else:
            if self.clip:
                m.addAction("Pegar  (Ctrl+V)", self.paste)
            m.addAction("Ubicar pendientes", self.place_pending)
            m.addAction("Alimentaciones automáticas", self.auto_power)
            m.addAction("Seleccionar todo  (Ctrl+A)", self.select_all)
            m.addAction("Ajustar vista  (F)", self.fit)
        m.exec(gpos)

    def start_from(self, pr):
        self.drawing = {"pts": [(pr.x, pr.y)], "segs": [], "hfirst": abs(pr.ox) >= abs(pr.oy), "temp": True,
                        "junctions": []}
        self.scene.update()

    def pin_label(self, pr):
        before = json.dumps(self.project)
        S.add_label_at_pin(self.project, pr)
        self.changed(before)

    def on_check(self, item):
        pos = item.data(Qt.UserRole)
        if not pos:
            return
        if pos[0] == "comp":
            self.select_tree(pos[1])
            self.map_pins(self.comp(pos[1]))
        elif pos[0] == "place":
            self.select_tree(pos[1])
            self.place_selected()
        else:
            self.view.set_zoom(max(self.view.zoom, 6))
            self.view.centerOn(QPointF(*pos))

    # ------------------------------------------------------------ exportar
    def base_name(self):
        p = self.app.path
        return os.path.splitext(os.path.basename(p))[0] if p else "esquematico"

    def export_kicad(self):
        start = os.path.join(os.path.dirname(self.app.path) if self.app.path else os.path.expanduser("~"),
                             self.base_name() + ".kicad_sch")
        path, _ = QFileDialog.getSaveFileName(self, "Exportar a KiCad", start, "Esquemático de KiCad (*.kicad_sch)")
        if not path:
            return
        if not path.lower().endswith(".kicad_sch"):
            path += ".kicad_sch"
        try:
            files = S.export_kicad_files(self.project, self.resolver, path, self.project.get("title", ""))
        except OSError as e:
            QMessageBox.warning(self, "Exportar", f"No se pudo guardar:\n{e}")
            return
        a = self.analysis
        QMessageBox.information(self, "Exportar a KiCad", "Archivos guardados:\n" +
                                "\n".join(os.path.basename(f) for f in files) +
                                "\n\nAbrí el .kicad_pro (o el .kicad_sch) con KiCad." +
                                (f"\n\nOjo: todavía hay {a.pending} conexiones pendientes y {len(a.errors)} errores."
                                 if a.pending or a.errors else ""))

    def render_to(self, painter, target):
        b = S.placed_bounds(self.project, self.resolver) or (0, 0, 100, 100)
        src = QRectF(b[0] - 8, b[1] - 8, b[2] - b[0] + 16, b[3] - b[1] + 16)
        sel, self.selection = self.selection, set()
        self.exporting = True
        try:
            painter.fillRect(target, QColor("white"))
            self.scene.render(painter, target, src)
        finally:
            self.exporting = False
            self.selection = sel
        return src

    def export_image(self, kind):
        ext = {"pdf": "PDF (*.pdf)", "png": "Imagen PNG (*.png)", "svg": "SVG (*.svg)"}[kind]
        start = os.path.join(os.path.dirname(self.app.path) if self.app.path else os.path.expanduser("~"),
                             f"{self.base_name()}.{kind}")
        path, _ = QFileDialog.getSaveFileName(self, "Exportar esquemático", start, ext)
        if not path:
            return
        if not path.lower().endswith("." + kind):
            path += "." + kind
        self.export_image_to(path, kind)
        self.app.status(f"Guardado {path}")

    def export_image_to(self, path, kind):
        b = S.placed_bounds(self.project, self.resolver) or (0, 0, 100, 100)
        w, h = b[2] - b[0] + 16, b[3] - b[1] + 16
        if kind == "pdf":
            wr = QPdfWriter(path)
            wr.setResolution(300)
            wr.setPageSize(QPageSize(QSizeF(w, h), QPageSize.Millimeter))
            wr.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
            p = QPainter(wr)
            p.setRenderHint(QPainter.Antialiasing)
            self.render_to(p, QRectF(0, 0, wr.width(), wr.height()))
            p.end()
        elif kind == "png":
            sc = min(12.0, 9000 / max(w, h))
            img = QImage(int(w * sc), int(h * sc), QImage.Format_ARGB32)
            img.fill(QColor("white"))
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            self.render_to(p, QRectF(0, 0, img.width(), img.height()))
            p.end()
            img.save(path)
        else:
            from PySide6.QtSvg import QSvgGenerator
            g = QSvgGenerator()
            g.setFileName(path)
            g.setSize(QSize(int(w * 4), int(h * 4)))
            g.setViewBox(QRectF(0, 0, w * 4, h * 4))
            g.setTitle("Esquemático RevPCB")
            p = QPainter(g)
            self.render_to(p, QRectF(0, 0, w * 4, h * 4))
            p.end()
