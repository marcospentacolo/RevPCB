"""Módulo 2 — Componentes, pines y nodos sobre las fotos de la placa."""
import copy
import json
import math

from PySide6.QtCore import QPointF, QRectF, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QActionGroup, QBrush, QColor, QFont, QIcon, QKeySequence, QPainter,
                           QPainterPath, QPen, QPixmap, QPolygonF, QTransform)
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QColorDialog, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGraphicsItem, QGridLayout,
                               QGraphicsPathItem, QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView,
                               QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QSlider,
                               QSizePolicy, QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QToolBar,
                               QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import model as M
from . import packages as P
from . import body_symbols
from .place_panel import PlacePanel, default_gen
from .views import ZoomView


def contrast_text(col):
    return QColor("#000") if col.lightness() > 140 else QColor("#fff")


def view_face(widget):
    """Cara que muestra la vista que está pintando ('top', 'bottom' o 'both')."""
    v = widget.parent() if widget is not None else None
    return getattr(v, "face", "both")


def shown_on(side, face):
    """Un SMD solo aparece en las vistas de su cara (y en la de transparencia)."""
    return not ((face == "top" and side == "BOTTOM") or (face == "bottom" and side == "TOP"))


def dashed_on(side, face):
    return face == "both" and side == "BOTTOM"


def hidden_faces(side):
    return {"TOP": {"bottom"}, "BOTTOM": {"top"}}.get(side, set())


# ===================================================================== elementos gráficos

class PinItem(QGraphicsItem):
    def __init__(self, tab, comp, pin, first):
        super().__init__()
        self.tab, self.comp, self.pin, self.first = tab, comp, pin, first
        self.r = max(2.0, comp["pin_size"] / 2)
        self.pad = pin.get("pad")                 # [ancho, alto, forma] en el marco del componente
        self.ang = comp.get("angle", 0.0)
        self.setPos(pin["x"], pin["y"])
        self.setZValue(6)
        self.setAcceptHoverEvents(True)
        self.net_font = QFont("Segoe UI")
        self.net_font.setBold(True)
        self.net_font.setPixelSize(max(1, int(round(self.r * 0.78))))
        self.net_w = 0
        self.update_tip()

    def update_tip(self):
        q = self.pin
        name = f" ({q['name']})" if q["name"] else ""
        self.setToolTip(f"{self.comp['ref']} · pin {q['num']}{name}\nNodo: {q['net'] or '— sin asignar —'}")
        self.update_text_size()

    def update_text_size(self):
        """El nombre del nodo se mantiene legible (≥ 9 px en pantalla) sin crecer más que el pin."""
        from PySide6.QtGui import QFontMetricsF
        q = self.pin
        zoom = max(1e-3, self.tab.view.zoom) if hasattr(self.tab, "view") else 1.0
        self.prepareGeometryChange()     # antes de cambiar nada que afecte boundingRect()
        self.th = max(self.r * 0.78, min(9.5 / zoom, self.r * 2.2))
        self.net_font.setPixelSize(max(1, int(round(self.th))))
        self.net_w = QFontMetricsF(self.net_font).horizontalAdvance(q["net"]) + self.th * 0.7 if q["net"] else 0

    def pad_path(self, grow=1.0):
        w, h, s = self.pad
        w, h = w * grow, h * grow
        path = QPainterPath()
        rect = QRectF(-w / 2, -h / 2, w, h)
        if s == "round" and not self.first:
            path.addEllipse(rect)
        elif s in ("round", "oval") and not self.first:
            path.addRoundedRect(rect, min(w, h) / 2, min(w, h) / 2)
        else:
            path.addRect(rect)
        return QTransform().rotate(self.ang).map(path)

    def boundingRect(self):
        r = self.r * 1.6
        if self.pad:
            r = max(r, math.hypot(self.pad[0], self.pad[1]) / 2 * 1.15)
        rect = QRectF(-r, -r, 2 * r, 2 * r)
        if self.net_w:   # nombre del nodo debajo (o arriba si la vista está espejada)
            h = self.r * 1.1 + self.th * 1.4
            rect = rect.united(QRectF(-self.net_w / 2, -h, self.net_w, 2 * h))
        return rect

    def shape(self):
        p = QPainterPath()
        r = self.r * 1.15
        p.addEllipse(QPointF(0, 0), r, r)
        if self.pad:
            p = p.united(self.pad_path(1.1))
        return p

    def paint(self, painter, option, widget=None):
        t = self.tab
        q, r = self.pin, self.r
        net = q["net"]
        col = QColor(M.net_color(t.project, net)) if net else QColor(190, 190, 190)
        face = view_face(widget)
        ghost = self.parentItem() is not None and self.parentItem().ghost
        if not ghost and not shown_on(self.comp["side"], face):
            return
        other = dashed_on(self.comp["side"], face)
        dim = t.highlight_net and net != t.highlight_net
        fill = QColor(col)
        fill.setAlpha(60 if dim else (200 if net else 90))
        if other:
            fill.setAlpha(fill.alpha() // 2)
        pen = QPen(QColor("#ffffff") if not dim else QColor(255, 255, 255, 90), max(0.6, r * 0.16))
        if other:
            pen.setStyle(Qt.DashLine)
        painter.setPen(pen)
        painter.setBrush(fill)
        if self.pad:
            pen.setWidthF(max(0.4, min(self.pad[0], self.pad[1]) * 0.1))
            painter.setPen(pen)
            painter.drawPath(self.pad_path())
        elif self.first:
            painter.drawRect(QRectF(-r, -r, 2 * r, 2 * r))
        else:
            painter.drawEllipse(QPointF(0, 0), r, r)
        if M.is_via(self.comp):          # vía: anillo con el agujero en el medio
            hr = (min(self.pad[0], self.pad[1]) / 2 if self.pad else r) * 0.45
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(20, 20, 20, 230))
            painter.drawEllipse(QPointF(0, 0), hr, hr)
        if t.highlight_net and net == t.highlight_net:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor("#FFEB3B"), r * 0.28))
            painter.drawEllipse(QPointF(0, 0), r * 1.35, r * 1.35)
        if t.sel_pin == q["id"]:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor("#00E5FF"), r * 0.22, Qt.DotLine))
            painter.drawEllipse(QPointF(0, 0), r * 1.5, r * 1.5)
        # número (siempre legible aunque la vista esté espejada)
        if not t.layer("pin_nums") and not (t.show_net_names and net and self.net_w):
            return
        painter.save()
        tr = painter.worldTransform()
        painter.scale(-1 if tr.m11() < 0 else 1, -1 if tr.m22() < 0 else 1)
        f = QFont("Segoe UI")
        f.setBold(True)
        n = len(q["num"])
        f.setPixelSize(max(1, int(r * (1.15 if n <= 1 else 0.95 if n == 2 else 0.7))))
        painter.setFont(f)
        painter.setPen(contrast_text(fill) if fill.alpha() > 120 else QColor("#fff"))
        if t.layer("pin_nums"):
            painter.drawText(QRectF(-r, -r, 2 * r, 2 * r), Qt.AlignCenter, q["num"])
        if t.show_net_names and net and self.net_w:
            box = QRectF(-self.net_w / 2, r * 1.08, self.net_w, self.th * 1.3)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, 90 if dim else 175))
            painter.drawRoundedRect(box, self.th * 0.3, self.th * 0.3)
            painter.setFont(self.net_font)
            tc = QColor(col).lighter(135)
            if dim:
                tc.setAlpha(110)
            painter.setPen(tc)
            painter.drawText(box, Qt.AlignCenter, net)
        painter.restore()


class LabelItem(QGraphicsItem):
    """Texto con fondo que no se agranda con el zoom ni se espeja."""

    def __init__(self, text, color, parent=None, small=False):
        super().__init__(parent)
        self.text, self.color = text, QColor(color)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        self.font = QFont("Segoe UI", 8 if small else 9, QFont.Bold)
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(self.font)
        self.rect = QRectF(0, 0, fm.horizontalAdvance(text) + 8, fm.height() + 2)
        self.setZValue(7)

    def boundingRect(self):
        return self.rect

    def paint(self, painter, option, widget=None):
        p = self.parentItem()
        if isinstance(p, ComponentItem) and not p.ghost and not shown_on(p.comp["side"], view_face(widget)):
            return
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 170))
        painter.drawRoundedRect(self.rect, 3, 3)
        painter.setPen(self.color)
        painter.setFont(self.font)
        painter.drawText(self.rect, Qt.AlignCenter, self.text)


class SymbolItem(QGraphicsItem):
    """El símbolo de referencia (capa «Símbolo»), por encima de los pads: en los SMD chicos los pads tapan el cuerpo."""

    def __init__(self, comp_item):
        super().__init__(comp_item)
        self.ci = comp_item
        self.setZValue(7)
        self.setAcceptedMouseButtons(Qt.NoButton)
        self.setAcceptHoverEvents(False)

    def boundingRect(self):
        return self.ci.boundingRect()

    def paint(self, painter, option, widget=None):
        ci, t = self.ci, self.ci.tab
        if not ci.ghost and not shown_on(ci.comp["side"], view_face(widget)):
            return
        if not t.layer("symbol") or (ci.ghost and t.place_calib):
            return
        col = QColor(M.SIDE_COLOR[ci.comp["side"]]).lighter(135)
        col.setAlpha(225)
        body_symbols.draw(painter, ci, col)


class ComponentItem(QGraphicsItem):
    def __init__(self, tab, comp, ghost=False):
        super().__init__()
        self.tab, self.comp, self.ghost = tab, comp, ghost
        self.setZValue(3)
        self.pins = []
        for i, q in enumerate(comp["pins"]):
            pi = PinItem(tab, comp, q, first=(i == 0 and len(comp["pins"]) > 1))
            pi.setParentItem(self)
            self.pins.append(pi)
        txt = comp["ref"] + (f"  {comp['value'] or comp['name']}" if (comp["value"] or comp["name"]) else "")
        self.label = LabelItem(txt, M.SIDE_COLOR[comp["side"]], self)
        self.net_labels = []
        self.symbol = SymbolItem(self)
        self.update_geometry()
        if ghost:
            self.setOpacity(0.6)

    def body(self):
        if not self.comp["pins"]:
            return QRectF(-10, -10, 20, 20)
        xs = [q["x"] for q in self.comp["pins"]]
        ys = [q["y"] for q in self.comp["pins"]]
        pad = self.comp["pin_size"] * 0.95
        for q in self.comp["pins"]:
            if q.get("pad"):
                pad = max(pad, max(q["pad"][0], q["pad"][1]) * 0.6)
        return QRectF(min(xs) - pad, min(ys) - pad, max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad)

    def body_path(self):
        """Contorno del cuerpo del encapsulado (si se creó desde un encapsulado con cuerpo)."""
        c = self.comp
        g = c.get("gen")
        if not g or not g.get("body"):
            return None
        br = P.body_rect(g, P.template_local(g))
        o = P.frame(c)
        if not br or o is None:
            return None
        cx, cy, w, h, shape = br
        path = QPainterPath()
        rect = QRectF(cx - w / 2, cy - h / 2, w, h)
        if shape == "round":
            path.addEllipse(rect)
        else:
            path.addRect(rect)
        tr = QTransform()
        tr.translate(o[0], o[1])
        tr.rotate(c.get("angle", 0.0))
        if c.get("mirror"):
            tr.scale(-1, 1)
        return tr.map(path)

    def update_geometry(self):
        self.prepareGeometryChange()
        self.rect = self.body()
        self.bpath = self.body_path()
        if self.bpath is not None:
            self.rect = self.rect.united(self.bpath.boundingRect())
        for pi in self.pins:
            pi.setPos(pi.pin["x"], pi.pin["y"])
        if getattr(self, "symbol", None) is not None:
            self.symbol.prepareGeometryChange()
            self.symbol.update()
        self.label.setPos(self.rect.left(), self.rect.top())

    def boundingRect(self):
        return self.rect.adjusted(-4, -4, 4, 4)

    def shape(self):
        p = QPainterPath()
        p.addRect(self.rect)
        return p

    def paint(self, painter, option, widget=None):
        t = self.tab
        face = view_face(widget)
        if not self.ghost and not shown_on(self.comp["side"], face):
            return
        self.paint_body(painter, face)          # el símbolo lo pinta SymbolItem, encima de los pads

    def paint_body(self, painter, face):
        t = self.tab
        col = QColor(M.SIDE_COLOR[self.comp["side"]])
        sel = t.is_sel(self.comp["id"]) and not self.ghost
        if not self.ghost and not sel and not t.layer("bodies"):
            return
        pen = QPen(col, 2.6 if sel else 1.4)
        pen.setCosmetic(True)
        if dashed_on(self.comp["side"], face):
            pen.setStyle(Qt.DashLine)
        painter.setPen(pen)
        fill = QColor(col)
        fill.setAlpha(55 if sel else 18)
        painter.setBrush(fill)
        if self.bpath is not None and self.ghost and (t.place_calib or (t.tool == "place" and t.ghost_placed)):
            # calibrando: el cuerpo bien a la vista, para calzarlo sobre el de la foto (no sólo los pads)
            pen = QPen(QColor("#FFEB3B"), 2.0)
            pen.setCosmetic(True)
            painter.setPen(pen)
            fill = QColor("#FFEB3B")
            fill.setAlpha(38)
            painter.setBrush(fill)
            painter.drawPath(self.bpath)
            br = self.bpath.boundingRect()
            pen.setWidthF(1.0)
            pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            c = br.center()
            painter.drawLine(QPointF(br.left(), c.y()), QPointF(br.right(), c.y()))
            painter.drawLine(QPointF(c.x(), br.top()), QPointF(c.x(), br.bottom()))
            return
        if self.bpath is not None:
            painter.drawPath(self.bpath)
            if sel:      # el recuadro de selección alrededor de pads y cuerpo
                p2 = QPen(col, 1.2, Qt.DashLine)
                p2.setCosmetic(True)
                painter.setPen(p2)
                painter.setBrush(Qt.NoBrush)
                painter.drawRect(self.rect)
            return
        r = min(self.rect.width(), self.rect.height()) * 0.12
        painter.drawRoundedRect(self.rect, r, r)


# ===================================================================== vista

