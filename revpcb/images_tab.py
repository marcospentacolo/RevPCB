"""Módulo 1 — Imágenes: carga, geometría (perspectiva / recorte / rotación) y filtros."""
import copy

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame,
                               QGraphicsEllipseItem, QGraphicsItem, QGraphicsPathItem, QGraphicsPixmapItem, QGraphicsPolygonItem,
                               QGraphicsRectItem, QGraphicsScene, QGraphicsSimpleTextItem, QGridLayout,
                               QGroupBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea,
                               QSizePolicy, QSlider, QSpinBox, QSplitter, QToolButton, QVBoxLayout, QWidget)

from . import imaging
from .model import default_params
from .views import ZoomView

SIDE_TITLE = {"top": "Cara superior (componentes)", "bottom": "Cara inferior (soldaduras)"}
CORNER_NAMES = ["Arriba-izq.", "Arriba-der.", "Abajo-der.", "Abajo-izq."]

DENOISE = [("none", "Ninguno"), ("median", "Mediana (quita puntos sueltos)"),
           ("gaussian", "Suavizado gaussiano"), ("bilateral", "Bilateral (conserva los bordes)"),
           ("nlmeans", "Medias no locales (el más fuerte, lento)")]
CHANNELS = [("all", "Todos (color)"), ("r", "Solo rojo"), ("g", "Solo verde"), ("b", "Solo azul")]

# (clave, etiqueta, mínimo, máximo, divisor para mostrar, sufijo)
GROUPS = [
    ("Luz y color", [
        ("brightness", "Brillo", -100, 100, 1, ""),
        ("contrast", "Contraste", -100, 100, 1, ""),
        ("gamma", "Gamma (medios tonos)", 20, 300, 100, ""),
        ("saturation", "Saturación", -100, 150, 1, ""),
        ("hue", "Tono de color", -180, 180, 1, "°"),
        ("temperature", "Temperatura (frío ⇄ cálido)", -100, 100, 1, ""),
        ("auto_wb", "Balance de blancos automático", None),
    ]),
    ("Nitidez y detalle", [
        ("sharpness", "Nitidez", 0, 300, 1, " %"),
        ("sharp_radius", "Radio de nitidez", 3, 80, 10, " px"),
        ("clahe", "Contraste local (realza pistas)", 0, 10, 1, ""),
    ]),
    ("Filtro de ruido", [
        ("denoise", "Filtro", DENOISE),
        ("denoise_strength", "Intensidad", 1, 20, 1, ""),
    ]),
    ("Modo de vista", [
        ("channel", "Canal de color", CHANNELS),
        ("grayscale", "Escala de grises", None),
        ("invert", "Invertir (negativo)", None),
        ("threshold", "Blanco y negro adaptativo", None),
        ("threshold_block", "Tamaño de zona del umbral", 3, 151, 1, " px"),
    ]),
]


class SliderRow(QWidget):
    changed = Signal(object)

    def __init__(self, lo, hi, div, suffix, default):
        super().__init__()
        self.div, self.default = div, default
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(lo, hi)
        self.slider.setToolTip("Doble clic: volver al valor inicial")
        if div == 1:
            self.spin = QSpinBox()
            self.spin.setRange(lo, hi)
        else:
            self.spin = QDoubleSpinBox()
            self.spin.setDecimals(2 if div >= 100 else 1)
            self.spin.setSingleStep(1 / div * (5 if div >= 100 else 1))
            self.spin.setRange(lo / div, hi / div)
        self.spin.setSuffix(suffix)
        self.spin.setFixedWidth(78)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.spin)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        self.slider.mouseDoubleClickEvent = lambda e: self.set_value(self.default, emit=True)

    def _from_slider(self, v):
        self.spin.blockSignals(True)
        self.spin.setValue(v / self.div if self.div != 1 else v)
        self.spin.blockSignals(False)
        self.changed.emit(v)

    def _from_spin(self, v):
        iv = int(round(v * self.div))
        self.slider.blockSignals(True)
        self.slider.setValue(iv)
        self.slider.blockSignals(False)
        self.changed.emit(iv)

    def set_value(self, v, emit=False):
        self.slider.blockSignals(True)
        self.spin.blockSignals(True)
        self.slider.setValue(int(v))
        self.spin.setValue(v / self.div if self.div != 1 else int(v))
        self.slider.blockSignals(False)
        self.spin.blockSignals(False)
        if emit:
            self.changed.emit(int(v))


class CornerHandle(QGraphicsEllipseItem):
    R = 9

    def __init__(self, view, index):
        super().__init__(-self.R, -self.R, 2 * self.R, 2 * self.R)
        self.view, self.index = view, index
        self.setBrush(QColor(255, 210, 0, 110))
        self.setPen(QPen(QColor("#FFD000"), 2))
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIgnoresTransformations |
                      QGraphicsItem.ItemSendsGeometryChanges)
        self.setCursor(Qt.SizeAllCursor)
        self.setZValue(10)
        self.label = QGraphicsSimpleTextItem(f"{index + 1} {CORNER_NAMES[index]}", self)
        self.label.setBrush(QColor("#FFD000"))
        self.label.setFont(QFont("Segoe UI", 9, QFont.Bold))
        self.label.setPos(self.R + 3, -self.R - 4)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged:
            self.view.handle_moved(self)
        return super().itemChange(change, value)

    def mousePressEvent(self, e):
        self.view.loupe = self.pos()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self.view.loupe = None
        self.view.viewport().update()
        self.view.commit_quad()


