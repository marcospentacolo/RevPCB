"""Vistas con zoom y desplazamiento comunes."""
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QTransform
from PySide6.QtWidgets import QGraphicsView


class ZoomView(QGraphicsView):
    """Rueda = zoom en el cursor; botón del medio (o izquierdo en lugar vacío) = desplazar."""

    def __init__(self, scene=None, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QGraphicsScene
        self._scene_ref = scene if scene is not None else QGraphicsScene()
        self._scene_ref.setParent(self)
        self.setScene(self._scene_ref)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setBackgroundBrush(QColor("#1b1d21"))
        self.zoom = 1.0
        self.sx, self.sy = 1, 1
        self._pan = None

    def apply_transform(self):
        self.setTransform(QTransform.fromScale(self.zoom * self.sx, self.zoom * self.sy))

    def set_zoom(self, z):
        self.zoom = max(0.02, min(40.0, z))
        self.apply_transform()

    def wheelEvent(self, e):
        f = 1.0018 ** e.angleDelta().y()
        self.zoom_at(e.position().toPoint(), self.zoom * f)

    def zoom_at(self, vpos, z):
        """Zoom manteniendo fijo el punto de la escena que está bajo vpos (posición en el viewport)."""
        anchor = self.transformationAnchor()
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        before = self.mapToScene(vpos)
        self.set_zoom(z)
        self.setTransformationAnchor(anchor)
        # volver a poner bajo el mouse el mismo punto de la escena moviendo las barras (dos pasadas por redondeo)
        for _ in range(2):
            p = self.mapFromScene(before)
            dx, dy = p.x() - vpos.x(), p.y() - vpos.y()
            if not dx and not dy:
                break
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + dx)
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + dy)

    def fit(self, rect=None):
        rect = rect or self.sceneRect()
        if rect.isEmpty():
            return
        vw, vh = max(10, self.viewport().width() - 20), max(10, self.viewport().height() - 20)
        self.zoom = min(vw / rect.width(), vh / rect.height())
        self.apply_transform()
        self.centerOn(rect.center())

    def start_pan(self, e):
        self._pan = e.position()
        vp = self.viewport()
        # recordar el cursor de la herramienta (cruz, etc.) para devolverlo al soltar
        self._pan_cursor = vp.cursor() if vp.testAttribute(Qt.WA_SetCursor) else None
        vp.setCursor(Qt.ClosedHandCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.MiddleButton:
            self.start_pan(e)
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._pan is not None:
            d = e.position() - self._pan
            self._pan = e.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pan is not None:
            self._pan = None
            cur = getattr(self, "_pan_cursor", None)
            if cur is not None:
                self.viewport().setCursor(cur)
            else:
                self.viewport().unsetCursor()
            self.after_pan()
            return
        super().mouseReleaseEvent(e)

    def after_pan(self):
        pass