class BoardView(ZoomView):
    FACE_TITLE = {"top": "CARA SUPERIOR", "bottom": "CARA INFERIOR (como en la foto)", "both": "TRANSPARENCIA"}

    def __init__(self, tab, scene, face="top", mini=False):
        super().__init__(scene)
        self.tab, self.face, self.mini = tab, face, mini
        self.drag = None
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        # sin CacheBackground: con vistas espejadas (escala negativa) Qt puede fallar
        self._last_text_zoom = None
        self.horizontalScrollBar().valueChanged.connect(lambda _: self.tab.on_view_moved(self))
        self.verticalScrollBar().valueChanged.connect(lambda _: self.tab.on_view_moved(self))
        if mini:
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def apply_transform(self):
        super().apply_transform()
        if getattr(self.tab, "view", None) is self:
            z = self.zoom
            if self._last_text_zoom is None or abs(z / self._last_text_zoom - 1) > 0.04:
                self._last_text_zoom = z
                for it in getattr(self.tab, "items", {}).values():
                    for p in it.pins:
                        p.update_text_size()
        self.tab.on_view_moved(self)

    def enterEvent(self, e):
        # venías de la ventana «Colocar componente»: el teclado (R, Esc, Enter…) vuelve a la placa
        pan = getattr(self.tab, "panel", None)
        if not self.mini and pan is not None and pan.win.isActiveWindow():
            self.window().activateWindow()
            self.setFocus()
        super().enterEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.mini:
            self.fit(self.tab.board_rect())
        pan = getattr(self.tab, "panel", None)
        if pan is not None and pan.isVisible() and pan.float.parentWidget() is self:
            pan.place_float()
        if getattr(self.tab, "view", None) is self:
            self.tab.update_minis_btn()

    def drawBackground(self, painter, rect):
        t = self.tab
        painter.fillRect(rect, QColor("#1b1d21"))
        r = t.board_rect()
        painter.fillRect(r, QColor("#173a24"))
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        top, bot = getattr(t, "pm_top", None), getattr(t, "pm_bot", None)
        if not t.layer("img_top"):
            top = None
        if not t.layer("img_bot"):
            bot = None
        if self.face == "top" and top:
            painter.drawPixmap(r.topLeft(), top)
        elif self.face == "bottom" and bot:
            painter.drawPixmap(r.topLeft(), bot)
        elif self.face == "both":
            ov = t.project["overlay"]
            front, back = (top, bot) if ov["front"] == "top" else (bot, top)
            if back:
                painter.drawPixmap(r.topLeft(), back)
            if front:
                painter.setOpacity(ov["mix"] / 100 if back else 1.0)
                painter.drawPixmap(r.topLeft(), front)
                painter.setOpacity(1.0)

    def drawForeground(self, painter, rect):
        t = self.tab
        # dónde está el mouse en la otra vista: misma posición de la placa en esta cara
        if t.cursor_pos is not None and t.cursor_view is not self:
            pen = QPen(QColor("#FFEB3B"), 2)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            c = t.cursor_pos
            s = 12 / max(self.zoom, 1e-6)
            painter.drawEllipse(c, s, s)
            painter.drawLine(QPointF(c.x() - 2 * s, c.y()), QPointF(c.x() + 2 * s, c.y()))
            painter.drawLine(QPointF(c.x(), c.y() - 2 * s), QPointF(c.x(), c.y() + 2 * s))
        # en las miniaturas: la zona que se está mirando en la vista grande
        if self.mini and t.view.isVisible():
            poly = t.view.mapToScene(t.view.viewport().rect())
            pen = QPen(QColor("#4FC3F7"), 1.5)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QColor(79, 195, 247, 25))
            painter.drawPolygon(poly)
        if self.mini or t.view_mode == "side":
            painter.save()
            painter.resetTransform()
            f = QFont("Segoe UI", 8 if self.mini else 9, QFont.Bold)
            painter.setFont(f)
            txt = self.FACE_TITLE[self.face]
            w = painter.fontMetrics().horizontalAdvance(txt) + 12
            painter.fillRect(QRectF(4, 4, w, 18), QColor(0, 0, 0, 160))
            painter.setPen(QColor("#4FC3F7") if self.face == "top" else QColor("#F06292"))
            painter.drawText(QRectF(4, 4, w, 18), Qt.AlignCenter, txt)
            painter.restore()

    def leaveEvent(self, e):
        self.tab.set_cursor(None, None)
        super().leaveEvent(e)

    def hit(self, vpos):
        p = vpos.toPoint()
        items = self.items(p.x() - 2, p.y() - 2, 5, 5)
        pin = next((i for i in items if isinstance(i, PinItem) and not i.parentItem().ghost
                    and shown_on(i.comp["side"], self.face)), None)
        if pin:
            return pin, pin.parentItem()
        comp = next((i for i in items if isinstance(i, ComponentItem) and not i.ghost
                     and shown_on(i.comp["side"], self.face)), None)
        return None, comp

    def mousePressEvent(self, e):
        t = self.tab
        if e.button() == Qt.MiddleButton:
            self.start_pan(e)
            return
        pos = self.mapToScene(e.position().toPoint())
        if e.button() == Qt.RightButton:
            # arrastrar con el botón derecho mueve la vista; soltarlo sin mover abre el menú
            self._rpress = (e.position(), pos, e.globalPosition().toPoint())
            return
        if e.button() != Qt.LeftButton:
            return
        pin, comp = self.hit(e.position())
        mods = e.modifiers()
        shift, ctrl = bool(mods & Qt.ShiftModifier), bool(mods & Qt.ControlModifier)
        if t.tool == "calibpkg":
            if not t.calib_placed:          # el primer clic deja la referencia ahí
                t.calib_pos = QPointF(pos)
                t.calib_placed = True
                t.move_calib_ref()
                t.update_hint()
                return
            it = t.calib_item
            on_ref = it is not None and it.rect.adjusted(-3, -3, 3, 3).contains(pos)
            # sobre la referencia: arrastrarla · en vacío: arrastrar mueve la vista, un clic la trae acá
            self.drag = {"kind": "calibref" if on_ref else "calibpan", "start": pos, "vstart": e.position(),
                         "moved": False, "orig": QPointF(t.calib_pos)}
            return
        if t.tool == "place":
            if shift:                       # Shift+clic: ubicar directo y seguir con otro igual
                t.ghost_placed = False
                t.place_at(pos, keep=True)
                return
            if not t.ghost_placed:          # clic: queda ahí para ajustarlo; Enter / «Colocar» lo agrega
                t.drop_ghost(pos)
                return
            it = t.ghost
            on_it = it is not None and it.rect.adjusted(-3, -3, 3, 3).contains(pos)
            self.drag = {"kind": "ghostmove" if on_it else "ghostpan", "start": pos, "vstart": e.position(),
                         "moved": False, "orig": QPointF(t.ghost_pos)}
            return
        if t.tool == "paste":
            t.paste_at(pos, keep=shift)
            return
        if t.tool == "free":
            t.add_free_pin(pos)
            return
        if t.tool == "calib":
            t.calib_click(pos)
            return
        if t.tool == "net":
            if pin:
                if mods & Qt.AltModifier:
                    t.pick_net(pin.pin)
                elif shift:
                    t.assign_net(pin.comp, pin.pin, "")
                elif ctrl:
                    t.set_highlight(pin.pin["net"] or None)
                else:
                    t.assign_current(pin.comp, pin.pin)
                return
            self.start_pan(e)
            return
        # herramienta seleccionar / mover
        if comp and (shift or ctrl):          # Shift agrega · Ctrl agrega o saca
            cid = comp.comp["id"]
            if ctrl:
                t.toggle_sel(cid)
            else:
                t.add_sel(cid)
            return
        if pin and not t.is_sel(pin.comp["id"]) or pin and len(t.sel_ids) <= 1:
            t.select(pin.comp["id"], pin.pin["id"])
            self.drag = {"kind": "pin", "items": [pin], "start": pos, "vstart": e.position(),
                         "orig": [(pin.pin["x"], pin.pin["y"])], "before": json.dumps(t.project), "moved": False,
                         "comp": pin.parentItem()}
            return
        hit = t.route_hit(pos, self.zoom, self.face) if not pin else None
        if hit and not comp:   # arrastrar un punto de quiebre o crear uno nuevo arrastrando la línea
            kind, key, idx = hit
            self.drag = {"kind": "bend" if kind == "bend" else "newbend", "key": key, "idx": idx, "start": pos,
                         "vstart": e.position(), "before": json.dumps(t.project), "moved": False}
            return
        if comp or pin:
            cid = (comp or pin.parentItem()).comp["id"]
            if not t.is_sel(cid):
                t.select(cid)
            else:
                t.set_primary(cid)
            group = [t.items[i] for i in t.sel_ids if i in t.items]
            self.drag = {"kind": "comp", "start": pos, "vstart": e.position(), "before": json.dumps(t.project),
                         "group": [(it, [(q["x"], q["y"]) for q in it.comp["pins"]]) for it in group],
                         "moved": False}
            return
        if hit:
            kind, key, idx = hit
            self.drag = {"kind": "bend" if kind == "bend" else "newbend", "key": key, "idx": idx, "start": pos,
                         "vstart": e.position(), "before": json.dumps(t.project), "moved": False}
            return
        # lugar vacío: recuadro de selección (→ lo que entra completo · ← lo que toca)
        self.drag = {"kind": "box", "start": pos, "vstart": e.position(), "shift": shift, "ctrl": ctrl,
                     "moved": False}

    def mouseMoveEvent(self, e):
        t = self.tab
        pos = self.mapToScene(e.position().toPoint())
        rp = getattr(self, "_rpress", None)
        if rp is not None and e.buttons() & Qt.RightButton:
            if (e.position() - rp[0]).manhattanLength() > 5:
                self._rpress = None
                self.start_pan(e)
            return
        if self.drag:
            d = self.drag
            if not d["moved"] and (e.position() - d["vstart"]).manhattanLength() < 4:
                return
            d["moved"] = True
            if d["kind"] in ("calibpan", "ghostpan"):
                self.drag = None
                self.start_pan(e)
                return
            if d["kind"] == "ghostmove":
                t.ghost_pos = d["orig"] + (pos - d["start"])
                t.move_ghost(t.ghost_pos)
                return
            if d["kind"] == "calibref":
                t.calib_pos = d["orig"] + (pos - d["start"])
                t.move_calib_ref()
                return
            if d["kind"] == "box":
                t.update_box(d["start"], pos)
                return
            if d["kind"] in ("bend", "newbend"):
                routes = t.project["routes"]
                if d["kind"] == "newbend":
                    routes.setdefault(d["key"], []).insert(d["idx"], [pos.x(), pos.y()])
                    d["kind"] = "bend"
                routes[d["key"]][d["idx"]] = [pos.x(), pos.y()]
                t.update_ratsnest()
                return
            dx, dy = pos.x() - d["start"].x(), pos.y() - d["start"].y()
            if d["kind"] == "pin":
                q = d["items"][0].pin
                q["x"], q["y"] = d["orig"][0][0] + dx, d["orig"][0][1] + dy
                d["comp"].update_geometry()
            else:
                for it, orig in d["group"]:
                    for q, (ox, oy) in zip(it.comp["pins"], orig):
                        q["x"], q["y"] = ox + dx, oy + dy
                    it.update_geometry()
            return
        t.last_pos = pos
        t.set_cursor(self, pos)
        if t.tool == "place" and not t.ghost_placed:
            t.move_ghost(pos)
        elif t.tool == "calibpkg" and not t.calib_placed:
            t.calib_pos = pos
            t.move_calib_ref()
        elif t.tool == "paste":
            t.move_paste(pos)
        elif t.tool == "calib":
            t.calib_move(pos)
        elif t.tool == "free":
            t.move_free_cursor(pos)
        elif self._pan is None:
            pin, comp = self.hit(e.position())
            if pin:
                q = pin.pin
                t.app.status(f"{pin.comp['ref']} pin {q['num']}{' (' + q['name'] + ')' if q['name'] else ''}"
                             f" → {q['net'] or 'sin nodo'}")
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        rp = getattr(self, "_rpress", None)
        if e.button() == Qt.RightButton and rp is not None:
            self._rpress = None
            self.right_click(rp[1], rp[2], rp[0])
            return
        if self.drag:
            d, self.drag = self.drag, None
            if d["kind"] == "calibref":
                return
            if d["kind"] == "calibpan":
                t = self.tab
                t.calib_pos = self.mapToScene(e.position().toPoint())
                t.move_calib_ref()
                return
            if d["kind"] == "ghostmove":
                return
            if d["kind"] == "ghostpan":       # clic en vacío: lo trae acá
                self.tab.drop_ghost(self.mapToScene(e.position().toPoint()))
                return
            if d["kind"] == "box":
                self.tab.finish_box(d, self.mapToScene(e.position().toPoint()))
                return
            if d["moved"]:
                self.tab.app.push_undo(d["before"])
                self.tab.changed(scene=False)
                self.tab.update_ratsnest()
            return
        super().mouseReleaseEvent(e)

    def right_click(self, pos, gpos, vpos):
        t = self.tab
        pin, comp = self.hit(vpos)
        if t.tool == "free":
            t.finish_free()
        elif t.tool in ("place", "calib", "paste", "calibpkg", "net"):
            t.set_tool("select")
        elif pin:
            t.pin_menu(pin.comp, pin.pin, gpos)
        elif t.route_hit(pos, self.zoom, self.face):
            t.route_menu(pos, gpos, self.zoom, self.face)
        elif comp:
            if not t.is_sel(comp.comp["id"]):
                t.select(comp.comp["id"])
            t.comp_menu(comp.comp, gpos, pos)
        else:
            t.empty_menu(pos, gpos)

    def mouseDoubleClickEvent(self, e):
        t = self.tab
        pin, comp = self.hit(e.position())
        pos = self.mapToScene(e.position().toPoint())
        if t.tool == "place" and e.button() == Qt.LeftButton:
            if not t.ghost_placed:
                t.drop_ghost(pos)
            t.commit_ghost()
            return
        if t.tool not in ("select", "net"):
            return
        if pin:
            t.edit_pin(pin.comp, pin.pin)
            return
        hit = t.route_hit(pos, self.zoom, self.face)
        if hit and hit[0] == "bend":
            t.remove_bend(hit[1], hit[2])
        elif comp:
            t.focus_props()

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        mods = e.modifiers()
        if self.tab.panel_wheel(d, mods):
            return
        if mods & Qt.ControlModifier and self.tab.scale_selected(1.0012 ** d):
            return
        if mods & Qt.ShiftModifier and self.tab.rotate_selected(5 if d > 0 else -5):
            return
        super().wheelEvent(e)

    def keyPressEvent(self, e):
        t = self.tab
        k = e.key()
        if k == Qt.Key_Escape:
            if t.tool == "free":
                t.finish_free()
            elif t.tool == "place" and t.ghost_placed:
                t.ghost_placed = False
                t.move_ghost(t.last_pos)
                t.update_hint()
            elif t.tool != "select" or t.edit_id:
                t.set_tool("select")
                t.close_edit()
            else:
                t.select(None)
                t.set_highlight(None)
        elif k in (Qt.Key_Return, Qt.Key_Enter) and t.tool == "free":
            t.finish_free()
        elif k in (Qt.Key_Return, Qt.Key_Enter) and t.tool == "calibpkg":
            t.do_calibrate()
        elif k in (Qt.Key_Return, Qt.Key_Enter) and t.tool == "place":
            t.commit_ghost()
        elif k in (Qt.Key_Delete, Qt.Key_Backspace):
            t.delete_selected()
        else:
            super().keyPressEvent(e)


# ===================================================================== diálogos