class GeometryView(ZoomView):
    """Muestra la foto original y permite marcar esquinas o un recorte."""
    quadChanged = Signal(object)   # lista de 4 puntos o None

    def __init__(self):
        super().__init__(QGraphicsScene())
        self.pix_item = QGraphicsPixmapItem()
        self.pix_item.setTransformationMode(Qt.SmoothTransformation)
        self.scene().addItem(self.pix_item)
        self.poly = QGraphicsPolygonItem()
        self.poly.setPen(QPen(QColor("#FFD000"), 0))
        self.poly.setBrush(QColor(255, 208, 0, 28))
        self.scene().addItem(self.poly)
        self.handles = []
        self.mode = None        # None | "click4" | "rect"
        self.clicks = []
        self.click_marks = []
        self.rect_start = None
        self.rect_item = None
        self.loupe = None
        self.pixmap = None

    def set_image(self, pixmap, quad):
        self.pixmap = pixmap
        self.pix_item.setPixmap(pixmap if pixmap else QPixmap())
        r = QRectF(pixmap.rect()) if pixmap else QRectF(0, 0, 100, 100)
        m = max(r.width(), r.height()) * 0.05
        self.setSceneRect(r.adjusted(-m, -m, m, m))
        self.set_quad(quad)

    def set_quad(self, quad):
        for h in self.handles:
            self.scene().removeItem(h)
        self.handles = []
        if quad:
            for i, (x, y) in enumerate(quad):
                h = CornerHandle(self, i)
                h.setPos(x, y)
                self.scene().addItem(h)
                self.handles.append(h)
        self.update_poly()

    def update_poly(self):
        if len(self.handles) == 4:
            self.poly.setPolygon(QPolygonF([h.pos() for h in self.handles]))
            self.poly.show()
        else:
            self.poly.hide()

    def handle_moved(self, h):
        self.loupe = h.pos() if self.loupe is not None else None
        self.update_poly()
        self.viewport().update()

    def commit_quad(self):
        if len(self.handles) == 4:
            self.quadChanged.emit([[h.pos().x(), h.pos().y()] for h in self.handles])

    def start_mode(self, mode):
        self.cancel_mode()
        self.mode = mode
        self.viewport().setCursor(Qt.CrossCursor)

    def cancel_mode(self):
        self.mode = None
        self.clicks = []
        for m in self.click_marks:
            self.scene().removeItem(m)
        self.click_marks = []
        if self.rect_item:
            self.scene().removeItem(self.rect_item)
            self.rect_item = None
        self.rect_start = None
        self.loupe = None
        self.viewport().unsetCursor()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.mode and self.pixmap:
            p = self.mapToScene(e.position().toPoint())
            if self.mode == "click4":
                self.clicks.append([p.x(), p.y()])
                mark = QGraphicsEllipseItem(-6, -6, 12, 12)
                mark.setFlag(QGraphicsItem.ItemIgnoresTransformations)
                mark.setPen(QPen(QColor("#FFD000"), 2))
                mark.setPos(p)
                self.scene().addItem(mark)
                self.click_marks.append(mark)
                if len(self.clicks) == 4:
                    quad = imaging.order_corners(self.clicks)
                    self.cancel_mode()
                    self.set_quad(quad)
                    self.quadChanged.emit(quad)
                return
            if self.mode == "rect":
                self.rect_start = p
                self.rect_item = QGraphicsRectItem(QRectF(p, p))
                self.rect_item.setPen(QPen(QColor("#FFD000"), 0, Qt.DashLine))
                self.scene().addItem(self.rect_item)
                return
        if e.button() == Qt.LeftButton:
            item = self.itemAt(e.position().toPoint())
            while item is not None and not isinstance(item, CornerHandle):
                item = item.parentItem()
            if item is None:
                self.start_pan(e)
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.mode in ("click4", "rect") and self.pixmap:
            self.loupe = self.mapToScene(e.position().toPoint())
            self.viewport().update()
        if self.mode == "rect" and self.rect_start is not None:
            p = self.mapToScene(e.position().toPoint())
            self.rect_item.setRect(QRectF(self.rect_start, p).normalized())
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.mode == "rect" and self.rect_start is not None:
            r = self.rect_item.rect().intersected(QRectF(self.pixmap.rect()))
            self.cancel_mode()
            if r.width() > 10 and r.height() > 10:
                quad = [[r.left(), r.top()], [r.right(), r.top()], [r.right(), r.bottom()], [r.left(), r.bottom()]]
                self.set_quad(quad)
                self.quadChanged.emit(quad)
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.mode:
            self.cancel_mode()
            return
        super().keyPressEvent(e)

    def drawForeground(self, painter, rect):
        if self.loupe is None or not self.pixmap:
            return
        painter.save()
        painter.resetTransform()
        size, zoom = 220, 4.0
        src_half = size / zoom / 2
        p = self.loupe
        src = QRectF(p.x() - src_half, p.y() - src_half, 2 * src_half, 2 * src_half)
        vp = self.mapFromScene(p)
        x = 12 if vp.x() > size + 40 or vp.y() > size + 40 else self.viewport().width() - size - 12
        target = QRectF(x, 12, size, size)
        painter.fillRect(target, QColor("#000"))
        painter.drawPixmap(target, self.pixmap, src)
        painter.setPen(QPen(QColor("#FFD000"), 1))
        painter.drawRect(target)
        c = target.center()
        painter.drawLine(QPointF(c.x() - 14, c.y()), QPointF(c.x() + 14, c.y()))
        painter.drawLine(QPointF(c.x(), c.y() - 14), QPointF(c.x(), c.y() + 14))
        painter.restore()


class ResultView(ZoomView):
    def __init__(self):
        super().__init__(QGraphicsScene())
        self.pix_item = QGraphicsPixmapItem()
        self.pix_item.setTransformationMode(Qt.SmoothTransformation)
        self.scene().addItem(self.pix_item)
        self.setDragMode(ZoomView.ScrollHandDrag)

    def set_pixmap(self, pixmap):
        first = self.pix_item.pixmap().isNull() or self.pix_item.pixmap().size() != (pixmap.size() if pixmap else None)
        self.pix_item.setPixmap(pixmap if pixmap else QPixmap())
        if pixmap:
            self.setSceneRect(QRectF(pixmap.rect()))
        return first


ALIGN_COLORS = ["#FF5252", "#40C4FF", "#69F0AE", "#FFD740", "#E040FB", "#FF6E40", "#B2FF59", "#18FFFF"]