class AddComponentDialog(QDialog):
    def __init__(self, parent, project, ppm, side):
        super().__init__(parent)
        self.setWindowTitle("Agregar componente")
        self.project, self.ppm = project, ppm
        self.unit = " mm" if ppm else " px"
        form = QFormLayout(self)
        self.kind = QComboBox()
        for cat, names in M.KIND_GROUPS:
            self.kind.addItem(f"── {cat} ──")
            self.kind.model().item(self.kind.count() - 1).setEnabled(False)
            for k in (k for k in M.KINDS if k[0] in names):
                self.kind.addItem(f"{k[0]} ({k[1]})", (k[1], k[2], k[3], k[0], k[4]))
        self.kind.setCurrentIndex(1)
        self.kind.setMaxVisibleItems(25)
        self.ref = QLineEdit()
        self.name = QLineEdit()
        self.name.setPlaceholderText("ej.: LM358, BC547, 1N4007 (opcional)")
        self.value = QLineEdit()
        self.value.setPlaceholderText("ej.: 10k, 100nF, 5V (opcional)")
        self.package = QComboBox()
        self.package.setEditable(True)
        self.package.addItems([""] + M.PACKAGES)
        self.side = QComboBox()
        for k, txt in M.SIDES:
            self.side.addItem(txt, k)
        self.side.setCurrentIndex(self.side.findData(side))
        self.tpl = QComboBox()
        for k, txt in M.TEMPLATES:
            self.tpl.addItem(txt, k)
        self.count = QSpinBox()
        self.count.setRange(1, 1024)
        self.cols = QSpinBox()
        self.cols.setRange(1, 64)
        self.cols.setValue(4)
        self.pitch = QDoubleSpinBox()
        self.span = QDoubleSpinBox()
        self.size = QDoubleSpinBox()
        for s in (self.pitch, self.span, self.size):
            s.setDecimals(2 if ppm else 0)
            s.setRange(0.1 if ppm else 2, 500 if ppm else 5000)
            s.setSuffix(self.unit)
        self.preview = TemplatePreview()
        self.notes = QLineEdit()
        form.addRow("Tipo:", self.kind)
        form.addRow("Referencia:", self.ref)
        form.addRow("Componente / modelo:", self.name)
        form.addRow("Valor:", self.value)
        form.addRow("Encapsulado:", self.package)
        form.addRow("Montaje / cara:", self.side)
        form.addRow(QLabel("<b>Pines</b>"))
        form.addRow("Disposición:", self.tpl)
        form.addRow("Cantidad de pines:", self.count)
        self.cols_row = QLabel("Columnas:")
        form.addRow(self.cols_row, self.cols)
        form.addRow("Paso entre pines:", self.pitch)
        self.span_lbl = QLabel("Separación:")
        form.addRow(self.span_lbl, self.span)
        form.addRow("Tamaño del pin:", self.size)
        src = parent.app.scale_source() if hasattr(parent, "app") else None
        scale = QLabel(f"Escala {src}: {ppm:.2f} px/mm. Si ves que no coincide, usá «Calibrar escala» o ajustalo "
                       "después con Ctrl + rueda." if ppm else
                       "⚠ Sin escala: las medidas van en píxeles. Para trabajar en mm usá «Calibrar escala» "
                       "(2 clics sobre una distancia conocida).")
        scale.setWordWrap(True)
        scale.setStyleSheet("color:#999" if ppm else "color:#FFB74D")
        form.addRow(scale)
        form.addRow(self.preview)
        form.addRow("Notas:", self.notes)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Ubicar en la placa")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.kind.currentIndexChanged.connect(self.on_kind)
        self.tpl.currentIndexChanged.connect(self.on_tpl)
        for w in (self.count, self.cols, self.pitch, self.span, self.size):
            w.valueChanged.connect(self.update_preview)
        self.base_pitch = 2.54 if ppm else max(14.0, (project["board"]["w"] or 1600) / 70)
        self.on_kind()

    def mm(self, v):
        """Valor en las unidades del diálogo."""
        return v if self.ppm else v / 2.54 * self.base_pitch

    def on_kind(self):
        prefix, tpl, n = self.kind.currentData()[:3]
        self.ref.setText(M.next_ref(self.project, prefix))
        self.tpl.blockSignals(True)
        self.tpl.setCurrentIndex(self.tpl.findData(tpl))
        self.tpl.blockSignals(False)
        self.count.setValue(n)
        self.on_tpl()

    def on_tpl(self):
        tpl = self.tpl.currentData()
        fixed = {"two": 2, "three": 3, "sot23": 3}
        self.count.setEnabled(tpl not in fixed and tpl != "free")
        if tpl in fixed:
            self.count.setValue(fixed[tpl])
        n = self.count.value()
        self.pitch.setValue(self.mm({"sot23": 0.95}.get(tpl, 2.54 if tpl != "quad" or n < 64 else 0.8)))
        span = {"two": 10.16, "sot23": 2.2, "header2": 2.54, "dual": 7.62,
                "quad": (max(1, n // 4) + 1) * 2.54 * (1 if n < 64 else 0.315)}.get(tpl, 2.54)
        self.span.setValue(self.mm(span))
        self.size.setValue(self.mm(1.6 if tpl != "quad" or n < 64 else 0.6))
        self.cols.setVisible(tpl == "grid")
        self.cols_row.setVisible(tpl == "grid")
        has_span = tpl in ("two", "sot23", "header2", "dual", "quad")
        self.span.setVisible(has_span)
        self.span_lbl.setVisible(has_span)
        self.span_lbl.setText({"two": "Distancia entre los 2 pines:", "dual": "Distancia entre filas:",
                               "header2": "Distancia entre filas:", "quad": "Distancia entre lados opuestos:",
                               "sot23": "Distancia entre filas:"}.get(tpl, "Separación:"))
        self.update_preview()

    def px(self, v):
        return v * self.ppm if self.ppm else v

    def pins(self):
        tpl = self.tpl.currentData()
        if tpl == "free":
            return []
        return M.template_pins(tpl, self.count.value(), self.px(self.pitch.value()), self.px(self.span.value()),
                               self.cols.value())

    def update_preview(self):
        self.preview.set_pins(self.pins(), self.px(self.size.value()))

    def component(self):
        c = M.new_component(self.ref.text().strip() or "X?", self.side.currentData())
        c.update(name=self.name.text().strip(), value=self.value.text().strip(),
                 package=self.package.currentText().strip(), notes=self.notes.text().strip(),
                 pin_size=self.px(self.size.value()))
        c["pins"] = [M.new_pin(num, dx, dy) for num, dx, dy in self.pins()]
        kd = self.kind.currentData()
        if kd:
            c["kind"] = kd[3]
            if self.tpl.currentData() != "free":
                c["symbol"] = M.kind_symbol(kd[4], len(c["pins"]))
                c["pinmap"] = M.default_pinmap(c["symbol"], c["pins"])
            elif not kd[4]:
                c["symbol"] = ""
        return c, self.tpl.currentData() == "free"


class PinDialog(QDialog):
    """Datos de un pin: número, nombre y nodo, con los demás pines de ese nodo a la vista."""

    def __init__(self, parent, project, comp, pin):
        super().__init__(parent)
        self.project, self.pin = project, pin
        desc = " · ".join(x for x in (comp["name"], comp["value"], comp["package"]) if x)
        self.setWindowTitle(f"{comp['ref']} · pin {pin['num']}")
        form = QFormLayout(self)
        form.addRow(QLabel(f"<b>{comp['ref']}</b> {desc}"))
        self.num = QLineEdit(pin["num"])
        self.name = QLineEdit(pin["name"])
        self.name.setPlaceholderText("ej.: VCC, OUT, B, GATE (opcional)")
        self.net = QComboBox()
        self.net.setEditable(True)
        nets = M.all_nets(project)
        self.net.addItems([""] + nets + [n for n in M.COMMON_NETS if n not in nets] +
                          [M.next_node_name(project)])
        self.net.setCurrentText(pin["net"])
        self.net.lineEdit().setPlaceholderText("sin nodo — escribí o elegí uno")
        self.members = QLabel()
        self.members.setWordWrap(True)
        self.members.setStyleSheet("color:#aaa")
        self.members.setMinimumWidth(320)
        form.addRow("Número:", self.num)
        form.addRow("Nombre:", self.name)
        form.addRow("Nodo:", self.net)
        form.addRow(self.members)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.net.currentTextChanged.connect(self.show_members)
        self.show_members()
        self.net.setFocus()
        self.net.lineEdit().selectAll()

    def show_members(self):
        net = self.net.currentText().strip()
        if not net:
            self.members.setText("Sin nodo.")
            return
        others = [f"{c['ref']}-{q['num']}" + (f" ({q['name']})" if q["name"] else "")
                  for c, q in M.pins_by_net(self.project).get(net, []) if q["id"] != self.pin["id"]]
        self.members.setText(f"Otros pines en «{net}»: " + (", ".join(others) if others else "ninguno (nodo nuevo)"))

    def values(self):
        return self.num.text().strip() or self.pin["num"], self.name.text().strip(), self.net.currentText().strip()


class BendItem(QGraphicsRectItem):
    def __init__(self, color, hide=()):
        super().__init__(-4, -4, 8, 8)
        self.hide_faces = set(hide)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        self.setBrush(QColor(color))
        self.setPen(QPen(QColor("#000"), 1))
        self.setZValue(9)

    def paint(self, painter, option, widget=None):
        if view_face(widget) not in self.hide_faces:
            super().paint(painter, option, widget)


class RatsItem(QGraphicsItem):
    """Conexiones de un nodo; cada tramo se dibuja solo en las caras donde se ven sus dos pines."""

    def __init__(self, edges, pen):
        super().__init__()
        self.edges, self.pen = edges, pen
        self.setZValue(5)
        xs = [p.x() for pts, _ in edges for p in pts]
        ys = [p.y() for pts, _ in edges for p in pts]
        self.br = QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)).adjusted(-3, -3, 3, 3) \
            if xs else QRectF()

    def boundingRect(self):
        return self.br

    def paint(self, painter, option, widget=None):
        face = view_face(widget)
        painter.setPen(self.pen)
        for pts, hide in self.edges:
            if face not in hide:
                painter.drawPolyline(QPolygonF(pts))


def seg_dist(p, a, b):
    ax, ay, bx, by = a.x(), a.y(), b.x(), b.y()
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0.0, min(1.0, ((p.x() - ax) * dx + (p.y() - ay) * dy) / L))
    return math.hypot(p.x() - (ax + t * dx), p.y() - (ay + t * dy))


class TemplatePreview(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(150)
        self.pins, self.size = [], 10

    def set_pins(self, pins, size):
        self.pins, self.size = pins, size
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#16301f"))
        if not self.pins:
            p.setPen(QColor("#aaa"))
            p.drawText(self.rect(), Qt.AlignCenter, "Los pines se marcan con clics sobre la placa")
            return
        xs = [x for _, x, _ in self.pins]
        ys = [y for _, _, y in self.pins]
        w = max(xs) - min(xs) + self.size * 2
        h = max(ys) - min(ys) + self.size * 2
        s = min((self.width() - 20) / max(w, 1), (self.height() - 20) / max(h, 1), 3)
        p.translate(self.width() / 2, self.height() / 2)
        r = max(3, self.size / 2 * s)
        f = QFont("Segoe UI")
        f.setPixelSize(max(6, int(r * 1.1)))
        p.setFont(f)
        for i, (num, x, y) in enumerate(self.pins):
            c = QPointF(x * s, y * s)
            p.setPen(QPen(QColor("#fff"), 1))
            p.setBrush(QColor("#c9a227"))
            if i == 0 and len(self.pins) > 1:
                p.drawRect(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r))
            else:
                p.drawEllipse(c, r, r)
            p.setPen(QColor("#000"))
            p.drawText(QRectF(c.x() - r * 2, c.y() - r, 4 * r, 2 * r), Qt.AlignCenter, num)


# ===================================================================== pestaña

class OverlayButton(QToolButton):
    """Botón con una etiqueta encima del mismo tamaño (para texto con colores)."""

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for lbl in self.findChildren(QLabel):
            lbl.setGeometry(self.rect())


class BoardTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.view_mode = "top"
        self.tool = "select"
        self.current_net = ""
        self.highlight_net = None
        self.sel_ids = set()            # componentes seleccionados (sel_comp = el principal, el del panel)
        self._sel_comp = None
        self.sel_pin = None
        self.place_calib = False        # calibrando con un encapsulado de referencia (herramienta calibpkg)
        self.calib_item = None          # el encapsulado de referencia (no es un componente)
        self.calib_pos = QPointF(0, 0)
        self.calib_placed = False       # ya se dejó la referencia (antes sigue al mouse)
        self.ghost_placed = False       # colocando: el componente quedó quieto para ajustarlo (antes sigue al mouse)
        self.ghost_pos = QPointF(0, 0)
        self.calib_base = None
        self.pstate = None              # lo último elegido para colocar (tipo, encapsulado, medidas)
        self.clip = []                  # componentes copiados (relativos a su centro)
        self.paste_comps = []
        self.paste_items = []
        self.box_item = None
        self.free_cursor = None
        self.edit_id = None             # componente cuyas medidas se ajustan en el panel
        self.show_ratsnest = True
        self.show_net_names = True
        self.route_geo = []
        self.pm_top = self.pm_bot = None
        self.cursor_pos = self.cursor_view = None
        self._syncing = False
        self._cursor_timer = None
        self.last_pos = QPointF(0, 0)
        self.calib_start = None
        self.calib_line = None
        self._building = False
        self.items = {}
        self.ghost = None
        self.ghost_comp = None
        self.free_comp = None
        self.ratsnest = []
        self.last_side = "TH"
        self.build()

    @property
    def project(self):
        return self.app.project

    @property
    def sel_comp(self):
        return self._sel_comp

    @sel_comp.setter
    def sel_comp(self, cid):
        """Elegir un solo componente (o ninguno)."""
        self._sel_comp = cid
        self.sel_ids = {cid} if cid else set()

    # ------------------------------------------------------------ interfaz
    def build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        tb = QToolBar()
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        lay.addWidget(tb)
        self.toolbar = tb

        def act(text, slot, key=None, tip=None, checkable=False):
            a = QAction(text, self)
            a.setCheckable(checkable)
            a.triggered.connect(slot)
            if key:
                a.setShortcut(QKeySequence(key))
                a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
                self.addAction(a)
            if tip:
                a.setToolTip(f"{tip} ({key})" if key else tip)
            return a

        tb.addWidget(QLabel(" Vista: "))
        g = QActionGroup(self)
        self.a_views = {}
        for mode, txt, key, tip in (("top", "Sup.", "1", "Cara superior"), ("bottom", "Inf.", "2", "Cara inferior"),
                                    ("side", "Par", "3", "Las dos caras lado a lado"),
                                    ("both", "Transparencia", "4", "Las dos caras superpuestas")):
            a = act(txt, lambda _=False, m=mode: self.set_view(m), key, tip, checkable=True)
            g.addAction(a)
            tb.addAction(a)
            self.a_views[mode] = a
        self.a_views["top"].setChecked(True)
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.setFixedWidth(100)
        self.opacity.setToolTip("Mezcla entre las dos caras (vista doble faz)")
        self.opacity.sliderMoved.connect(self.show_mix_tip)
        self.opacity.sliderPressed.connect(lambda: self.show_mix_tip(self.opacity.value()))
        tb.addWidget(self.opacity)
        self.a_swap = act("⇅", lambda: self.app.set_overlay(swap=True), None,
                          "Invertir caras: cambia cuál lleva el porcentaje de la mezcla")
        tb.addAction(self.a_swap)
        # miniaturas: sin botón; se esconden arrastrando el divisor a la derecha y vuelven con «◀»
        self.a_minis = act("Miniaturas", lambda: self.set_view(self.view_mode), None,
                           "Las dos caras en chico al costado, mostrando en tiempo real lo que marcás", True)
        self.a_minis.setChecked(True)
        tb.addSeparator()
        g = QActionGroup(self)
        g.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)
        self.a_select = act("Seleccionar", lambda: self.set_tool("select"), "V",
                            "Mover componentes o pines sueltos", True)
        self.a_net = act("Asignar nodos", lambda: self.set_tool("net"), "N",
                         "Clic en un pin: le asigna el nodo actual · Shift+clic: lo quita · Alt+clic: toma su nodo"
                         " · Ctrl+clic: resalta su nodo", True)
        # sin botones: seleccionar es lo normal (Esc o clic derecho vuelve) y para asignar nodos se elige uno
        # en la lista «Nodos» de la derecha
        for a in (self.a_select, self.a_net):
            g.addAction(a)
        self.a_select.setChecked(True)
        self.net_combo = QComboBox(self)        # sin mostrar: sigue el nodo actual
        self.net_combo.hide()
        # sin botón «+ Nodo»: los nodos se crean en la lista de abajo («Nuevo») o con Ctrl+N
        act("+ Nodo", self.new_auto_net, "Ctrl+N")
        tb.addSeparator()
        BTN = ('QToolButton{background:#3a3f48; color:#eee; border:1px solid #6a7382; border-radius:4px; padding:3px 10px;\n font-weight:bold} QToolButton:hover{background:#4a515c; border-color:#8a94a5}\n QToolButton:pressed{background:#2e333a} QToolButton::menu-indicator{image:none}')
        self.a_add = act("+ Componente", lambda: self.add_component(), "A",
                         "Colocar un componente: arranca con el último tipo, encapsulado y medidas que usaste")
        add_btn = QToolButton()
        add_btn.setDefaultAction(self.a_add)
        add_btn.setStyleSheet(BTN)
        tb.addWidget(add_btn)
        tb.addWidget(QLabel("  "))
        self.a_calib_pkg = act("Con un encapsulado estándar (1206, SOIC, TO-220…)", self.start_calib_pkg,
                               "Shift+K", "Calzar un encapsulado de medidas conocidas sobre uno de la placa")
        self.a_calib_2 = act("Midiendo una distancia conocida (2 clics)", self.start_calib, "K",
                             "Clic en dos puntos de distancia conocida (ej. dos pines vecinos de un integrado = 2,54 mm)")
        calib_btn = OverlayButton()
        calib_btn.setText("Calibrar ▾")
        calib_btn.setToolTip("Calibrar la escala de la placa (px por mm)")
        calib_btn.setStyleSheet(BTN)
        # el texto va en una etiqueta encima (para poner «(Sin calibrar)» en rojo); el del botón queda invisible
        # pero le da el tamaño
        self.calib_btn = calib_btn
        self.calib_lbl = QLabel(calib_btn)
        self.calib_lbl.setAlignment(Qt.AlignCenter)
        self.calib_lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.calib_lbl.setStyleSheet("color:#eee; font-weight:bold; background:transparent")
        calib_btn.setPopupMode(QToolButton.InstantPopup)
        cm = QMenu(calib_btn)
        cm.addAction(self.a_calib_pkg)
        cm.addAction(self.a_calib_2)
        calib_btn.setMenu(cm)
        tb.addWidget(calib_btn)
        self.update_calib_btn()
        self.a_rats = act("Conexiones", self.toggle_rats, None, "Líneas entre pines del mismo nodo", True)
        self.a_rats.setChecked(True)
        self.a_names = act("Nodos en pines", self.toggle_names, None, "Mostrar en chiquito el nodo de cada pin",
                           True)
        self.a_names.setChecked(True)
        # «Conexiones» y «Nodos en pines» se manejan desde «Capas»; «Ver toda la placa» con F o el clic derecho
        act("Ajustar", self.fit_all, "F", "Ver toda la placa")
        # atajos sin botón
        act("Rotar", lambda: self.rotate_key(), "R")
        act("Espejar", self.mirror_key, "M")
        act("Duplicar", self.duplicate_selected, "Ctrl+D")
        act("Copiar", self.copy_sel, "Ctrl+C")
        act("Cortar", self.cut_sel, "Ctrl+X")
        act("Pegar", self.paste, "Ctrl+V")
        act("Seleccionar todo", self.select_all, "Ctrl+A")
        act("Medidas", self.edit_geometry, "E")

        split = QSplitter(Qt.Horizontal)
        lay.addWidget(split, 1)
        # izquierda: lista de componentes
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(4, 4, 4, 4)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Buscar componente o nodo…")
        ll.addWidget(self.filter)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Componente / pin", "Nodo"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.left_tabs = QTabWidget()
        self.left_tabs.addTab(self.tree, "Componentes")
        self.left_tabs.addTab(self.build_layers(), "Capas")
        ll.addWidget(self.left_tabs, 1)
        self.count_lbl = QLabel()
        self.count_lbl.setStyleSheet("color:#999")
        ll.addWidget(self.count_lbl)
        split.addWidget(left)
        self.left_panel = left
        # centro
        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(0, 0, 0, 0)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("background:#2a2d33; color:#ddd; padding:5px; border-radius:3px")
        cl.addWidget(self.hint)
        self.hint.hide()          # sin la nota de controles: las acciones están en el clic derecho
        # una sola escena (los mismos componentes) vista desde varias vistas, cada una con su cara de fondo
        self.scene = QGraphicsScene()
        self.scene.setItemIndexMethod(QGraphicsScene.NoIndex)
        self.view = BoardView(self, self.scene, "top")
        self.view2 = BoardView(self, self.scene, "bottom")
        self.mini_top = BoardView(self, self.scene, "top", mini=True)
        self.mini_bot = BoardView(self, self.scene, "bottom", mini=True)
        self.scene.setParent(self)
        self.pane_split = QSplitter(Qt.Horizontal)
        self.pane_split.addWidget(self.view)
        self.pane_split.addWidget(self.view2)
        self.mini_box = QSplitter(Qt.Vertical)
        self.mini_box.addWidget(self.mini_top)
        self.mini_box.addWidget(self.mini_bot)
        self.mini_box.setMinimumWidth(200)
        self.center_split = QSplitter(Qt.Horizontal)
        self.center_split.addWidget(self.pane_split)
        self.center_split.addWidget(self.mini_box)
        self.center_split.setStretchFactor(0, 1)
        self.center_split.setSizes([900, 300])
        self.center_split.setCollapsible(0, False)
        self.center_split.setCollapsible(1, True)
        self.center_split.splitterMoved.connect(lambda *_: self.on_minis_moved())
        cl.addWidget(self.center_split, 1)
        # escondidas las miniaturas (divisor arrastrado a la derecha): un botoncito en el borde las trae
        self.minis_btn = QToolButton(self.view)
        self.minis_btn.setText("◀")
        self.minis_btn.setToolTip("Mostrar las miniaturas de las dos caras")
        self.minis_btn.setStyleSheet("QToolButton{background:rgba(40,44,52,220); color:#ddd; border:1px solid #5a6270;"
                                     " border-radius:3px; padding:6px 3px}")
        self.minis_btn.clicked.connect(self.show_minis)
        self.minis_btn.hide()
        split.addWidget(center)
        self.view2.hide()
        # derecha: propiedades + nodos
        right = QSplitter(Qt.Vertical)
        props = QGroupBox("Componente seleccionado")
        pl = QVBoxLayout(props)
        pl.setContentsMargins(4, 6, 4, 4)
        feat = QGroupBox("Características")
        form = QFormLayout(feat)
        form.setContentsMargins(6, 4, 6, 4)
        self.p_ref = QLineEdit()
        self.p_name = QLineEdit()
        self.p_value = QLineEdit()
        self.p_pkg = QComboBox()
        self.p_pkg.setEditable(True)
        self.p_pkg.addItems([""] + M.PACKAGES)
        self.p_side = QComboBox()
        for k, txt in M.SIDES:
            self.p_side.addItem(txt, k)
        self.p_size = QDoubleSpinBox()
        self.p_size.setRange(1, 500)
        self.p_size.setDecimals(1)
        self.p_size.setSuffix(" px")
        self.p_notes = QLineEdit()
        form.addRow("Referencia:", self.p_ref)
        form.addRow("Componente:", self.p_name)
        form.addRow("Valor:", self.p_value)
        form.addRow("Encapsulado:", self.p_pkg)
        form.addRow("Montaje:", self.p_side)
        form.addRow("Tamaño pin:", self.p_size)
        form.addRow("Notas:", self.p_notes)
        pl.addWidget(feat)
        pinbox = QGroupBox("Pines")
        pb = QVBoxLayout(pinbox)
        pb.setContentsMargins(6, 4, 6, 4)
        self.pin_title = QLabel("Pin seleccionado (ninguno)")
        self.pin_title.setStyleSheet("color:#bbb")
        pb.addWidget(self.pin_title)
        self.pin_row = QWidget()
        row = QHBoxLayout(self.pin_row)
        row.setContentsMargins(0, 0, 0, 0)
        self.s_num = QLineEdit()
        self.s_num.setFixedWidth(54)
        self.s_num.setPlaceholderText("Nº")
        self.s_name = QLineEdit()
        self.s_name.setPlaceholderText("nombre")
        self.s_net = QComboBox()
        self.s_net.setEditable(True)
        self.s_net.setMinimumWidth(120)
        self.s_net.lineEdit().setPlaceholderText("nodo")
        row.addWidget(self.s_num)
        row.addWidget(self.s_name, 1)
        row.addWidget(self.s_net, 1)
        pb.addWidget(self.pin_row)
        self.s_info = QLabel()
        self.s_info.setWordWrap(True)
        self.s_info.setStyleSheet("color:#999")
        pb.addWidget(self.s_info)
        self.pinbox = pinbox
        pl.addWidget(pinbox, 1)
        self.pins_table = QTableWidget(0, 3)
        self.pins_table.setHorizontalHeaderLabels(["Nº", "Nombre del pin", "Nodo"])
        self.pins_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.pins_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.pins_table.verticalHeader().hide()
        self.pins_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.pins_table.setSelectionMode(QAbstractItemView.SingleSelection)
        pb.addWidget(self.pins_table, 1)
        # las acciones del componente (dimensiones, rotar, espejar…) están en el clic derecho
        self.b_clear = QToolButton()
        self.b_clear.setText("Limpiar pines ▾")
        self.b_clear.setToolTip("Borrar de una vez los nodos o los nombres de los pines de lo seleccionado")
        self.b_clear.setPopupMode(QToolButton.InstantPopup)
        self.b_clear.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.b_clear.setMenu(self.clear_menu(QMenu(self.b_clear)))
        pb.addWidget(self.b_clear)
        self.props = props
        self.panel = PlacePanel(self, self.view)
        self.panel.hide()
        self.panel.changed.connect(self.on_panel)
        self.panel.finished.connect(self.close_edit)
        self.panel.calibrate.connect(self.do_calibrate)
        self.panel.place.connect(self.commit_ghost)
        right.addWidget(props)
        nets = QGroupBox("Nodos")
        nl = QVBoxLayout(nets)
        self.net_list = QListWidget()
        nl.addWidget(self.net_list, 1)
        row = QHBoxLayout()
        for txt, fn in (("Nuevo", self.new_named_net), ("Renombrar", self.rename_net),
                        ("Color", self.color_net), ("Eliminar", self.delete_net)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        nl.addLayout(row)
        right.addWidget(nets)
        self.props_box, self.nets_box, self.right_split = props, nets, right
        right.setSizes([480, 300])
        right.setMinimumWidth(330)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([250, 900, 360])

        # señales
        self.opacity.valueChanged.connect(lambda v: self.app.set_overlay(mix=v))
        self.net_combo.currentIndexChanged.connect(self.on_net_combo)
        self.filter.textChanged.connect(self.refresh_tree)
        self.tree.itemClicked.connect(self.on_tree)
        self.tree.itemDoubleClicked.connect(self.on_tree_double)
        for w in (self.p_ref, self.p_name, self.p_value, self.p_notes):
            w.editingFinished.connect(self.on_props)
        self.p_pkg.lineEdit().editingFinished.connect(self.on_props)
        self.p_pkg.activated.connect(lambda _: self.on_props())
        self.p_side.activated.connect(lambda _: self.on_props())
        self.p_size.editingFinished.connect(self.on_props)
        self.s_num.editingFinished.connect(self.on_pin_panel)
        self.s_name.editingFinished.connect(self.on_pin_panel)
        self.s_net.lineEdit().editingFinished.connect(self.on_pin_panel)
        self.s_net.activated.connect(lambda _: self.on_pin_panel())
        self.pins_table.itemChanged.connect(self.on_pin_cell)
        self.pins_table.itemSelectionChanged.connect(self.on_pin_row)
        self.net_list.itemClicked.connect(self.on_net_list)
        self.net_list.setToolTip("Clic en un nodo: asignarlo haciendo clic en los pines (Esc o clic derecho en la "
                                 "placa termina) · doble clic: renombrar")
        self.net_list.itemDoubleClicked.connect(lambda _: self.rename_net())
        self.update_hint()

    # ------------------------------------------------------------ capas
    LAYERS = (
        ("Fotos", (("img_top", "Foto cara superior"), ("img_bot", "Foto cara inferior"))),
        ("Componentes por montaje", (("TH", "Pasantes (TH)"), ("TOP", "SMD cara superior"),
                                     ("BOTTOM", "SMD cara inferior"))),
        ("Elementos", (("bodies", "Contorno de los componentes"), ("refs", "Referencias y valores"),
                       ("symbol", "Símbolo (R, C, diodos, transistores…)"),
                       ("pins", "Pines"), ("pin_nums", "Números de pin"), ("net_names", "Nodos en pines"),
                       ("rats", "Conexiones entre pines"), ("bends", "Puntos de quiebre"))),
    )

    def build_layers(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 0)
        self.layer_tree = QTreeWidget()
        self.layer_tree.setHeaderLabels(["Capa", "Cant."])
        self.layer_tree.header().setStretchLastSection(False)
        self.layer_tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.layer_tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.layer_tree.setToolTip("Tildá o destildá para ver u ocultar. Lo oculto no se puede tocar con el mouse "
                                   "y sus conexiones tampoco se dibujan.")
        self.layer_tree.itemChanged.connect(self.on_layer_item)
        self.layer_tree.itemDoubleClicked.connect(self.on_layer_double)
        lay.addWidget(self.layer_tree, 1)
        row = QHBoxLayout()
        for txt, fn, tip in (("Mostrar todo", self.show_all_layers, "Vuelve a mostrar todas las capas y tipos"),
                             ("Solo el tipo elegido", self.solo_kind,
                              "Deja visible únicamente el tipo de componente marcado en la lista "
                              "(también con doble clic sobre el tipo)")):
            b = QPushButton(txt)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        note = QLabel("Doble clic en un tipo: ver solo ese tipo.")
        note.setStyleSheet("color:#888")
        lay.addWidget(note)
        return w

    def layers_state(self):
        return self.project.setdefault("layers", {})

    def layer(self, k):
        return self.layers_state().get(k, True) is not False

    def kind_of(self, c):
        k = c.get("kind") or ""
        if k:
            return k
        pre = M.ref_prefix(c["ref"])        # sin tipo elegido: la familia según el prefijo de la referencia
        fam = {"U": "Integrados", "IC": "Integrados", "Q": "Transistores", "D": "Diodos y LEDs", "LED": "LEDs",
               "J": "Conectores", "P": "Conectores", "CN": "Conectores", "SW": "Llaves y pulsadores",
               "C": "Capacitores", "R": "Resistencias", "RV": "Potenciómetros y varistores", "TH": "Termistores",
               "Y": "Cristales y resonadores", "F": "Fusibles", "X": "Osciladores y otros"}.get(pre)
        if fam:
            return f"{fam} ({pre})"
        cands = [x[0] for x in M.KINDS if x[1] == pre]
        return cands[0] if len(cands) == 1 else f"Otros ({pre})"

    def comp_visible(self, c):
        if self.tool == "calibpkg":         # calibrando: sólo la referencia sobre las fotos
            return False
        if not self.layer(c["side"]):
            return False
        return self.layers_state().get("kinds", {}).get(self.kind_of(c), True) is not False

    def apply_visibility(self):
        """Muestra u oculta los elementos según las capas (lo oculto tampoco responde al mouse)."""
        self.show_ratsnest = self.layer("rats")
        self.show_net_names = self.layer("net_names")
        for a, k in ((getattr(self, "a_rats", None), "rats"), (getattr(self, "a_names", None), "net_names")):
            if a is not None and a.isChecked() != self.layer(k):
                a.blockSignals(True)
                a.setChecked(self.layer(k))
                a.blockSignals(False)
        pins, refs = self.layer("pins"), self.layer("refs")
        for it in self.items.values():
            it.setVisible(self.comp_visible(it.comp))
            it.label.setVisible(refs)
            for p in it.pins:
                p.setVisible(pins)
                p.update()
            it.update()

    def set_layers(self, changes, kinds=None):
        st = self.layers_state()
        st.update(changes)
        if kinds is not None:
            st["kinds"] = kinds
        self.app.set_dirty()
        self.apply_visibility()
        self.update_ratsnest()
        for v in self.all_views():
            v.resetCachedContent()
            v.viewport().update()
        self.refresh_layers()
        if self.sel_comp:
            c = M.find_component(self.project, self.sel_comp)
            if c and not self.comp_visible(c):
                self.select(None)

    def refresh_layers(self):
        if not hasattr(self, "layer_tree"):
            return
        tr = self.layer_tree
        tr.blockSignals(True)
        tr.clear()
        comps = self.project["components"]
        count = {"TH": 0, "TOP": 0, "BOTTOM": 0}
        for c in comps:
            count[c["side"]] = count.get(c["side"], 0) + 1
        for title, entries in self.LAYERS:
            g = QTreeWidgetItem([title, ""])
            g.setFlags(Qt.ItemIsEnabled)
            f = g.font(0)
            f.setBold(True)
            g.setFont(0, f)
            tr.addTopLevelItem(g)
            for k, txt in entries:
                it = QTreeWidgetItem([txt, str(count[k]) if k in count else ""])
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                it.setCheckState(0, Qt.Checked if self.layer(k) else Qt.Unchecked)
                it.setData(0, Qt.UserRole, ("layer", k))
                if k in M.SIDE_COLOR:
                    it.setForeground(0, QColor(M.SIDE_COLOR[k]))
                g.addChild(it)
            g.setExpanded(True)
        kinds = {}
        for c in comps:
            kinds.setdefault(self.kind_of(c), []).append(c)
        hidden = self.layers_state().get("kinds", {})
        g = QTreeWidgetItem(["Tipos de componente", str(len(comps))])
        g.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
        f = g.font(0)
        f.setBold(True)
        g.setFont(0, f)
        g.setData(0, Qt.UserRole, ("kinds", None))
        tr.addTopLevelItem(g)
        for k in sorted(kinds, key=lambda s: (s.startswith("Otros"), s.lower())):
            refs = ", ".join(sorted((c["ref"] for c in kinds[k]), key=M.natural_key)[:6])
            it = QTreeWidgetItem([k, str(len(kinds[k]))])
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
            it.setCheckState(0, Qt.Unchecked if hidden.get(k) is False else Qt.Checked)
            it.setData(0, Qt.UserRole, ("kind", k))
            it.setToolTip(0, refs + ("…" if len(kinds[k]) > 6 else ""))
            g.addChild(it)
        g.setExpanded(True)
        tr.blockSignals(False)

    def on_layer_item(self, item, col=0):
        if col != 0:
            return
        # Qt avisa una vez por cada hijo al tildar el grupo: juntar todo y aplicar una sola vez
        if getattr(self, "_layer_timer", None) is None:
            self._layer_timer = QTimer(self)
            self._layer_timer.setSingleShot(True)
            self._layer_timer.setInterval(0)
            self._layer_timer.timeout.connect(self.read_layer_tree)
        self._layer_timer.start()

    def read_layer_tree(self):
        changes, kinds = {}, dict(self.layers_state().get("kinds", {}))
        tr = self.layer_tree
        for i in range(tr.topLevelItemCount()):
            g = tr.topLevelItem(i)
            for j in range(g.childCount()):
                it = g.child(j)
                kind, k = it.data(0, Qt.UserRole)
                on = it.checkState(0) == Qt.Checked
                if kind == "layer":
                    changes[k] = on
                else:
                    if on:
                        kinds.pop(k, None)
                    else:
                        kinds[k] = False
        self.set_layers(changes, kinds)

    def show_all_layers(self):
        self.set_layers({k: True for _, entries in self.LAYERS for k, _ in entries}, {})

    def solo_kind(self, kind=None):
        if not isinstance(kind, str):
            it = self.layer_tree.currentItem()
            data = it.data(0, Qt.UserRole) if it else None
            if not data or data[0] != "kind":
                self.app.status("Elegí un tipo de componente en la lista de capas")
                return
            kind = data[1]
        kinds = {self.kind_of(c): False for c in self.project["components"]}
        kinds.pop(kind, None)
        self.set_layers({"TH": True, "TOP": True, "BOTTOM": True}, kinds)

    def on_layer_double(self, item, col=0):
        data = item.data(0, Qt.UserRole)
        if data and data[0] == "kind":
            self.solo_kind(data[1])

    # ------------------------------------------------------------ actualización
    def refresh(self):
        """Todo desde el proyecto (abrir, deshacer…)."""
        ids = {c["id"] for c in self.project["components"]}
        self.sel_ids &= ids
        if self._sel_comp not in ids:
            self._sel_comp = next(iter(self.sel_ids), None)
            self.sel_pin = None
        if self.edit_id and self.edit_id not in ids:
            self.close_edit()
        if self.free_comp is not None:
            # después de deshacer, seguir con el componente tal como quedó (o vacío si se deshizo el pin 1)
            found = M.find_component(self.project, self.free_comp["id"])
            self.free_comp = found if found else dict(self.free_comp, pins=[])
        self.update_images()
        self.refresh_scene()
        self.refresh_tree()
        self.refresh_nets()
        self.refresh_props()

    def changed(self, scene=True, props=True):
        self.app.set_dirty()
        if scene:
            self.refresh_scene()
        else:
            for it in self.items.values():
                it.update_geometry()
                for p in it.pins:
                    p.update_tip()
                    p.update()
                it.update()
        self.refresh_tree()
        self.refresh_nets()
        if props:
            self.refresh_props()

    def board_rect(self):
        w, h = self.app.board_size()
        return QRectF(0, 0, w, h)

    def all_views(self):
        return [self.view, self.view2, self.mini_top, self.mini_bot]

    def on_view_moved(self, v):
        """Mantiene sincronizados los dos paneles de «Lado a lado» y el recuadro de las miniaturas."""
        if self._syncing or not hasattr(self, "mini_bot"):
            return
        if v is self.view:
            for m in (self.mini_top, self.mini_bot):
                if m.isVisible():
                    m.viewport().update()
        if self.view_mode != "side" or v not in (self.view, self.view2):
            return
        other = self.view2 if v is self.view else self.view
        self._syncing = True
        try:
            other.zoom = v.zoom
            other.apply_transform()
            other.centerOn(v.mapToScene(v.viewport().rect().center()))
            if other is self.view:
                for m in (self.mini_top, self.mini_bot):
                    m.viewport().update()
        finally:
            self._syncing = False

    def set_cursor(self, view, pos):
        """Marca en las otras vistas el mismo punto de la placa que señala el mouse."""
        self.cursor_view, self.cursor_pos = view, pos
        if self._cursor_timer is None:
            self._cursor_timer = QTimer(self)
            self._cursor_timer.setSingleShot(True)
            self._cursor_timer.setInterval(30)
            self._cursor_timer.timeout.connect(
                lambda: [v.viewport().update() for v in self.all_views() if v.isVisible() and v is not self.cursor_view])
        if not self._cursor_timer.isActive():
            self._cursor_timer.start()

    # ---- menú «Vista»: mostrar u ocultar los bloques (la vista principal de la placa siempre queda)
    BLOCKS = (("toolbar", "Barra de herramientas"), ("left", "Lista de componentes y capas"),
              ("minis", "Miniaturas de las dos caras"), ("props", "Componente seleccionado"),
              ("nets", "Nodos"))

    def block_visible(self, key):
        if key == "minis":
            return self.a_minis.isChecked() and not (self.center_split.sizes()[1] == 0
                                                     and self.mini_box.isVisible())
        return not {"toolbar": self.toolbar, "left": self.left_panel, "props": self.props_box,
                    "nets": self.nets_box}[key].isHidden()

    def set_block(self, key, on):
        if key == "minis":
            if on:
                self.show_minis()
            else:
                w = sum(self.center_split.sizes()) or self.center_split.width()
                self.center_split.setSizes([w, 0])
                self.on_minis_moved()
            return
        {"toolbar": self.toolbar, "left": self.left_panel, "props": self.props_box,
         "nets": self.nets_box}[key].setVisible(on)
        self.right_split.setVisible(not self.props_box.isHidden() or not self.nets_box.isHidden())

    def fit_all(self):
        r = self.board_rect()
        self.view.fit(r)
        for v in (self.view2, self.mini_top, self.mini_bot):
            if v.isVisible():
                v.fit(r) if v.mini else self.on_view_moved(self.view)

    def on_minis_moved(self):
        """Arrastrar el divisor hasta la derecha esconde las miniaturas."""
        hidden = self.center_split.sizes()[1] == 0
        if self.a_minis.isChecked() == hidden:
            self.a_minis.setChecked(not hidden)
        self.update_minis_btn()

    def show_minis(self):
        self.a_minis.setChecked(True)
        self.mini_box.setVisible(self.view_mode != "side")
        w = sum(self.center_split.sizes()) or self.center_split.width()
        self.center_split.setSizes([max(200, w - 300), 300])
        self.update_minis_btn()
        for v in (self.mini_top, self.mini_bot):
            QTimer.singleShot(0, lambda v=v: v.fit(self.board_rect()))

    def update_minis_btn(self):
        b = getattr(self, "minis_btn", None)
        if b is None:
            return
        off = not self.a_minis.isChecked() or (self.mini_box.isVisible() and self.center_split.sizes()[1] == 0)
        b.setVisible(off and self.view_mode != "side")
        if b.isVisible():
            b.adjustSize()
            sb = self.view.verticalScrollBar()
            x = self.view.width() - b.width() - (sb.width() if sb.isVisible() else 0) - 2
            b.move(max(0, x), max(0, self.view.height() // 2 - b.height() // 2))
            b.raise_()

    def show_mix_tip(self, v):
        """Mientras se mueve la barrita de la mezcla, los porcentajes al lado del mouse."""
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QToolTip
        ov = self.project["overlay"]
        names = {"top": "Sup.", "bottom": "Inf."}
        other = "bottom" if ov["front"] == "top" else "top"
        QToolTip.showText(QCursor.pos(), f"{names[ov['front']]} {v} % · {names[other]} {100 - v} %", self.opacity)

    def update_images(self):
        r = self.board_rect()
        self.pm_top = self.app.board_pixmap("top")
        self.pm_bot = self.app.board_pixmap("bottom")
        m = self.view_mode
        ov = self.project["overlay"]
        self.opacity.blockSignals(True)
        self.opacity.setValue(ov["mix"])
        self.opacity.blockSignals(False)
        names = {"top": "Sup.", "bottom": "Inf."}
        other = "bottom" if ov["front"] == "top" else "top"
        self.mix_text = f"{names[ov['front']]} {ov['mix']} % · {names[other]} {100 - ov['mix']} %"
        self.opacity.setToolTip(f"Mezcla de las dos caras (vista Transparencia): {self.mix_text}")
        self.opacity.setEnabled(m == "both")
        self.a_swap.setEnabled(m == "both")
        mm = max(r.width(), r.height()) * 0.15
        self.scene.setSceneRect(r.adjusted(-mm, -mm, mm, mm))
        flip = self.project["images"].get("bottom", {}).get("board_flip", "h")
        for v in self.all_views():
            v.sx, v.sy = 1, 1
            if v.face == "bottom":      # la cara inferior se ve como en la foto
                if flip == "h":
                    v.sx = -1
                elif flip == "v":
                    v.sy = -1
            v.apply_transform()
            v.resetCachedContent()
            v.viewport().update()
        for v in (self.mini_top, self.mini_bot):
            if v.isVisible():
                v.fit(r)

    def refresh_scene(self):
        for it in self.items.values():
            self.scene.removeItem(it)
        self.items = {}
        for c in self.project["components"]:
            it = ComponentItem(self, c)
            self.scene.addItem(it)
            self.items[c["id"]] = it
        self.apply_visibility()
        self.update_ratsnest()

    def update_ratsnest(self):
        for it in self.ratsnest:
            self.scene.removeItem(it)
        self.ratsnest = []
        self.route_geo = []          # (clave, [puntos de pin a pin])
        if (not self.show_ratsnest and not self.highlight_net) or self.tool == "calibpkg":
            return
        routes = self.project["routes"]
        for net, pins in M.pins_by_net(self.project).items():
            if not self.show_ratsnest and net != self.highlight_net:
                continue
            pins = [(c, q) for c, q in pins if self.comp_visible(c)]   # capas ocultas: sin sus conexiones
            if len(pins) < 2:
                continue
            vis = [q for c, q in pins]
            hide = {q["id"]: hidden_faces(c["side"]) for c, q in pins}
            col = QColor(M.net_color(self.project, net))
            hl = net == self.highlight_net
            if self.highlight_net and not hl:
                col.setAlpha(60)
            edges = []
            for i, j in M.net_edges(self.project, vis):
                a, b = vis[i], vis[j]
                key = M.route_key(a["id"], b["id"])
                if key.split("|")[0] != a["id"]:
                    a, b = b, a
                pts = [QPointF(a["x"], a["y"])] + [QPointF(x, y) for x, y in routes.get(key, [])] + \
                      [QPointF(b["x"], b["y"])]
                faces = hide[a["id"]] | hide[b["id"]]   # una línea a un SMD de la otra cara no se ve en esa cara
                edges.append((pts, faces))
                self.route_geo.append((key, pts, faces))
                for p in (pts[1:-1] if self.layer("bends") else []):
                    h = BendItem(col, faces)
                    h.setPos(p)
                    self.scene.addItem(h)
                    self.ratsnest.append(h)
            pen = QPen(col, 3.2 if hl else 1.8)
            pen.setCosmetic(True)
            item = RatsItem(edges, pen)
            self.scene.addItem(item)
            self.ratsnest.append(item)

    # ---- puntos de quiebre de las conexiones
    def route_hit(self, pos, zoom, face="both"):
        """('bend', clave, índice) sobre un punto, ('seg', clave, índice) sobre una línea, o None."""
        tol = 7 / max(zoom, 1e-6)
        for key, pts, faces in self.route_geo:
            if face in faces:
                continue
            for k, p in enumerate(pts[1:-1]):
                if math.hypot(p.x() - pos.x(), p.y() - pos.y()) <= tol:
                    return "bend", key, k
        best = None
        for key, pts, faces in self.route_geo:
            if face in faces:
                continue
            for i in range(len(pts) - 1):
                d = seg_dist(pos, pts[i], pts[i + 1])
                if d <= tol * 0.75 and (best is None or d < best[0]):
                    best = (d, key, i)
        return ("seg", best[1], best[2]) if best else None

    def remove_bend(self, key, idx):
        pts = self.project["routes"].get(key)
        if not pts or idx >= len(pts):
            return
        self.app.push_undo()
        pts.pop(idx)
        if not pts:
            del self.project["routes"][key]
        self.update_ratsnest()

    def straighten(self, key):
        if key in self.project["routes"]:
            self.app.push_undo()
            del self.project["routes"][key]
            self.update_ratsnest()

    def route_menu(self, pos, gpos, zoom, face="both"):
        kind, key, idx = self.route_hit(pos, zoom, face)
        menu = QMenu(self)
        a_add = a_del = None
        if kind == "seg":
            a_add = menu.addAction("Agregar punto de quiebre aquí")
        else:
            a_del = menu.addAction("Quitar este punto de quiebre")
        a_str = menu.addAction("Enderezar la conexión (quitar todos los puntos)")
        a_str.setEnabled(bool(self.project["routes"].get(key)))
        chosen = menu.exec(gpos)
        if chosen is None:
            return
        if chosen == a_add:
            self.app.push_undo()
            self.project["routes"].setdefault(key, []).insert(idx, [pos.x(), pos.y()])
            self.update_ratsnest()
        elif chosen == a_del:
            self.remove_bend(key, idx)
        elif chosen == a_str:
            self.straighten(key)

    def refresh_tree(self):
        flt = self.filter.text().strip().lower()
        self.tree.clear()
        sel_item = None
        comps = M.sorted_components(self.project)
        for c in comps:
            desc = " · ".join(x for x in (c["name"], c["value"], c["package"]) if x)
            pins = sorted(c["pins"], key=lambda q: M.natural_key(q["num"]))
            hay = (c["ref"] + " " + desc + " " + " ".join(q["net"] for q in pins)).lower()
            if flt and flt not in hay:
                continue
            free = sum(1 for q in pins if not q["net"])
            it = QTreeWidgetItem([f"{c['ref']}  {desc}", f"{len(pins) - free}/{len(pins)}"])
            it.setData(0, Qt.UserRole, (c["id"], None))
            it.setForeground(0, QColor(M.SIDE_COLOR[c["side"]]))
            it.setToolTip(0, M.SIDE_SHORT[c["side"]])
            for q in pins:
                ch = QTreeWidgetItem([f"pin {q['num']}" + (f"  {q['name']}" if q["name"] else ""),
                                      q["net"] or "—"])
                ch.setData(0, Qt.UserRole, (c["id"], q["id"]))
                if q["net"]:
                    ch.setForeground(1, QColor(M.net_color(self.project, q["net"])))
                it.addChild(ch)
                if q["id"] == self.sel_pin:
                    sel_item = ch
            self.tree.addTopLevelItem(it)
            if c["id"] == self.sel_comp:
                it.setExpanded(True)
                sel_item = sel_item or it
        if sel_item:
            self.tree.setCurrentItem(sel_item)
        total = sum(len(c["pins"]) for c in self.project["components"])
        done = sum(1 for c in self.project["components"] for q in c["pins"] if q["net"])
        self.count_lbl.setText(f"{len(comps)} componentes · {done}/{total} pines con nodo")
        self.refresh_layers()

    def refresh_nets(self):
        nets = M.all_nets(self.project)
        for n in nets:
            if n not in self.project["nets"]:
                self.project["nets"].append(n)
        by = M.pins_by_net(self.project)
        self.net_list.blockSignals(True)
        self.net_list.clear()
        for n in self.project["nets"]:
            pm = QPixmap(14, 14)
            pm.fill(QColor(M.net_color(self.project, n)))
            it = QListWidgetItem(QIcon(pm), f"{n}   ({len(by.get(n, []))})")
            it.setData(Qt.UserRole, n)
            it.setToolTip(", ".join(f"{c['ref']}-{q['num']}" for c, q in by.get(n, [])) or "sin conexiones")
            self.net_list.addItem(it)
            if n == self.highlight_net:
                it.setSelected(True)
        self.net_list.blockSignals(False)
        cur = self.current_net
        self.net_combo.blockSignals(True)
        self.net_combo.clear()
        self.net_combo.addItem("(elegir…)", "")
        for n in self.project["nets"]:
            pm = QPixmap(12, 12)
            pm.fill(QColor(M.net_color(self.project, n)))
            self.net_combo.addItem(QIcon(pm), n, n)
        self.net_combo.setCurrentIndex(max(0, self.net_combo.findData(cur)))
        self.net_combo.blockSignals(False)

    def refresh_props(self):
        c = M.find_component(self.project, self.sel_comp) if self.sel_comp else None
        self.props.setEnabled(c is not None)
        n = len(self.sel_ids)
        self.props.setTitle((f"Componente seleccionado: {c['ref']}" + (f"  (+{n - 1} más)" if n > 1 else ""))
                            if c else "Componente seleccionado (ninguno)")
        widgets = (self.p_ref, self.p_name, self.p_value, self.p_notes, self.p_pkg, self.p_side, self.p_size,
                   self.pins_table)
        for w in widgets:
            w.blockSignals(True)
        if c:
            self.p_ref.setText(c["ref"])
            self.p_name.setText(c["name"])
            self.p_value.setText(c["value"])
            self.p_notes.setText(c["notes"])
            self.p_pkg.setCurrentText(c["package"])
            self.p_side.setCurrentIndex(self.p_side.findData(c["side"]))
            self.set_psize(c["pin_size"])
            pins = c["pins"]
        else:
            for w in (self.p_ref, self.p_name, self.p_value, self.p_notes):
                w.clear()
            pins = []
        self._building = True
        for r in range(self.pins_table.rowCount()):
            w = self.pins_table.cellWidget(r, 2)
            if w is not None:
                w.hide()
                w.blockSignals(True)
            self.pins_table.removeCellWidget(r, 2)
        self.pins_table.setRowCount(0)
        self.pins_table.setRowCount(len(pins))
        nets = self.project["nets"]
        sel_row = -1
        for r, q in enumerate(pins):
            a = QTableWidgetItem(q["num"])
            a.setData(Qt.UserRole, q["id"])
            self.pins_table.setItem(r, 0, a)
            self.pins_table.setItem(r, 1, QTableWidgetItem(q["name"]))
            combo = QComboBox()
            combo.setEditable(True)
            combo.addItem("")
            combo.addItems(nets)
            combo.setCurrentText(q["net"])
            combo.lineEdit().setPlaceholderText("sin nodo")
            combo.lineEdit().editingFinished.connect(lambda cb=combo, pid=q["id"]: self.on_pin_net(pid, cb))
            combo.activated.connect(lambda _, cb=combo, pid=q["id"]: self.on_pin_net(pid, cb))
            self.pins_table.setCellWidget(r, 2, combo)
            if q["id"] == self.sel_pin:
                sel_row = r
        if sel_row >= 0:
            self.pins_table.selectRow(sel_row)
        self.pins_table.setColumnWidth(0, 48)
        for w in widgets:
            w.blockSignals(False)
        self._building = False
        self.refresh_pin_panel()

    def refresh_pin_panel(self):
        comp, pin = M.find_pin(self.project, self.sel_pin) if self.sel_pin else (None, None)
        self.pin_row.setEnabled(pin is not None)
        for w in (self.s_num, self.s_name, self.s_net):
            w.blockSignals(True)
        self.s_net.lineEdit().blockSignals(True)
        if pin:
            self.pin_title.setText(f"Pin seleccionado: {comp['ref']}-{pin['num']}")
            self.s_num.setText(pin["num"])
            self.s_name.setText(pin["name"])
            self.s_net.clear()
            self.s_net.addItems([""] + self.project["nets"] +
                                [n for n in M.COMMON_NETS if n not in self.project["nets"]])
            self.s_net.setCurrentText(pin["net"])
            others = [f"{c['ref']}-{q['num']}" for c, q in M.pins_by_net(self.project).get(pin["net"], [])
                      if q["id"] != pin["id"]] if pin["net"] else []
            self.s_info.setText(("Unido a: " + ", ".join(others)) if others else
                                ("Único pin de este nodo." if pin["net"] else
                                 "Sin nodo. Clic en un pin del dibujo para elegirlo; doble clic para editarlo."))
        else:
            self.pin_title.setText("Pin seleccionado (ninguno)")
            for w in (self.s_num, self.s_name):
                w.clear()
            self.s_net.setCurrentText("")
            self.s_info.setText("Hacé clic en un pin del dibujo para ver y cambiar sus datos.")
        for w in (self.s_num, self.s_name, self.s_net):
            w.blockSignals(False)
        self.s_net.lineEdit().blockSignals(False)

    def on_pin_panel(self):
        comp, pin = M.find_pin(self.project, self.sel_pin) if self.sel_pin else (None, None)
        if not pin:
            return
        num = self.s_num.text().strip() or pin["num"]
        name = self.s_name.text().strip()
        net = self.s_net.currentText().strip()
        if (num, name, net) == (pin["num"], pin["name"], pin["net"]):
            return
        QTimer.singleShot(0, lambda: self.apply_pin(comp, pin, num, name, net))

    def apply_pin(self, comp, pin, num, name, net):
        self.app.push_undo()
        pin["num"], pin["name"] = num, name
        if net:
            M.add_net(self.project, net)
        pin["net"] = net
        self.changed(scene=False)
        self.update_ratsnest()
        self.app.status(f"{comp['ref']}-{pin['num']} → {net or 'sin nodo'}")

    def edit_pin(self, comp, pin):
        self.select(comp["id"], pin["id"])
        dlg = PinDialog(self, self.project, comp, pin)
        if not dlg.exec():
            return
        num, name, net = dlg.values()
        if (num, name, net) != (pin["num"], pin["name"], pin["net"]):
            self.apply_pin(comp, pin, num, name, net)
        if net:
            self.set_current_net(net)

    def update_hint(self):
        txt = {
            "select": "<b>Seleccionar</b>: clic elige · Shift+clic agrega · Ctrl+clic agrega o saca · arrastrar en "
                      "vacío: recuadro (→ lo que entra completo, ← lo que toca) · arrastrá para mover · "
                      "Ctrl+C / Ctrl+V / Ctrl+D copiar, pegar, duplicar · E: medidas · R gira · Supr borra · "
                      "botón del medio o derecho arrastrando: mover la vista · <b>para asignar nodos, clic en uno "
                      "de la lista «Nodos»</b>.",
            "calib": ("<b>Calibrar escala</b>: hacé clic en el segundo punto (Esc cancela)." if self.calib_start
                      else "<b>Calibrar escala</b>: hacé clic en dos puntos cuya distancia real conozcas, por "
                           "ejemplo los centros de dos pines vecinos de un integrado (2,54 mm) o los bordes de "
                           "la placa."),
            "net": f"<b>Asignando {self.current_net or '(elegí un nodo en la lista)'}</b>: clic en un pin: "
                   "asignar · Shift+clic: quitar · Alt+clic: tomar el nodo del pin · Ctrl+clic: resaltar el nodo · "
                   "otro nodo de la lista: cambiar · <b>Esc o clic derecho: terminar</b>.",
            "calibpkg": ("<b>Calibrar</b> (referencia, no agrega componentes): andá hasta la zona — rueda: zoom, "
                         "arrastrar: mover la vista — y hacé clic donde va el encapsulado de referencia."
                         if not self.calib_placed else
                         "<b>Calibrar</b>: marcá ◉ Escala (o Giro) en la ventanita y ajustá con la rueda hasta que "
                         "calcen los pads y el cuerpo (en amarillo); Ctrl+rueda: escala · Shift+rueda o R: giro. "
                         "Arrastrá la referencia para moverla, en vacío para mover la vista (un clic la trae). "
                         "«Calibrar» o Enter fija los px/mm. Esc cancela."),
            "place": ("<b>Ajustar</b>: marcá ◉ un valor en la ventanita (pines, paso, separación, pads, cuerpo, "
                      "escala, giro) y ajustalo con la rueda hasta que calce en la foto · arrastrá el componente "
                      "para moverlo, en vacío para mover la vista (un clic lo trae) · <b>Enter, «Colocar» o doble "
                      "clic lo agrega</b> · Esc: vuelve a seguir al mouse." if self.ghost_placed else
                      "<b>Ubicar</b>: andá hasta donde va (rueda: zoom, botón del medio o derecho: mover la "
                      "vista) y hacé clic: queda ahí para ajustarlo. Doble clic lo agrega directo · Shift+clic: "
                      "agrega y sigue con otro igual · R gira · Esc o clic derecho cancela."),
            "paste": "<b>Pegar</b>: clic donde va (Shift+clic pega y sigue pegando). R gira · Esc cancela. Los "
                     "pegados conservan los nodos y salen con referencias nuevas («Limpiar pines» los borra).",
            "free": "<b>Pines libres</b>: hacé clic sobre cada pin en orden (1, 2, 3…). Para terminar: Enter, "
                    "Esc, clic derecho o «Seleccionar» (V). Ctrl+Z deshace el último pin.",
        }[self.tool]
        self.hint.setText(txt)

    # ------------------------------------------------------------ vista y herramientas
    def set_view(self, mode):
        """top / bottom: una cara · side: las dos lado a lado · both: transparencia. Miniaturas opcionales."""
        was_side = self.view2.isVisible()
        self.view_mode = mode
        self.a_views[mode].setChecked(True)
        self.view.face = {"top": "top", "bottom": "bottom", "side": "top", "both": "both"}[mode]
        self.view2.setVisible(mode == "side")
        self.mini_box.setVisible(self.a_minis.isChecked() and mode != "side")
        self.a_minis.setEnabled(mode != "side")
        self.update_minis_btn()
        if mode == "side" and not was_side:
            self.pane_split.setSizes([1, 1])
        self.update_images()
        self.refresh_scene()
        if mode == "side":
            QTimer.singleShot(0, lambda: self.on_view_moved(self.view))
        for v in (self.mini_top, self.mini_bot):
            if v.isVisible():
                QTimer.singleShot(0, lambda v=v: v.fit(self.board_rect()))
        self.update_hint()

    def face_of_mode(self):
        return self.view.face

    def shows(self, comp):
        """¿Se ve el componente en alguna de las vistas grandes?"""
        faces = {"top", "bottom"} if self.view_mode == "side" else {self.view.face}
        return any(shown_on(comp["side"], f) for f in faces)

    def set_tool(self, tool):
        if self.tool == "place" and tool != "place" and self.ghost:
            self.scene.removeItem(self.ghost)
            self.ghost = None
        if self.tool == "calibpkg" and tool != "calibpkg":
            if self.calib_item is not None:
                self.scene.removeItem(self.calib_item)
            self.calib_item = None
        self.place_calib = tool == "calibpkg"
        if self.tool == "paste" and tool != "paste":
            for it, _ in self.paste_items:
                self.scene.removeItem(it)
            self.paste_items = []
        if tool != "free" and self.free_cursor is not None:
            self.scene.removeItem(self.free_cursor)
            self.free_cursor = None
        if tool not in ("place", "free", "calibpkg") and self.panel.mode != "edit":
            self.show_panel(False)
        if tool != "select" and self.edit_id:
            self.close_edit()
        if self.tool == "free" and tool != "free" and self.free_comp is not None:
            c, self.free_comp = self.free_comp, None
            if M.find_component(self.project, c["id"]):
                self.app.status(f"{c['ref']}: {len(c['pins'])} pines")
        if self.tool == "calib" and tool != "calib":
            if self.calib_line:
                self.scene.removeItem(self.calib_line)
            self.calib_line = self.calib_start = None
        was = self.tool
        if was == "net" and tool != "net":         # al terminar de asignar: sacar el resaltado de la lista
            self.highlight_net = None
            self.net_list.clearSelection()
            for it in self.items.values():
                for pi in it.pins:
                    pi.update()
            QTimer.singleShot(0, self.update_ratsnest)
        if tool != "place" or was != "place":
            self.ghost_placed = False
        self.tool = tool
        if "calibpkg" in (was, tool) and was != tool:       # mostrar / ocultar todo lo demás
            self.apply_visibility()
            self.update_ratsnest()
        self.a_select.setChecked(tool == "select")
        self.a_net.setChecked(tool == "net")
        for v in self.all_views():
            v.viewport().setCursor(Qt.CrossCursor if tool in ("place", "free", "net", "calib", "paste", "calibpkg")
                                   else Qt.ArrowCursor)
        self.update_hint()

    # ---- escala
    def start_calib(self):
        self.set_tool("calib")
        self.view.setFocus()

    def calib_click(self, pos):
        from PySide6.QtCore import QLineF
        from PySide6.QtWidgets import QGraphicsLineItem
        if self.calib_start is None:
            self.calib_start = pos
            self.calib_line = QGraphicsLineItem(QLineF(pos, pos))
            pen = QPen(QColor("#FFEB3B"), 2, Qt.DashLine)
            pen.setCosmetic(True)
            self.calib_line.setPen(pen)
            self.calib_line.setZValue(20)
            self.scene.addItem(self.calib_line)
            self.update_hint()
            return
        d = math.hypot(pos.x() - self.calib_start.x(), pos.y() - self.calib_start.y())
        self.calib_line.setLine(QLineF(self.calib_start, pos))
        old = self.app.px_per_mm()
        mm, ok = QInputDialog.getDouble(
            self, "Calibrar escala",
            f"Distancia marcada: {d:.1f} px" + (f" (hoy equivale a {d / old:.2f} mm)" if old else "") +
            "\n\n¿Cuántos milímetros mide en la realidad?", 2.54, 0.01, 100000, 2)
        self.set_tool("select")
        if ok and d > 1 and mm > 0:
            self.project["board"]["ppm"] = d / mm      # sin deshacer: la escala queda para todo el proyecto
            self.app.set_dirty()
            self.app.update_info()
            self.app.images_tab.update_scale_label()
            self.app.status(f"Escala calibrada: {d / mm:.2f} px/mm. Los componentes nuevos usan esta escala; "
                            "los que ya están se agrandan o achican con Ctrl + rueda.", 9000)

    def calib_move(self, pos):
        from PySide6.QtCore import QLineF
        if self.calib_line and self.calib_start is not None:
            self.calib_line.setLine(QLineF(self.calib_start, pos))
            ppm = self.app.px_per_mm()
            d = math.hypot(pos.x() - self.calib_start.x(), pos.y() - self.calib_start.y())
            self.app.status(f"{d:.1f} px" + (f" ≈ {d / ppm:.2f} mm" if ppm else ""))

    def scale_selected(self, f):
        if self.tool == "place" and self.ghost_comp:
            M.scale_component(self.ghost_comp, f)
            self.make_ghost(self.ghost_at())
            return True
        c = M.find_component(self.project, self.sel_comp) if self.sel_comp else None
        if not c or self.tool != "select":
            return False
        self.app.touch_undo()
        M.scale_component(c, f)
        self.changed(scene=True, props=False)
        self.p_size.blockSignals(True)
        self.set_psize(c["pin_size"])
        self.p_size.blockSignals(False)
        ppm = self.app.px_per_mm()
        pins = sorted(c["pins"], key=lambda q: M.natural_key(q["num"]))
        if ppm and len(pins) > 1:
            d = math.hypot(pins[1]["x"] - pins[0]["x"], pins[1]["y"] - pins[0]["y"])
            self.app.status(f"{c['ref']}: distancia pin {pins[0]['num']}–{pins[1]['num']} ≈ {d / ppm:.2f} mm")
        return True

    def rotate_selected(self, deg):
        if self.tool == "place" and self.ghost_comp:
            M.rotate_component(self.ghost_comp, deg)
            self.make_ghost(self.ghost_at())
            return True
        c = M.find_component(self.project, self.sel_comp) if self.sel_comp else None
        if not c or self.tool != "select":
            return False
        self.app.touch_undo()
        M.rotate_component(c, deg)
        self.changed(scene=True, props=False)
        return True

    def toggle_rats(self):
        self.set_layers({"rats": self.a_rats.isChecked()})

    def toggle_names(self):
        self.set_layers({"net_names": self.a_names.isChecked()})

    def set_highlight(self, net):
        self.highlight_net = net
        for it in self.items.values():
            for p in it.pins:
                p.update()
        self.update_ratsnest()
        self.refresh_nets()

    def select(self, cid, pid=None):
        self.sel_comp, self.sel_pin = cid, pid
        if self.edit_id and self.edit_id != cid:
            self.close_edit()
        self.sel_changed()

    def sel_changed(self):
        for it in self.items.values():
            it.update()
            for p in it.pins:
                p.update()
        self.refresh_props()
        self.refresh_tree()

    def focus_props(self):
        self.p_ref.setFocus()
        self.p_ref.selectAll()

    # ------------------------------------------------------------ agregar componentes
    def default_side(self):
        return "BOTTOM" if self.view_mode == "bottom" else self.last_side

    def update_calib_btn(self):
        """«Calibrar ▾» y, si todavía no hay ninguna escala, «(Sin calibrar)» en rojo."""
        ok = bool(self.app.px_per_mm()) if getattr(self, "app", None) and self.app.project else False
        plain = "Calibrar ▾" if ok else "Calibrar ▾  (Sin calibrar)"
        if self.calib_btn.text() == plain and self.calib_lbl.text():
            return
        self.calib_btn.setText(plain)
        self.calib_btn.setStyleSheet(self.calib_btn.styleSheet().replace("color:#eee", "color:transparent"))
        self.calib_lbl.setText("Calibrar ▾" if ok else
                               "Calibrar ▾  <span style='color:#ff5252'>(Sin calibrar)</span>")
        self.calib_btn.setToolTip("Calibrar la escala de la placa (px por mm)" if ok else
                                  "Todavía no hay escala: las medidas se ven en píxeles. Calibrá con un encapsulado "
                                  "conocido o midiendo una distancia para trabajar en mm.")
        self.calib_lbl.setGeometry(self.calib_btn.rect())

    def len_unit(self):
        """(px por unidad mostrada, sufijo, decimales): mm si hay escala, si no px."""
        ppm = self.app.px_per_mm()
        return (ppm, " mm", 2) if ppm else (1.0, " px", 1)

    def set_psize(self, px):
        u, suf, dec = self.len_unit()
        self.p_size.setDecimals(dec)
        self.p_size.setSuffix(suf)
        self.p_size.setRange(0.01 if suf == " mm" else 1, 500 / u if suf == " mm" else 500)
        self.p_size.setSingleStep(0.05 if suf == " mm" else 1)
        self.p_size.setValue(px / u)

    def get_psize(self, old):
        """El tamaño de pin en px del panel (si el número mostrado no cambió, queda el que había)."""
        u, suf, dec = self.len_unit()
        if abs(self.p_size.value() - round(old / u, dec)) < 10 ** -dec / 2:
            return old
        return self.p_size.value() * u

    def guess_ppm(self):
        """px/mm supuestos mientras no hay escala (como si el ancho de la placa fueran unos 70 pasos de 2,54)."""
        w = self.project["board"]["w"] or 1600
        return max(1.0, w / 70 / 2.54)

    def cur_k(self):
        return self.app.px_per_mm() or self.guess_ppm()

    def load_pstate(self):
        """Lo último usado para colocar, guardado entre sesiones (las medidas se adaptan a la escala actual)."""
        if self.pstate is not None:
            return self.pstate
        st = None
        try:
            raw = QSettings().value("board/place", "")
            st = json.loads(raw) if raw else None
        except (ValueError, TypeError):
            st = None
        k = self.cur_k()
        if not st or "gen" not in st:
            st = {"gen": default_gen(k), "info": {"kind": "Resistencia", "value": "", "name": "", "angle": 0.0}}
        elif st.get("k"):
            st["gen"] = P.scale_gen(st["gen"], k / st["k"])
        self.pstate = st
        return st

    def save_pstate(self):
        p = self.panel
        self.pstate = {"gen": copy.deepcopy(p.gen),
                       "info": {k: p.info.get(k) for k in ("kind", "value", "name", "angle")}}
        QSettings().setValue("board/place", json.dumps(dict(self.pstate, k=self.cur_k())))
        if p.gen.get("tpl") == "matrix":          # la última matriz, para cuando se elige ese tipo
            QSettings().setValue("board/place_matrix", json.dumps(dict(self.pstate, k=self.cur_k())))

    def last_matrix(self):
        """(gen, info) de la última matriz de conector usada (o una 2 × 5 de 2,54 mm)."""
        k = self.cur_k()
        st = None
        try:
            raw = QSettings().value("board/place_matrix", "")
            st = json.loads(raw) if raw else None
        except (ValueError, TypeError):
            st = None
        if st and st.get("gen", {}).get("tpl") == "matrix":
            g = P.scale_gen(st["gen"], k / st["k"]) if st.get("k") else st["gen"]
            info = dict(st.get("info") or {})
        else:
            g = P.gen_from_package("Matriz N × M paso 2,54", k, rows=2, cols=5)
            info = {}
        info["kind"] = M.CONN_MATRIX
        return g, {x: info.get(x, "") for x in ("kind", "value", "name")}

    def kind_prefix(self, kind):
        return next((k[1] for k in M.KINDS if k[0] == kind), "X")

    def add_component(self, free=False, gen=None, info=None):
        """Colocar un componente: arranca con lo último usado (tipo, encapsulado, disposición y medidas)."""
        st = self.load_pstate()
        g = copy.deepcopy(gen or st["gen"])
        if free:
            g["tpl"] = "free"
        info = dict(st["info"], **(info or {}))
        info["ref"] = M.next_ref(self.project, self.kind_prefix(info.get("kind")))
        info["side"] = self.default_side()
        self.close_edit()
        self.panel.open("free" if g.get("tpl") == "free" else "place", g, info)
        self.show_panel(True, window=True)
        self.on_panel()
        self.view.setFocus()

    def show_panel(self, on, window=False):
        """La ventanita de medidas sobre la foto; window: también la ventana con tipo y encapsulado."""
        self.panel.setVisible(on)
        if on and window:
            self.panel.show_window(True)

    def hideEvent(self, e):
        self.panel.show_window(False)      # al cambiar de pestaña, que no quede la ventana suelta
        super().hideEvent(e)

    def build_comp(self):
        """El componente que describe el panel, centrado en (0, 0)."""
        p = self.panel
        info, g = p.info, p.gen
        c = M.new_component(info.get("ref") or "X?", info.get("side", "TH"))
        c.update(name=info.get("name", ""), value=info.get("value", ""), package=g.get("pkg") or "",
                 kind=info.get("kind", ""))
        c["angle"] = info.get("angle", 0.0)
        P.apply_gen(c, g, origin=(0.0, 0.0))
        kd = next((k for k in M.KINDS if k[0] == c["kind"]), None)
        if kd:
            c["symbol"] = M.kind_symbol(kd[4], len(c["pins"]))
            if c["symbol"].startswith("Connector_Generic:Conn_01x") and len(c["pins"]) > 60:
                c["symbol"] = ""          # más de 60: bloque genérico con todos los pines
            c["pinmap"] = M.default_pinmap(c["symbol"], c["pins"])
        return c

    def on_panel(self):
        """Cambió algo en el panel: rearmar el fantasma, el componente de pines libres o el que se edita."""
        p = self.panel
        if p.mode == "edit":
            self.apply_edit()
            return
        if p.mode == "calib":
            QSettings().setValue("board/calib_pkg", p.gen.get("pkg") or "")
            self.make_calib_ref()
            return
        else:
            self.save_pstate()
            want = "free" if p.gen.get("tpl") == "free" else "place"
            if want != p.mode:
                p.mode = want
                p.load()
        if p.mode == "free":
            info = p.info
            fc = self.free_comp
            if self.tool != "free" or fc is None:
                fc = M.new_component(info.get("ref") or "X?", info.get("side", "TH"))
                self.free_comp = fc
                self.set_tool("free")
                self.app.status(f"{fc['ref']}: marcá el pin 1")
            fc.update(ref=info.get("ref") or fc["ref"], side=info.get("side", fc["side"]),
                      name=info.get("name", ""), value=info.get("value", ""), kind=info.get("kind", ""),
                      pin_size=float(p.gen.get("size") or fc["pin_size"]))
            kd = next((k for k in M.KINDS if k[0] == fc["kind"]), None)
            if kd and not kd[4]:
                fc["symbol"] = ""
            if M.find_component(self.project, fc["id"]):
                self.changed()
            self.move_free_cursor(self.last_pos)
            return
        self.ghost_comp = self.build_comp()
        if not self.shows(self.ghost_comp):
            self.set_view("bottom" if self.ghost_comp["side"] == "BOTTOM" else "top")
        if self.tool != "place":
            self.set_tool("place")
            vr = self.view.viewport().rect()
            if not vr.contains(self.view.mapFromScene(self.last_pos)):
                self.last_pos = self.view.mapToScene(vr.center())
        self.make_ghost(self.ghost_at())
        self.update_hint()

    def move_free_cursor(self, pos):
        """Muestra el tamaño del próximo pin libre bajo el mouse."""
        from PySide6.QtWidgets import QGraphicsEllipseItem
        if self.tool != "free" or self.free_comp is None:
            return
        r = self.free_comp["pin_size"] / 2
        if self.free_cursor is None:
            self.free_cursor = QGraphicsEllipseItem()
            pen = QPen(QColor("#FFEB3B"), 1.4, Qt.DashLine)
            pen.setCosmetic(True)
            self.free_cursor.setPen(pen)
            self.free_cursor.setZValue(30)
            self.free_cursor.setAcceptedMouseButtons(Qt.NoButton)
            self.scene.addItem(self.free_cursor)
        self.free_cursor.setRect(QRectF(pos.x() - r, pos.y() - r, 2 * r, 2 * r))

    def panel_wheel(self, d, mods):
        """La rueda sobre la placa con el panel abierto: ajusta el valor marcado (◉), la escala o el giro."""
        p = self.panel
        if not p.isVisible() or not d:
            return False
        if p.mode == "edit" and (self.tool != "select" or not self.edit_id):
            return False
        steps = d / 120
        if mods & Qt.ControlModifier:
            p.adjust("size" if p.mode == "free" else "scale", steps)
            return True
        if mods & Qt.ShiftModifier:
            if p.mode == "free":
                return False
            p.adjust("angle", 5 if d > 0 else -5)
            return True
        key = p.target()
        if key and not mods:
            p.adjust(key, steps if key != "angle" else (1 if d > 0 else -1))
            return True
        return False

    # ---- calibrar con un encapsulado de referencia (no es un componente: sólo fija los px/mm)
    def start_calib_pkg(self):
        name = QSettings().value("board/calib_pkg", "") or "Chip 1206"
        if name not in P.BY_NAME:
            name = "Chip 1206"
        g = P.gen_from_package(name, self.cur_k())
        self.close_edit()
        self.set_tool("calibpkg")
        self.panel.open("calib", g, {"kind": "", "ref": "", "value": "", "name": "", "angle": 0.0, "side": "TH"})
        self.show_panel(True, window=True)
        vr = self.view.viewport().rect()
        lp = self.view.mapFromScene(self.last_pos)
        self.calib_pos = QPointF(self.last_pos) if vr.contains(lp) else self.view.mapToScene(vr.center())
        self.calib_placed = False
        self.make_calib_ref()
        self.update_hint()
        self.app.status("Calibrar: andá hasta la zona (rueda: zoom, arrastrar: mover la vista) y hacé clic donde "
                        "va la referencia", 8000)
        self.view.setFocus()

    def make_calib_ref(self):
        """Arma (o rearma, si cambió el encapsulado, el tamaño o el giro) la referencia de calibración."""
        if self.tool != "calibpkg":
            return
        self.calib_base = self.build_comp()
        self.calib_base["ref"] = self.panel.gen.get("pkg") or ""
        if self.calib_item is not None:
            self.scene.removeItem(self.calib_item)
        c = copy.deepcopy(self.calib_base)
        for q in c["pins"]:
            q["x"] += self.calib_pos.x()
            q["y"] += self.calib_pos.y()
        self.calib_item = ComponentItem(self, c, ghost=True)
        self.calib_item.setZValue(40)
        self.scene.addItem(self.calib_item)

    def move_calib_ref(self):
        it, base = self.calib_item, self.calib_base
        if it is None or base is None:
            return
        for q, q0 in zip(it.comp["pins"], base["pins"]):
            q["x"], q["y"] = q0["x"] + self.calib_pos.x(), q0["y"] + self.calib_pos.y()
        it.update_geometry()

    def do_calibrate(self):
        p = self.panel
        g = p.gen
        k, name = g.get("k"), g.get("pkg")
        if self.tool != "calibpkg":
            return
        if not k or not name:
            self.app.status("Elegí primero un encapsulado de la lista para calibrar", 6000)
            return
        old = self.app.px_per_mm()
        self.project["board"]["ppm"] = k               # sin deshacer: la escala queda para todo el proyecto
        self.app.set_dirty()
        self.app.update_info()
        self.app.images_tab.update_scale_label()
        msg = f"Escala calibrada con {name}: {k:.2f} px/mm"
        if old:
            msg += f" (antes {old:.2f})"
        self.set_tool("select")
        self.app.status(msg + ". Las medidas de los componentes ya van en mm.", 10000)

    # ---- medidas de un componente ya ubicado
    def edit_geometry(self):
        c = M.find_component(self.project, self.sel_comp) if self.sel_comp else None
        if not c:
            self.app.status("Elegí un componente para ajustar sus medidas")
            return
        if self.tool != "select":
            self.set_tool("select")
        if c.get("gen"):
            g = c["gen"]
        else:
            g, _ = P.synth_gen(c)
        self.edit_id = c["id"]
        self.panel.open("edit", g, {"ref": c["ref"], "angle": c.get("angle", 0.0), "kind": c.get("kind", "")})
        self.show_panel(True)
        self.sel_ids = {c["id"]}
        self.app.status(f"{c['ref']}: cambiá las medidas en la ventanita (en vivo). Listo o Esc para terminar.")

    def apply_edit(self):
        c = M.find_component(self.project, self.edit_id) if self.edit_id else None
        if not c:
            self.close_edit()
            return
        p = self.panel
        self.app.touch_undo()
        if not c.get("gen"):
            g0, center = P.synth_gen(c)
            P.apply_gen(c, g0, origin=center)
        P.apply_gen(c, p.gen)
        if p.gen.get("pkg"):
            c["package"] = p.gen["pkg"]
        da = p.info.get("angle", 0.0) - c.get("angle", 0.0)
        if abs(da) > 1e-6:
            M.rotate_component(c, da, center=P.frame(c))
        self.changed(scene=True, props=False)

    def close_edit(self):
        if self.edit_id or self.panel.mode == "edit":
            self.edit_id = None
            self.panel.mode = "place"
            if self.tool not in ("place", "free"):
                self.show_panel(False)
            self.refresh_props()

    # ---- selección múltiple, recuadro, copiar y pegar
    def is_sel(self, cid):
        return cid in self.sel_ids

    def selected_comps(self):
        return [c for c in self.project["components"] if c["id"] in self.sel_ids]

    def set_primary(self, cid):
        self._sel_comp = cid
        self.sel_pin = None
        self.sel_changed()

    def add_sel(self, cid):
        self.sel_ids.add(cid)
        self.set_primary(cid)

    def toggle_sel(self, cid):
        if cid in self.sel_ids:
            self.sel_ids.discard(cid)
            self._sel_comp = next(iter(self.sel_ids), None)
            self.sel_pin = None
            self.sel_changed()
        else:
            self.add_sel(cid)

    def select_many(self, ids, primary=None):
        self.sel_ids = set(ids)
        self._sel_comp = primary if primary in self.sel_ids else next(iter(self.sel_ids), None)
        self.sel_pin = None
        self.close_edit()
        self.sel_changed()

    def select_all(self):
        if self.tool != "select":
            return
        ids = [cid for cid, it in self.items.items() if it.isVisible() and self.shows(it.comp)]
        self.select_many(ids)
        self.app.status(f"{len(ids)} componentes seleccionados")

    def update_box(self, a, b):
        if self.box_item is None:
            self.box_item = QGraphicsRectItem()
            self.box_item.setZValue(40)
            self.box_item.setAcceptedMouseButtons(Qt.NoButton)
            self.scene.addItem(self.box_item)
        crossing = b.x() < a.x()
        col = QColor("#81C784") if crossing else QColor("#4FC3F7")
        pen = QPen(col, 1.2, Qt.DashLine if crossing else Qt.SolidLine)
        pen.setCosmetic(True)
        fill = QColor(col)
        fill.setAlpha(30)
        self.box_item.setPen(pen)
        self.box_item.setBrush(fill)
        self.box_item.setRect(QRectF(a, b).normalized())

    def finish_box(self, d, pos):
        if self.box_item is not None:
            self.scene.removeItem(self.box_item)
            self.box_item = None
        if not d["moved"]:
            if not (d["shift"] or d["ctrl"]):
                self.select(None)
            return
        a = d["start"]
        r = QRectF(a, pos).normalized()
        crossing = pos.x() < a.x()
        ids = []
        for cid, it in self.items.items():
            if not it.isVisible() or not self.shows(it.comp):
                continue
            br = it.rect
            if (r.intersects(br) if crossing else r.contains(br)):
                ids.append(cid)
        sel = set(self.sel_ids)
        if d["ctrl"]:
            sel ^= set(ids)
        elif d["shift"]:
            sel |= set(ids)
        else:
            sel = set(ids)
        self.select_many(sel, ids[-1] if ids else None)
        self.app.status(f"{len(sel)} componentes seleccionados" if sel else "Nada seleccionado")

    def group_center(self, comps):
        xs = [q["x"] for c in comps for q in c["pins"]]
        ys = [q["y"] for c in comps for q in c["pins"]]
        if not xs:
            return 0.0, 0.0
        return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2

    def copy_sel(self, quiet=False):
        comps = self.selected_comps()
        if not comps:
            if not quiet:
                self.app.status("Elegí uno o varios componentes para copiar")
            return False
        cx, cy = self.group_center(comps)
        self.clip = []
        for c in comps:
            d = copy.deepcopy(c)
            for q in d["pins"]:
                q["x"] -= cx
                q["y"] -= cy
            self.clip.append(d)
        if not quiet:
            self.app.status(f"Copiado: {', '.join(c['ref'] for c in comps[:8])}"
                            f"{'…' if len(comps) > 8 else ''}. Ctrl+V para pegar.")
        return True

    def cut_sel(self):
        if self.copy_sel():
            self.delete_selected()

    def paste(self):
        if not self.clip:
            self.app.status("No hay nada copiado (Ctrl+C sobre uno o varios componentes)")
            return
        self.close_edit()
        self.paste_comps = copy.deepcopy(self.clip)
        self.set_tool("paste")
        vr = self.view.viewport().rect()
        if not vr.contains(self.view.mapFromScene(self.last_pos)):
            self.last_pos = self.view.mapToScene(vr.center())
        self.make_paste_ghost(self.last_pos)
        self.view.setFocus()

    def make_paste_ghost(self, pos):
        for it, _ in self.paste_items:
            self.scene.removeItem(it)
        self.paste_items = []
        for c in self.paste_comps:
            g = copy.deepcopy(c)
            for q in g["pins"]:
                q["x"] += pos.x()
                q["y"] += pos.y()
            it = ComponentItem(self, g, ghost=True)
            self.scene.addItem(it)
            self.paste_items.append((it, c))

    def move_paste(self, pos):
        for it, c in self.paste_items:
            for q, q0 in zip(it.comp["pins"], c["pins"]):
                q["x"], q["y"] = q0["x"] + pos.x(), q0["y"] + pos.y()
            it.update_geometry()

    def paste_at(self, pos, keep=False):
        if not self.paste_comps:
            return
        self.app.push_undo()
        new = []
        for c in self.paste_comps:
            d = M.clone_component(self.project, c, pos.x(), pos.y())
            self.project["components"].append(d)
            new.append(d)
        self.sel_ids = {d["id"] for d in new}
        self._sel_comp = new[0]["id"]
        self.sel_pin = None
        if keep:
            self.changed()
            self.make_paste_ghost(pos)
        else:
            self.set_tool("select")
            self.changed()
        self.app.status(f"Pegado: {', '.join(d['ref'] for d in new[:8])}{'…' if len(new) > 8 else ''}"
                        + (" · seguí haciendo clic para pegar más, Esc termina" if keep else ""))

    def clear_menu(self, menu):
        for txt, what in (("Quitar todos los nodos", "nets"), ("Borrar los nombres de los pines", "names"),
                          ("Borrar todo (nombres y nodos)", "all")):
            menu.addAction(txt, lambda w=what: self.clear_pins(w))
        return menu

    def clear_pins(self, what):
        """Borra los nodos («nets»), los nombres («names») o las dos cosas («all») de los pines seleccionados."""
        comps = self.selected_comps()
        if not comps and self.sel_comp:
            c = M.find_component(self.project, self.sel_comp)
            comps = [c] if c else []
        if not comps:
            self.app.status("Elegí uno o más componentes para limpiar sus pines")
            return
        self.app.push_undo()
        n = 0
        for c in comps:
            for q in c["pins"]:
                if what in ("nets", "all") and q.get("net"):
                    q["net"] = ""
                    n += 1
                if what in ("names", "all") and q.get("name"):
                    q["name"] = ""
                    n += 1
        self.changed()
        self.refresh_props()
        quien = comps[0]["ref"] if len(comps) == 1 else f"{len(comps)} componentes"
        self.app.status(f"{quien}: {'nodos' if what == 'nets' else 'nombres' if what == 'names' else 'nombres y nodos'}"
                        f" borrados ({n} cambios). Ctrl+Z lo deshace.")

    def rotate_ask(self):
        """Girar lo seleccionado (o lo que se está ubicando) una cantidad cualquiera de grados."""
        from PySide6.QtWidgets import QInputDialog
        if self.tool not in ("place", "paste", "calibpkg") and not self.selected_comps():
            self.app.status("Elegí uno o más componentes para girarlos")
            return
        last = float(QSettings().value("board/rot_ask", 15.0))
        deg, ok = QInputDialog.getDouble(self, "Girar", "Grados (positivo = sentido horario):", last, -360, 360, 1)
        if ok and deg:
            QSettings().setValue("board/rot_ask", deg)
            self.rotate_key(deg)

    def rotate_key(self, deg=90):
        if self.tool in ("place", "calibpkg") and self.panel.isVisible():
            self.panel.adjust("angle", deg)
            return
        if self.tool == "paste":
            for c in self.paste_comps:
                M.rotate_component(c, deg, center=(0.0, 0.0))
            self.make_paste_ghost(self.last_pos)
            return
        comps = self.selected_comps()
        if not comps:
            return
        self.app.push_undo()
        center = self.group_center(comps)
        for c in comps:
            M.rotate_component(c, deg, center=center)
        self.changed()
        if self.edit_id:
            self.edit_geometry()

    def mirror_key(self):
        if self.tool == "paste":
            for c in self.paste_comps:
                M.mirror_component(c, 0.0)
            self.make_paste_ghost(self.last_pos)
            return
        comps = self.selected_comps()
        if not comps:
            return
        self.app.push_undo()
        cx, _ = self.group_center(comps)
        for c in comps:
            M.mirror_component(c, cx)
        self.changed()

    def ghost_at(self):
        return QPointF(self.ghost_pos) if self.ghost_placed else QPointF(self.last_pos)

    def drop_ghost(self, pos):
        """Deja quieto el componente que se está ubicando, para ajustarlo sobre la foto."""
        self.ghost_placed = True
        self.ghost_pos = QPointF(pos)
        self.move_ghost(self.ghost_pos)
        self.update_hint()
        if self.ghost:
            self.ghost.update()

    def commit_ghost(self):
        """Enter / «Colocar» / doble clic: agrega el componente donde quedó y sigue con otro igual."""
        if self.tool != "place" or not self.ghost_comp:
            return
        pos = self.ghost_at()
        self.ghost_placed = False
        self.place_at(pos, keep=True)
        self.move_ghost(self.last_pos)
        self.update_hint()
        self.view.setFocus()

    def make_ghost(self, pos):
        if self.ghost:
            self.scene.removeItem(self.ghost)
        g = copy.deepcopy(self.ghost_comp)
        for q in g["pins"]:
            q["x"] += pos.x()
            q["y"] += pos.y()
        self.ghost = ComponentItem(self, g, ghost=True)
        self.scene.addItem(self.ghost)

    def move_ghost(self, pos):
        if self.ghost and self.ghost_comp:
            for q, q0 in zip(self.ghost.comp["pins"], self.ghost_comp["pins"]):
                q["x"], q["y"] = q0["x"] + pos.x(), q0["y"] + pos.y()
            self.ghost.update_geometry()

    def place_at(self, pos, keep=False):
        if not self.ghost_comp:
            return
        self.app.push_undo()
        c = copy.deepcopy(self.ghost_comp)
        for q in c["pins"]:
            q["x"] += pos.x()
            q["y"] += pos.y()
        self.project["components"].append(c)
        if keep:
            nxt = copy.deepcopy(self.ghost_comp)
            nxt["id"] = M.uid()
            import re
            m = re.match(r"^([A-Za-z_]+)", c["ref"])
            self.project_refs_tmp = None
            nxt["ref"] = M.next_ref(self.project, m.group(1) if m else "X")
            for q in nxt["pins"]:
                q["id"] = M.uid()
            self.ghost_comp = nxt
            if self.panel.isVisible() and self.panel.mode == "place":
                self.panel.info["ref"] = nxt["ref"]
                self.panel.ref.setText(nxt["ref"])
            self.sel_comp = c["id"]
            self.changed()
            self.make_ghost(pos)
            return
        self.set_tool("select")
        self.ghost_comp = None
        self.sel_comp, self.sel_pin = c["id"], None
        self.changed()

    def add_free_pin(self, pos):
        c = self.free_comp
        if c is None:
            return
        if self.panel.isVisible() and self.panel.mode == "free":
            c["pin_size"] = float(self.panel.gen.get("size") or c["pin_size"])
        self.app.push_undo()
        if not M.find_component(self.project, c["id"]):
            self.project["components"].append(c)
        c["pins"].append(M.new_pin(len(c["pins"]) + 1, pos.x(), pos.y()))
        self.sel_comp = c["id"]
        self.changed()
        self.app.status(f"{c['ref']}: pin {len(c['pins'])} marcado. Seguí con el pin {len(c['pins']) + 1} "
                        "o Enter para terminar.")

    def finish_free(self):
        c = self.free_comp
        self.set_tool("select")
        if c and M.find_component(self.project, c["id"]):
            self.select(c["id"])

    # ------------------------------------------------------------ edición
    def on_selected(self, fn):
        c = M.find_component(self.project, self.sel_comp) if self.sel_comp else None
        if not c:
            return
        self.app.push_undo()
        fn(c)
        self.changed()

    def duplicate_selected(self):
        if self.copy_sel(quiet=True):
            self.paste()

    def delete_selected(self):
        comps = self.selected_comps()
        if not comps:
            return
        self.app.push_undo()
        for c in comps:
            self.project["components"].remove(c)
        self.sel_comp = self.sel_pin = None
        self.close_edit()
        self.changed()
        if len(comps) > 1:
            self.app.status(f"{len(comps)} componentes eliminados (Ctrl+Z para deshacer)")

    def delete_pin(self, comp, pin):
        self.app.push_undo()
        comp["pins"].remove(pin)
        if self.sel_pin == pin["id"]:
            self.sel_pin = None
        self.changed()

    def add_pin_at(self, comp, pos):
        self.app.push_undo()
        nums = [int(q["num"]) for q in comp["pins"] if q["num"].isdigit()]
        comp["pins"].append(M.new_pin((max(nums) + 1) if nums else len(comp["pins"]) + 1, pos.x(), pos.y()))
        self.changed()

    def on_props(self):
        c = M.find_component(self.project, self.sel_comp) if self.sel_comp else None
        if not c:
            return
        new = {"ref": self.p_ref.text().strip() or c["ref"], "name": self.p_name.text().strip(),
               "value": self.p_value.text().strip(), "package": self.p_pkg.currentText().strip(),
               "side": self.p_side.currentData(), "notes": self.p_notes.text().strip(),
               "pin_size": self.get_psize(c["pin_size"])}
        if all(c[k] == v for k, v in new.items()):
            return
        self.app.push_undo()
        size_changed = abs(c["pin_size"] - new["pin_size"]) > 1e-6
        c.update(new)
        if size_changed and c.get("gen"):
            P.apply_gen(c, P.set_size(c["gen"], new["pin_size"]))
        self.last_side = c["side"]
        self.changed(props=False)
        self.props.setTitle(f"Componente seleccionado: {c['ref']}")

    def on_pin_cell(self, item):
        c = M.find_component(self.project, self.sel_comp) if self.sel_comp else None
        if not c or item.column() not in (0, 1):
            return
        pid = self.pins_table.item(item.row(), 0).data(Qt.UserRole)
        q = next((q for q in c["pins"] if q["id"] == pid), None)
        if not q:
            return
        key = "num" if item.column() == 0 else "name"
        val = item.text().strip()
        if q[key] == val:
            return
        self.app.push_undo()
        q[key] = val
        self.changed(props=False)

    def on_pin_row(self):
        rows = self.pins_table.selectionModel().selectedRows()
        if not rows:
            return
        pid = self.pins_table.item(rows[0].row(), 0).data(Qt.UserRole)
        self.sel_pin = pid
        for it in self.items.values():
            for p in it.pins:
                p.update()
        self.refresh_pin_panel()

    def on_pin_net(self, pid, combo):
        if getattr(self, "_building", False):
            return
        comp, pin = M.find_pin(self.project, pid)
        if pin is None:
            return
        net = combo.currentText().strip()
        if net != pin["net"]:
            QTimer.singleShot(0, lambda: self.assign_net(comp, pin, net, refresh_props=False))

    def on_tree(self, item):
        cid, pid = item.data(0, Qt.UserRole)
        self.select(cid, pid)
        it = self.items.get(cid)
        if it and not self.shows(it.comp):
            c = it.comp
            self.set_view("bottom" if c["side"] == "BOTTOM" else "top")

    def on_tree_double(self, item):
        cid, pid = item.data(0, Qt.UserRole)
        if pid:
            _, q = M.find_pin(self.project, pid)
            self.view.centerOn(q["x"], q["y"])
        else:
            it = self.items.get(cid)
            if it:
                self.view.fit(it.rect.adjusted(-it.rect.width(), -it.rect.height(), it.rect.width(),
                                               it.rect.height()))

    # ------------------------------------------------------------ nodos
    def on_net_combo(self):
        self.current_net = self.net_combo.currentData() or ""
        if self.current_net and self.tool != "net":
            self.set_tool("net")
        self.update_hint()

    def set_current_net(self, net):
        self.current_net = net
        self.refresh_nets()
        self.update_hint()

    def new_auto_net(self):
        self.app.push_undo()
        name = M.add_net(self.project, M.next_node_name(self.project))
        self.set_current_net(name)
        self.set_tool("net")
        self.app.set_dirty()
        self.app.status(f"Nodo actual: {name}. Hacé clic en los pines que lo forman.")

    def ask_net_name(self, title, default=""):
        items = [default] + [n for n in self.project["nets"] if n != default] + \
                [n for n in M.COMMON_NETS if n not in self.project["nets"] and n != default]
        name, ok = QInputDialog.getItem(self, title, "Nombre del nodo (elegí uno o escribí uno nuevo):",
                                        items, 0, True)
        return name.strip() if ok and name.strip() else None

    def new_named_net(self):
        name = self.ask_net_name("Nuevo nodo", M.next_node_name(self.project))
        if not name:
            return
        self.app.push_undo()
        M.add_net(self.project, name)
        self.set_current_net(name)
        self.set_tool("net")
        self.app.set_dirty()

    def assign_current(self, comp, pin):
        if not self.current_net:
            self.ask_net(comp, pin)
            return
        self.assign_net(comp, pin, self.current_net)

    def ask_net(self, comp, pin):
        default = pin["net"] or self.current_net or M.next_node_name(self.project)
        name = self.ask_net_name(f"{comp['ref']} · pin {pin['num']}", default)
        if name is None:
            return
        self.assign_net(comp, pin, name)
        self.set_current_net(name)

    def assign_net(self, comp, pin, net, refresh_props=True):
        if pin["net"] == net:
            return
        self.app.push_undo()
        if net:
            M.add_net(self.project, net)
        pin["net"] = net
        self.changed(scene=False, props=refresh_props)
        self.update_ratsnest()
        self.app.status(f"{comp['ref']}-{pin['num']} → {net or 'sin nodo'}")

    def pick_net(self, pin):
        if pin["net"]:
            self.set_current_net(pin["net"])
            self.app.status(f"Nodo actual: {pin['net']}")

    def on_net_list(self, item):
        """Clic en un nodo de la lista: asignarlo a los pines con clics (otro clic en el mismo: terminar)."""
        net = item.data(Qt.UserRole)
        if self.tool == "net" and net == self.current_net:
            self.set_tool("select")
            return
        self.set_current_net(net)
        self.set_highlight(net)
        if self.tool != "net":
            self.set_tool("net")
        self.update_hint()
        self.view.setFocus()
        self.app.status(f"Asignando {net}: clic en cada pin que lo forma · Esc o clic derecho termina")

    def selected_net(self):
        it = self.net_list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def rename_net(self):
        old = self.selected_net()
        if not old:
            return
        new, ok = QInputDialog.getText(self, "Renombrar nodo",
                                       f"Nuevo nombre para «{old}» (si ya existe, los nodos se unen):", text=old)
        new = new.strip()
        if not ok or not new or new == old:
            return
        if new in self.project["nets"] and QMessageBox.question(
                self, "Unir nodos", f"«{new}» ya existe. ¿Unir «{old}» con «{new}»?") != QMessageBox.Yes:
            return
        self.app.push_undo()
        M.rename_net(self.project, old, new)
        if self.current_net == old:
            self.current_net = new
        if self.highlight_net == old:
            self.highlight_net = new
        self.changed(scene=False)
        self.update_ratsnest()

    def color_net(self):
        net = self.selected_net()
        if not net:
            return
        col = QColorDialog.getColor(QColor(M.net_color(self.project, net)), self, f"Color de {net}")
        if col.isValid():
            self.app.push_undo()
            self.project["net_colors"][net] = col.name()
            self.changed(scene=False)
            self.update_ratsnest()

    def delete_net(self):
        net = self.selected_net()
        if not net:
            return
        n = len(M.pins_by_net(self.project).get(net, []))
        if n and QMessageBox.question(self, "Eliminar nodo",
                                      f"«{net}» está en {n} pin(es). ¿Quitarlo de todos?") != QMessageBox.Yes:
            return
        self.app.push_undo()
        M.delete_net(self.project, net)
        if self.current_net == net:
            self.current_net = ""
        if self.highlight_net == net:
            self.highlight_net = None
        self.changed(scene=False)
        self.update_ratsnest()

    # ------------------------------------------------------------ menús contextuales
    def pin_menu(self, comp, pin, gpos):
        self.select(comp["id"], pin["id"])
        menu = QMenu(self)
        menu.addSection(f"{comp['ref']} · pin {pin['num']}")
        acts = {}
        recent = ([self.current_net] if self.current_net else []) + \
                 [n for n in reversed(self.project["nets"]) if n != self.current_net][:9]
        for n in recent:
            pm = QPixmap(12, 12)
            pm.fill(QColor(M.net_color(self.project, n)))
            a = menu.addAction(QIcon(pm), f"Nodo {n}")
            a.setCheckable(True)
            a.setChecked(pin["net"] == n)
            acts[a] = ("net", n)
        acts[menu.addAction("Otro nodo / nuevo…")] = ("ask", None)
        acts[menu.addAction(f"Nuevo {M.next_node_name(self.project)}")] = ("auto", None)
        if pin["net"]:
            acts[menu.addAction("Quitar nodo")] = ("net", "")
            acts[menu.addAction(f"Resaltar {pin['net']}")] = ("hl", pin["net"])
        menu.addSeparator()
        acts[menu.addAction("Cambiar número / nombre del pin…")] = ("rename", None)
        acts[menu.addAction("Eliminar este pin")] = ("del", None)
        menu.addSeparator()
        cacts = self.comp_actions(menu.addMenu(f"Componente {comp['ref']}"), comp,
                                  QPointF(pin["x"] + comp["pin_size"] * 1.5, pin["y"]))
        chosen = menu.exec(gpos)
        if chosen in cacts:
            cacts[chosen]()
            return
        if chosen not in acts:
            return
        kind, val = acts[chosen]
        if kind == "net":
            self.assign_net(comp, pin, val)
        elif kind == "ask":
            self.ask_net(comp, pin)
        elif kind == "auto":
            name = M.next_node_name(self.project)
            self.assign_net(comp, pin, name)
            self.set_current_net(name)
        elif kind == "hl":
            self.set_highlight(val)
        elif kind == "rename":
            txt, ok = QInputDialog.getText(self, "Pin", "Número y nombre (ej.: «3 VCC» o solo «3»):",
                                           text=f"{pin['num']} {pin['name']}".strip())
            if ok and txt.strip():
                parts = txt.strip().split(None, 1)
                self.app.push_undo()
                pin["num"] = parts[0]
                pin["name"] = parts[1] if len(parts) > 1 else ""
                self.changed()
        elif kind == "del":
            self.delete_pin(comp, pin)

    def comp_actions(self, menu, comp, pos):
        """Agrega al menú las acciones del componente (con la tecla entre paréntesis); {acción: función}."""
        n = len(self.sel_ids)
        acts = {}

        def add(txt, fn):
            acts[menu.addAction(txt)] = fn
        if n <= 1:
            add("Dimensiones (E)", self.edit_geometry)
        add("Rotar 90° (R)", lambda: self.rotate_key())
        add("Girar… (Shift + rueda)", self.rotate_ask)
        add("Espejar (M)", self.mirror_key)
        menu.addSeparator()
        add("Copiar (Ctrl+C)", self.copy_sel)
        add("Cortar (Ctrl+X)", self.cut_sel)
        add("Duplicar (Ctrl+D)", self.duplicate_selected)
        if n <= 1:
            add("Agregar un pin aquí", lambda: self.add_pin_at(comp, pos))
        self.clear_menu(menu.addMenu("Limpiar pines"))
        side_menu = menu.addMenu("Montaje")
        for k, txt in M.SIDES:
            a = side_menu.addAction(txt)
            a.setCheckable(True)
            a.setChecked(comp["side"] == k)
            acts[a] = lambda k=k: self.set_side_sel(comp, k)
        menu.addSeparator()
        add("Eliminar (Supr)", self.delete_selected)
        return acts

    def set_side_sel(self, comp, side):
        self.app.push_undo()
        for c in self.selected_comps() or [comp]:
            c["side"] = side
        self.changed()

    def comp_menu(self, comp, gpos, pos):
        menu = QMenu(self)
        n = len(self.sel_ids)
        menu.addSection(comp["ref"] if n <= 1 else f"{n} componentes")
        acts = self.comp_actions(menu, comp, pos)
        chosen = menu.exec(gpos)
        if chosen in acts:
            acts[chosen]()

    def empty_menu(self, pos, gpos):
        menu = QMenu(self)
        a_add = menu.addAction("Agregar componente aquí")
        a_paste = menu.addAction("Pegar aquí (Ctrl+V)") if self.clip else None
        menu.addSeparator()
        a_fit = menu.addAction("Ver toda la placa (F)")
        chosen = menu.exec(gpos)
        if chosen == a_add:
            self.add_component()
            if self.tool == "place":
                self.place_at(pos)
        elif chosen is not None and chosen == a_paste:
            self.paste_comps = copy.deepcopy(self.clip)
            self.set_tool("paste")
            self.paste_at(pos)
        elif chosen == a_fit:
            self.view.fit(self.board_rect())