class AlignHandle(QGraphicsEllipseItem):
    """Punto de alineación numerado; se arrastra para ajustarlo (con lupa) y con clic derecho se borra."""
    R = 8

    def __init__(self, view, index):
        super().__init__(-self.R, -self.R, 2 * self.R, 2 * self.R)
        self.view, self.index = view, index
        col = QColor(ALIGN_COLORS[index % len(ALIGN_COLORS)])
        fill = QColor(col)
        fill.setAlpha(60)
        self.setBrush(fill)
        self.setPen(QPen(col, 2))
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIgnoresTransformations |
                      QGraphicsItem.ItemSendsGeometryChanges)
        self.setCursor(Qt.SizeAllCursor)
        self.setZValue(10)
        cross = QGraphicsPathItem(self)
        from PySide6.QtGui import QPainterPath
        path = QPainterPath()
        path.moveTo(-self.R - 4, 0)
        path.lineTo(self.R + 4, 0)
        path.moveTo(0, -self.R - 4)
        path.lineTo(0, self.R + 4)
        cross.setPath(path)
        cross.setPen(QPen(col, 1))
        self.label = QGraphicsSimpleTextItem(str(index + 1), self)
        self.label.setBrush(col)
        self.label.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.label.setPos(self.R + 2, -self.R - 12)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged and self.view.loupe is not None:
            self.view.loupe = self.pos()
            self.view.viewport().update()
        return super().itemChange(change, value)

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            v, i = self.view, self.index      # diferido: la lista de puntos se rehace y este ítem se borra
            QTimer.singleShot(0, lambda: v.tab.delete_align_point(v.which, i))
            e.accept()
            return
        self.view.loupe = self.pos()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self.view.loupe = None
        self.view.viewport().update()
        v, i, pos = self.view, self.index, QPointF(self.pos())
        QTimer.singleShot(0, lambda: v.tab.move_align_point(v.which, i, pos))


class AlignView(ResultView):
    """Una de las dos caras para marcar los puntos de alineación (clic = punto nuevo, arrastrar = mover la vista)."""
    TITLES = {"top": "CARA SUPERIOR (referencia)", "bottom": "CARA INFERIOR (vista a través: se va a ajustar)"}

    def __init__(self, tab, which):
        super().__init__()
        self.tab, self.which = tab, which
        self.setDragMode(ZoomView.NoDrag)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.handles = []
        self.loupe = None
        self.hover = None
        self._press = None
        self._panning = False

    def set_points(self, pts):
        for h in self.handles:
            self.scene().removeItem(h)
        self.handles = []
        r = self.sceneRect()
        for i, (u, v) in enumerate(pts):
            h = AlignHandle(self, i)
            h.setPos(u * r.width(), v * r.height())
            self.scene().addItem(h)
            self.handles.append(h)
        self.viewport().update()

    def handle_at(self, vpos):
        it = self.itemAt(vpos)
        while it is not None and not isinstance(it, AlignHandle):
            it = it.parentItem()
        return it

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.handle_at(e.position().toPoint()) is None:
            self._press = e.position()
            self._panning = False
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        p = self.mapToScene(e.position().toPoint())
        if self._press is not None:
            d = e.position() - self._press
            if self._panning or d.manhattanLength() > 5:
                self._panning = True
                self._press = e.position()
                self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
                self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
                self.viewport().setCursor(Qt.ClosedHandCursor)
            return
        if self.loupe is None:
            self.hover = p if self.sceneRect().contains(p) else None
            self.viewport().update()
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._press is not None:
            panned, self._press, self._panning = self._panning, None, False
            self.viewport().setCursor(Qt.CrossCursor)
            if not panned:
                p = self.mapToScene(e.position().toPoint())
                if self.sceneRect().contains(p):
                    self.tab.add_align_point(self.which, p)
            return
        super().mouseReleaseEvent(e)

    def leaveEvent(self, e):
        self.hover = None
        self.viewport().update()
        super().leaveEvent(e)

    def drawForeground(self, painter, rect):
        painter.save()
        painter.resetTransform()
        f = QFont("Segoe UI", 9, QFont.Bold)
        painter.setFont(f)
        txt = self.TITLES[self.which]
        w = painter.fontMetrics().horizontalAdvance(txt) + 12
        painter.fillRect(QRectF(4, 4, w, 20), QColor(0, 0, 0, 170))
        painter.setPen(QColor("#4FC3F7") if self.which == "top" else QColor("#F06292"))
        painter.drawText(QRectF(4, 4, w, 20), Qt.AlignCenter, txt)
        nxt = self.tab.next_align_index(self.which)
        if nxt is not None:
            t2 = f"Próximo clic: punto {nxt + 1}"
            w2 = painter.fontMetrics().horizontalAdvance(t2) + 12
            painter.fillRect(QRectF(4, 27, w2, 20), QColor(0, 0, 0, 170))
            painter.setPen(QColor(ALIGN_COLORS[nxt % len(ALIGN_COLORS)]))
            painter.drawText(QRectF(4, 27, w2, 20), Qt.AlignCenter, t2)
        painter.restore()
        p = self.loupe if self.loupe is not None else self.hover
        pm = self.pix_item.pixmap()
        if p is None or pm.isNull():
            return
        painter.save()
        painter.resetTransform()
        size, zoom = 200, 4.0
        half = size / zoom / 2          # en píxeles de la imagen (lupa ×4)
        src = QRectF(p.x() - half, p.y() - half, 2 * half, 2 * half)
        vp = self.mapFromScene(p)
        vw = self.viewport().width()
        x = vw - size - 10 if vp.x() < vw / 2 else 10
        target = QRectF(x, self.viewport().height() - size - 10, size, size)
        painter.fillRect(target, QColor("#000"))
        painter.drawPixmap(target, pm, src)
        painter.setPen(QPen(QColor("#FFD000"), 1))
        painter.drawRect(target)
        c = target.center()
        painter.drawLine(QPointF(c.x() - 14, c.y()), QPointF(c.x() + 14, c.y()))
        painter.drawLine(QPointF(c.x(), c.y() - 14), QPointF(c.x(), c.y() + 14))
        painter.restore()


class SideCard(QFrame):
    def __init__(self, tab, side):
        super().__init__()
        self.tab, self.side = tab, side
        self.setFrameShape(QFrame.StyledPanel)
        self.setCursor(Qt.PointingHandCursor)
        lay = QGridLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        self.title = QLabel(f"<b>{SIDE_TITLE[side]}</b>")
        self.thumb = QLabel("sin imagen")
        self.thumb.setFixedSize(120, 84)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setStyleSheet("background:#111; color:#777; border:1px solid #333;")
        self.b_load = QPushButton("Cargar…")
        self.b_del = QPushButton("Quitar")
        lay.addWidget(self.title, 0, 0, 1, 2)
        lay.addWidget(self.thumb, 1, 0, 2, 1)
        lay.addWidget(self.b_load, 1, 1)
        lay.addWidget(self.b_del, 2, 1)
        self.b_load.clicked.connect(lambda: tab.load_image(side))
        self.b_del.clicked.connect(lambda: tab.remove_image(side))

    def mousePressEvent(self, e):
        self.tab.select_side(self.side)

    def set_selected(self, sel):
        self.setStyleSheet("SideCard{border:2px solid #4FC3F7; border-radius:4px}" if sel else
                           "SideCard{border:2px solid transparent}")


class ImagesTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.side = "top"
        self.widgets = {}
        self.build()
        app.processor.done.connect(self.on_processed)

    # ------------------------------------------------------------ interfaz
    def build(self):
        split = QSplitter(Qt.Horizontal)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(split)

        # ---- izquierda
        left = QWidget()
        ll = QVBoxLayout(left)
        self.cards = {s: SideCard(self, s) for s in ("top", "bottom")}
        g = QGroupBox("1. Fotos de la placa")
        gl = QVBoxLayout(g)
        for c in self.cards.values():
            gl.addWidget(c)
        hint = QLabel("Para doble faz cargá las dos caras. Hacé clic en una tarjeta para editarla.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#999")
        gl.addWidget(hint)
        ll.addWidget(g)

        g = QGroupBox("2. Encuadre (vista de frente)")
        gl = QVBoxLayout(g)
        self.b_detect = QPushButton("Detectar la placa automáticamente")
        self.b_corners = QPushButton("Marcar 4 esquinas con clics")
        self.b_rect = QPushButton("Recorte rectangular")
        self.b_noquad = QPushButton("Quitar perspectiva / recorte")
        for b, tip in ((self.b_detect, "Busca el borde de la placa y lo endereza"),
                       (self.b_corners, "Hacé clic en las 4 esquinas de la placa (en cualquier orden). "
                                        "Después podés arrastrarlas para ajustar con la lupa."),
                       (self.b_rect, "Arrastrá un rectángulo sobre la foto"),
                       (self.b_noquad, "Usar la foto entera")):
            b.setToolTip(tip)
            gl.addWidget(b)
        row = QHBoxLayout()
        self.b_rot_l = QToolButton(text="⟲ 90°")
        self.b_rot_r = QToolButton(text="⟳ 90°")
        self.b_flip_h = QToolButton(text="⇋ Espejar")
        self.b_flip_v = QToolButton(text="⇵ Espejar")
        for b in (self.b_rot_l, self.b_rot_r, self.b_flip_h, self.b_flip_v):
            row.addWidget(b)
        gl.addLayout(row)
        self.flip_row = QWidget()
        fl = QVBoxLayout(self.flip_row)
        fl.setContentsMargins(0, 4, 0, 0)
        fl.addWidget(QLabel("¿Cómo diste vuelta la placa para sacar esta foto?"))
        self.board_flip = QComboBox()
        self.board_flip.addItem("Como una página de libro (izquierda ⇄ derecha)", "h")
        self.board_flip.addItem("De arriba hacia abajo", "v")
        self.board_flip.addItem("No está espejada (ya alineada con la superior)", "none")
        fl.addWidget(self.board_flip)
        gl.addWidget(self.flip_row)
        ll.addWidget(g)

        g = QGroupBox("3. Tamaño real (opcional)")
        gf = QFormLayout(g)
        self.mm_w = QDoubleSpinBox()
        self.mm_h = QDoubleSpinBox()
        for s in (self.mm_w, self.mm_h):
            s.setRange(0, 2000)
            s.setDecimals(1)
            s.setSuffix(" mm")
            s.setSpecialValueText("—")
        gf.addRow("Ancho:", self.mm_w)
        gf.addRow("Alto:", self.mm_h)
        self.scale_lbl = QLabel()
        self.scale_lbl.setStyleSheet("color:#999")
        self.scale_lbl.setWordWrap(True)
        gf.addRow(self.scale_lbl)
        ll.addWidget(g)

        g = QGroupBox("4. Alinear las dos caras")
        gl = QVBoxLayout(g)
        self.b_align_start = QPushButton("Marcar puntos en las dos caras")
        self.b_align_start.setToolTip("Marcá 3 o más puntos que se vean en las dos caras (agujeros, pads pasantes, "
                                      "esquinas) primero en una y después los mismos en la otra, en el mismo orden. "
                                      "La cara inferior se ajusta sola en tamaño, posición, giro y perspectiva.")
        row = QHBoxLayout()
        self.b_align_undo = QPushButton("Borrar último")
        self.b_align_clear = QPushButton("Quitar alineación")
        row.addWidget(self.b_align_undo)
        row.addWidget(self.b_align_clear)
        self.align_lbl = QLabel()
        self.align_lbl.setWordWrap(True)
        self.align_lbl.setStyleSheet("color:#bbb")
        gl.addWidget(self.b_align_start)
        gl.addLayout(row)
        gl.addWidget(self.align_lbl)
        ll.addWidget(g)
        ll.addStretch(1)
        left_scroll = QScrollArea()          # con poca pantalla, la columna se desplaza en vez de agrandar la ventana
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QScrollArea.NoFrame)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left_scroll.setWidget(left)
        left_scroll.setMinimumWidth(240)
        left_scroll.setMaximumWidth(360)
        split.addWidget(left_scroll)
        self.left_col = left_scroll

        # ---- centro
        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self.b_geo = QPushButton("Encuadre")
        self.b_geo.setToolTip("Foto original, para marcar el encuadre")
        self.b_res = QPushButton("Resultado")
        self.b_ovl = QPushButton("Superponer")
        self.b_ovl.setToolTip("Ver una cara sobre la otra (ya alineadas) con la transparencia que elijas")
        self.b_cmp = QPushButton("◐ Original")
        self.b_cmp.setToolTip("Mantené apretado para ver la foto original")
        self.b_align = QPushButton("Alinear")
        self.b_align.setToolTip("Las dos caras lado a lado para marcar puntos iguales y alinearlas")
        for b in (self.b_geo, self.b_res, self.b_ovl, self.b_align):
            b.setCheckable(True)
        grp = QButtonGroup(self)
        grp.addButton(self.b_geo)
        grp.addButton(self.b_res)
        grp.addButton(self.b_ovl)
        grp.addButton(self.b_align)
        self.b_res.setChecked(True)
        self.b_fit = QPushButton("Ajustar")
        self.b_fit.setToolTip("Ver la foto entera en la ventana")
        bar.addWidget(self.b_geo)
        bar.addWidget(self.b_res)
        bar.addWidget(self.b_ovl)
        bar.addWidget(self.b_align)
        bar.addWidget(self.b_cmp)
        bar.addStretch(1)
        self.busy = QLabel()
        self.busy.setStyleSheet("color:#FFB74D")
        bar.addWidget(self.busy)
        bar.addWidget(self.b_fit)
        cl.addLayout(bar)
        self.hint = QLabel()
        self.hint.setStyleSheet("background:#2a2d33; color:#ddd; padding:5px; border-radius:3px")
        self.hint.setWordWrap(True)
        cl.addWidget(self.hint)
        self.ovl_bar = QWidget()
        ob = QHBoxLayout(self.ovl_bar)
        ob.setContentsMargins(0, 0, 0, 0)
        ob.addWidget(QLabel("Mezcla:"))
        self.ovl_slider = QSlider(Qt.Horizontal)
        self.ovl_slider.setRange(0, 100)
        self.ovl_slider.setMaximumWidth(320)
        ob.addWidget(self.ovl_slider, 1)
        self.ovl_lbl = QLabel()
        self.ovl_lbl.setMinimumWidth(230)
        self.ovl_lbl.setStyleSheet("font-weight:bold")
        ob.addWidget(self.ovl_lbl)
        self.b_swap = QPushButton("⇅ Invertir caras")
        self.b_swap.setToolTip("Cambia cuál de las dos caras lleva el porcentaje elegido")
        ob.addWidget(self.b_swap)
        ob.addStretch(1)
        cl.addWidget(self.ovl_bar)
        self.geo_view = GeometryView()
        self.res_view = ResultView()
        self.ovl_view = ResultView()
        self.ovl_back = self.ovl_view.pix_item
        self.ovl_front = QGraphicsPixmapItem()
        self.ovl_front.setTransformationMode(Qt.SmoothTransformation)
        self.ovl_view.scene().addItem(self.ovl_front)
        cl.addWidget(self.geo_view, 1)
        cl.addWidget(self.res_view, 1)
        cl.addWidget(self.ovl_view, 1)
        self.align_box = QSplitter(Qt.Horizontal)
        self.align_top = AlignView(self, "top")
        self.align_bot = AlignView(self, "bottom")
        self.align_box.addWidget(self.align_top)
        self.align_box.addWidget(self.align_bot)
        for v in (self.align_top, self.align_bot):
            v.viewport().setCursor(Qt.CrossCursor)
        cl.addWidget(self.align_box, 1)
        split.addWidget(center)

        # ---- derecha: ajustes
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(4, 4, 4, 4)
        top = QHBoxLayout()
        top.addWidget(QLabel("Ajuste rápido:"))
        self.presets = QComboBox()
        self.presets.addItems(list(imaging.PRESETS))
        top.addWidget(self.presets, 1)
        rl.addLayout(top)
        for title, items in GROUPS:
            g = QGroupBox(title)
            form = QFormLayout(g)
            form.setLabelAlignment(Qt.AlignLeft)
            for item in items:
                key, label = item[0], item[1]
                dflt = default_params()[key]
                if len(item) == 3 and item[2] is None:
                    w = QCheckBox(label)
                    w.toggled.connect(lambda v, k=key: self.set_param(k, v))
                    form.addRow(w)
                elif len(item) == 3:
                    w = QComboBox()
                    for val, txt in item[2]:
                        w.addItem(txt, val)
                    w.currentIndexChanged.connect(lambda i, k=key, c=w: self.set_param(k, c.itemData(i)))
                    form.addRow(label + ":", w)
                else:
                    _, _, lo, hi, div, suf = item
                    w = SliderRow(lo, hi, div, suf, dflt)
                    w.changed.connect(lambda v, k=key: self.set_param(k, v))
                    form.addRow(label + ":", w)
                self.widgets[key] = w
            rl.addWidget(g)
        row = QHBoxLayout()
        self.b_reset = QPushButton("Restablecer")
        self.b_copy = QPushButton("Copiar ajustes a la otra cara")
        row.addWidget(self.b_reset)
        row.addWidget(self.b_copy)
        rl.addLayout(row)
        rl.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(right)
        scroll.setMinimumWidth(260)
        split.addWidget(scroll)
        self.right_col = scroll
        split.setStretchFactor(1, 1)
        split.setSizes([300, 900, 380])

        # señales
        self.b_detect.clicked.connect(self.detect)
        self.b_corners.clicked.connect(lambda: self.start_geo_mode("click4"))
        self.b_rect.clicked.connect(lambda: self.start_geo_mode("rect"))
        self.b_noquad.clicked.connect(lambda: self.set_quad(None))
        self.b_rot_l.clicked.connect(lambda: self.rotate(-90))
        self.b_rot_r.clicked.connect(lambda: self.rotate(90))
        self.b_flip_h.clicked.connect(lambda: self.toggle("flip_h"))
        self.b_flip_v.clicked.connect(lambda: self.toggle("flip_v"))
        self.board_flip.currentIndexChanged.connect(self.set_board_flip)
        self.mm_w.valueChanged.connect(self.set_mm)
        self.mm_h.valueChanged.connect(self.set_mm)
        self.b_geo.toggled.connect(self.update_mode)
        self.b_ovl.toggled.connect(self.update_mode)
        self.b_align.toggled.connect(self.update_mode)
        self.b_align_start.clicked.connect(self.start_align)
        self.b_align_undo.clicked.connect(self.undo_align_point)
        self.b_align_clear.clicked.connect(self.clear_align)
        self.ovl_slider.valueChanged.connect(lambda v: self.app.set_overlay(mix=v))
        self.b_swap.clicked.connect(lambda: self.app.set_overlay(swap=True))
        self.b_cmp.pressed.connect(lambda: self.compare(True))
        self.b_cmp.released.connect(lambda: self.compare(False))
        self.b_fit.clicked.connect(self.fit)
        self.geo_view.quadChanged.connect(self.set_quad)
        self.presets.activated.connect(self.apply_preset)
        self.b_reset.clicked.connect(lambda: self.apply_params(default_params()))
        self.b_copy.clicked.connect(self.copy_to_other)
        self.select_side("top")

    # ------------------------------------------------------------ estado
    @property
    def info(self):
        return self.app.project["images"].get(self.side)

    def select_side(self, side):
        self.side = side
        for s, c in self.cards.items():
            c.set_selected(s == side)
        self.geo_view.cancel_mode()
        self.refresh()

    def refresh(self):
        """Vuelve a cargar todo desde el proyecto (después de abrir, deshacer, etc.)."""
        p = self.app.project
        for s, card in self.cards.items():
            pm = self.app.original_pixmap(s)
            card.thumb.setPixmap(pm.scaled(card.thumb.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                                 if pm else QPixmap())
            if not pm:
                card.thumb.setText("sin imagen")
            card.b_del.setEnabled(pm is not None)
        info = self.info
        has = info is not None
        for w in (self.b_detect, self.b_corners, self.b_rect, self.b_noquad, self.b_rot_l, self.b_rot_r,
                  self.b_flip_h, self.b_flip_v, self.presets, self.b_reset, self.b_copy, self.board_flip):
            w.setEnabled(has)
        for w in self.widgets.values():
            w.setEnabled(has)
        self.flip_row.setVisible(self.side == "bottom")
        for s in (self.mm_w, self.mm_h):
            s.blockSignals(True)
        self.mm_w.setValue(p["board"]["width_mm"])
        self.mm_h.setValue(p["board"]["height_mm"])
        for s in (self.mm_w, self.mm_h):
            s.blockSignals(False)
        self.update_scale_label()
        params = info["params"] if has else default_params()
        self.show_params(params)
        if has:
            self.board_flip.blockSignals(True)
            self.board_flip.setCurrentIndex(max(0, self.board_flip.findData(info["board_flip"])))
            self.board_flip.blockSignals(False)
        self.geo_view.set_image(self.app.original_pixmap(self.side), info["quad"] if has else None)
        cached = self.app.processed(self.side)
        self.res_view.set_pixmap(imaging.to_pixmap(cached) if cached is not None else None)
        if has and cached is None:
            self.app.request_process(self.side)
        self.b_ovl.setEnabled(all(s in p["images"] for s in ("top", "bottom")))
        if not self.b_ovl.isEnabled() and (self.b_ovl.isChecked() or self.b_align.isChecked()):
            self.b_res.setChecked(True)
        self.update_align()
        self.update_overlay()
        self.update_mode()
        QTimer.singleShot(0, self.fit)

    def show_params(self, params):
        for key, w in self.widgets.items():
            v = params.get(key, default_params()[key])
            w.blockSignals(True)
            if isinstance(w, QCheckBox):
                w.setChecked(bool(v))
            elif isinstance(w, QComboBox):
                w.setCurrentIndex(max(0, w.findData(v)))
            else:
                w.set_value(v)
            w.blockSignals(False)

    def update_overlay(self):
        ov = self.app.project["overlay"]
        front, back = ov["front"], ("bottom" if ov["front"] == "top" else "top")
        self.ovl_slider.blockSignals(True)
        self.ovl_slider.setValue(ov["mix"])
        self.ovl_slider.blockSignals(False)
        name = {"top": "Superior", "bottom": "Inferior"}
        self.ovl_lbl.setText(f"{name[front]} {ov['mix']} %  ·  {name[back]} {100 - ov['mix']} %")
        if not self.b_ovl.isChecked():
            return
        pf, pb = self.app.board_pixmap(front), self.app.board_pixmap(back)
        first = self.ovl_back.pixmap().isNull()
        self.ovl_back.setPixmap(pb or QPixmap())
        self.ovl_front.setPixmap(pf or QPixmap())
        self.ovl_front.setOpacity(ov["mix"] / 100 if pb else 1.0)
        w, h = self.app.board_size()
        self.ovl_view.setSceneRect(QRectF(0, 0, w, h))
        if first and (pf or pb):
            QTimer.singleShot(0, self.ovl_view.fit)

    def update_mode(self):
        geo = self.b_geo.isChecked()
        ovl = self.b_ovl.isChecked()
        aln = self.b_align.isChecked()
        self.geo_view.setVisible(geo)
        self.res_view.setVisible(not geo and not ovl and not aln)
        self.ovl_view.setVisible(ovl)
        self.ovl_bar.setVisible(ovl)
        self.align_box.setVisible(aln)
        self.b_cmp.setEnabled(not geo and not ovl and not aln)
        if aln:
            # placas muy alargadas: una cara arriba de la otra en vez de lado a lado, así se ven más grandes
            w, h = self.app.board_size()
            self.align_box.setOrientation(Qt.Vertical if w > 1.6 * h else Qt.Horizontal)
            self.update_align()
            self.hint.setText("<b>Alinear caras:</b> hacé clic en un punto que se vea en las dos caras (un agujero, un "
                              "pad pasante, una esquina) en la superior y después el mismo en la inferior; repetí "
                              "con 3 o más puntos bien separados, en el mismo orden (los colores y números indican "
                              "los pares). Arrastrá un punto para ajustarlo (sale una lupa) · clic derecho lo borra · "
                              "arrastrar en vacío o rueda: mover y zoom. Después mirá «Superponer».")
            return
        if ovl:
            self.update_overlay()
            both = all(s in self.app.project["images"] for s in ("top", "bottom"))
            self.hint.setText("Superposición: las dos caras alineadas en el plano de la placa (la inferior se ve "
                              "espejada, como mirando a través). Mové «Mezcla» para elegir cuánto se ve cada una e "
                              "«Invertir caras» para cambiar cuál va adelante." if both else
                              "Superposición: cargá las dos caras para verlas una sobre la otra.")
            return
        if self.info is None:
            self.hint.setText(f"<b>{SIDE_TITLE[self.side]}:</b> cargá una foto con el botón «Cargar…». "
                              "Conviene sacarla de frente, con buena luz pareja y sin flash directo.")
        elif geo:
            self.hint.setText("Encuadre: usá «Detectar la placa», «Marcar 4 esquinas» o «Recorte rectangular». "
                              "Las esquinas amarillas se pueden arrastrar (aparece una lupa). "
                              "Rueda del mouse: zoom · botón del medio o arrastrar en vacío: mover.")
        else:
            self.hint.setText("Resultado: así se verá la cara en el módulo 2. Ajustá color, nitidez y ruido a la "
                              "derecha. Mantené apretado «◐» para comparar con la foto sin filtros.")

    def compare(self, on):
        if self.info is None or self.b_geo.isChecked() or self.b_ovl.isChecked():
            return
        if on:
            geo = self.app.geometry_image(self.side)
            if geo is not None:
                self.res_view.set_pixmap(imaging.to_pixmap(geo))
        else:
            img = self.app.processed(self.side)
            if img is not None:
                self.res_view.set_pixmap(imaging.to_pixmap(img))

    def fit(self):
        self.geo_view.fit()
        self.res_view.fit()
        self.ovl_view.fit()
        self.align_top.fit()
        self.align_bot.fit()

    def update_scale_label(self):
        b = self.app.project["board"]
        if b.get("ppm"):
            self.scale_lbl.setText(f"Plano: {b['w']} × {b['h']} px · escala calibrada: {b['ppm']:.2f} px/mm "
                                   "(se cambia con «Calibrar escala» en el módulo 2).")
        elif b["w"] and b["width_mm"]:
            self.scale_lbl.setText(f"Plano: {b['w']} × {b['h']} px · {b['w'] / b['width_mm']:.1f} px/mm. "
                                   "El paso de pines se propone en mm.")
        elif b["w"]:
            self.scale_lbl.setText(f"Plano: {b['w']} × {b['h']} px. Con el tamaño real, el encuadre respeta la "
                                   "proporción exacta y los pines se proponen a 2,54 mm.")
        else:
            self.scale_lbl.setText("Con el tamaño real, el encuadre respeta la proporción exacta.")

    # ------------------------------------------------------------ acciones
    def load_image(self, side):
        if self.app.load_image_dialog(side):
            self.select_side(side)
            self.b_res.setChecked(True)

    def remove_image(self, side):
        if side not in self.app.project["images"]:
            return
        if QMessageBox.question(self, "Quitar imagen", f"¿Quitar la foto de la {SIDE_TITLE[side].lower()}?") \
                != QMessageBox.Yes:
            return
        self.app.push_undo()
        del self.app.project["images"][side]
        self.app.images_changed(side)
        self.refresh()

    def start_geo_mode(self, mode):
        self.b_geo.setChecked(True)
        self.geo_view.start_mode(mode)
        self.hint.setText("Hacé clic en las 4 esquinas de la placa (Esc cancela)." if mode == "click4" else
                          "Arrastrá un rectángulo sobre la zona a conservar (Esc cancela).")

    def detect(self):
        img = self.app.original(self.side)
        if img is None:
            return
        quad = imaging.detect_board(img)
        if not quad:
            QMessageBox.information(self, "Detectar placa", "No encontré un contorno claro. Marcá las 4 esquinas "
                                                            "a mano.")
            return
        self.b_geo.setChecked(True)
        self.geo_view.set_quad(quad)
        self.set_quad(quad)

    def set_quad(self, quad):
        if self.info is None:
            return
        self.app.push_undo()
        self.info["quad"] = quad
        if quad is None:
            self.geo_view.set_quad(None)
        self.app.images_changed(self.side)

    def rotate(self, deg):
        if self.info is None:
            return
        self.app.push_undo()
        self.info["rotate"] = (self.info["rotate"] + deg) % 360
        self.app.images_changed(self.side)
        self.b_res.setChecked(True)

    def toggle(self, key):
        if self.info is None:
            return
        self.app.push_undo()
        self.info[key] = not self.info[key]
        self.app.images_changed(self.side)
        self.b_res.setChecked(True)

    def set_board_flip(self):
        if self.info is None:
            return
        self.app.push_undo()
        self.info["board_flip"] = self.board_flip.currentData()
        self.app.images_changed(self.side, reprocess=False)

    def set_mm(self):
        self.app.touch_undo()
        b = self.app.project["board"]
        b["width_mm"], b["height_mm"] = self.mm_w.value(), self.mm_h.value()
        for s in self.app.project["images"]:
            self.app.images_changed(s)
        self.update_scale_label()

    def set_param(self, key, value):
        if self.info is None:
            return
        self.app.touch_undo()
        self.info["params"][key] = value
        self.app.request_process(self.side)
        self.app.set_dirty()

    def apply_params(self, params):
        if self.info is None:
            return
        self.app.push_undo()
        self.info["params"] = params
        self.show_params(params)
        self.app.request_process(self.side)
        self.app.set_dirty()

    def apply_preset(self):
        p = default_params()
        p.update(imaging.PRESETS[self.presets.currentText()])
        self.apply_params(p)
        self.b_res.setChecked(True)

    def copy_to_other(self):
        other = "bottom" if self.side == "top" else "top"
        if self.info is None or other not in self.app.project["images"]:
            QMessageBox.information(self, "Copiar ajustes", "La otra cara no tiene foto cargada.")
            return
        self.app.push_undo()
        self.app.project["images"][other]["params"] = copy.deepcopy(self.info["params"])
        self.app.request_process(other)
        self.app.set_dirty()
        self.app.status("Ajustes copiados a la " + SIDE_TITLE[other].lower())

    # ------------------------------------------------------------ alinear las dos caras por puntos
    def align_data(self):
        info = self.app.project["images"].get("bottom")
        if info is None:
            return None
        a = info.get("align")
        if not isinstance(a, dict):
            a = {"top": [], "bottom": []}
        a.setdefault("top", [])
        a.setdefault("bottom", [])
        return a

    def next_align_index(self, which):
        a = self.align_data()
        if a is None:
            return None
        return len(a[which])

    def start_align(self):
        p = self.app.project
        if not all(s in p["images"] for s in ("top", "bottom")):
            QMessageBox.information(self, "Alinear caras", "Cargá primero las fotos de las dos caras.")
            return
        self.b_align.setChecked(True)

    def set_align(self, a, push=True):
        info = self.app.project["images"]["bottom"]
        if push:
            self.app.push_undo()
        info["align"] = a if (a and (a["top"] or a["bottom"])) else None
        self.app.images_changed("bottom", reprocess=False)
        self.update_align()
        self.update_overlay()

    def add_align_point(self, which, pos):
        a = copy.deepcopy(self.align_data())
        w, h = self.app.board_size()
        a[which].append([round(pos.x() / w, 6), round(pos.y() / h, 6)])
        self.set_align(a)
        other = "bottom" if which == "top" else "top"
        n = len(a[which])
        if len(a[other]) < n:
            self.app.status(f"Punto {n} marcado en la {SIDE_TITLE[which].lower()}: ahora marcá el mismo punto en "
                            f"la {SIDE_TITLE[other].lower()}")

    def move_align_point(self, which, idx, pos):
        a = copy.deepcopy(self.align_data())
        if idx >= len(a[which]):
            return
        w, h = self.app.board_size()
        new = [round(min(max(pos.x(), 0), w) / w, 6), round(min(max(pos.y(), 0), h) / h, 6)]
        if new == a[which][idx]:
            return
        a[which][idx] = new
        self.set_align(a)

    def delete_align_point(self, which, idx):
        a = copy.deepcopy(self.align_data())
        if idx < len(a[which]):
            a[which].pop(idx)
            self.set_align(a)

    def undo_align_point(self):
        a = copy.deepcopy(self.align_data())
        if a is None:
            return
        which = "bottom" if len(a["bottom"]) >= len(a["top"]) and a["bottom"] else "top"
        if a[which]:
            a[which].pop()
            self.set_align(a)

    def clear_align(self):
        a = self.align_data()
        if a is None or not (a["top"] or a["bottom"]):
            return
        if QMessageBox.question(self, "Quitar alineación", "¿Borrar todos los puntos y volver a la cara inferior "
                                "sin corregir?") != QMessageBox.Yes:
            return
        self.set_align(None)

    def update_align(self):
        """Refresca las vistas de alineación y el resumen (pares, tipo de corrección y error)."""
        a = self.align_data()
        both = a is not None and "top" in self.app.project["images"]
        for b in (self.b_align, self.b_align_start, self.b_align_undo, self.b_align_clear):
            b.setEnabled(both)
        if not both:
            self.align_lbl.setText("Necesita las dos caras cargadas.")
            return
        w, h = self.app.board_size()
        n = min(len(a["top"]), len(a["bottom"]))
        m, kind, rms = self.app.align_matrix()
        if m is not None:
            ppm = self.app.px_per_mm()
            err = f"{rms:.1f} px" + (f" ≈ {rms / ppm:.2f} mm" if ppm else "")
            more = "" if n >= 4 else " · con un 4º punto corrige también la perspectiva"
            self.align_lbl.setText(f"<b style='color:#8BC34A'>✓ Alineada</b> con {n} pares · {kind} · "
                                   f"error {err}{more}")
        else:
            falta = ""
            if len(a["top"]) != len(a["bottom"]):
                side = "inferior" if len(a["top"]) > len(a["bottom"]) else "superior"
                falta = f" Falta marcar el punto {min(len(a['top']), len(a['bottom'])) + 1} en la cara {side}."
            self.align_lbl.setText(f"Sin alinear: {kind}.{falta}" if (a["top"] or a["bottom"]) else
                                   "Sin alinear. Marcá 3 o más puntos iguales en las dos caras (agujeros, pads o "
                                   "esquinas que se vean de los dos lados).")
        if not self.b_align.isChecked():
            return
        top = self.app.board_pixmap("top")
        bot = self.app.board_pixmap("bottom", aligned=False)
        for view, pm, which in ((self.align_top, top, "top"), (self.align_bot, bot, "bottom")):
            first = view.set_pixmap(pm)
            view.setSceneRect(QRectF(0, 0, w, h))
            view.set_points(a[which])
            if first:
                QTimer.singleShot(0, view.fit)

    # ------------------------------------------------------------ resultados
    def on_processed(self, side):
        busy = self.app.processor.busy_sides()
        self.busy.setText("Procesando…" if busy else "")
        if self.b_align.isChecked():
            self.update_align()
        if side == self.side:
            img = self.app.processed(side)
            if img is not None:
                first = self.res_view.set_pixmap(imaging.to_pixmap(img))
                if first:
                    self.res_view.fit()
        card = self.cards.get(side)
        if card:
            self.update_scale_label()

    def on_busy(self):
        self.busy.setText("Procesando…")
