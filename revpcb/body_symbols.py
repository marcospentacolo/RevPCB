"""Símbolo de referencia (estilo US: resistencia en zigzag) dibujado dentro del cuerpo de los componentes básicos (capa «Símbolo»).

Resistencias, capacitores, inductores, diodos, LEDs, transistores y MOSFET: el símbolo se estira hasta ocupar el
rectángulo del cuerpo (los de 2 patas a lo largo del lado largo, con las patas hasta los bordes).
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainterPath, QPen, QTransform

from . import model as M


def symbol_kind(c):
    """Qué dibujo le corresponde ('R', 'C', 'CP', 'L', 'D', 'DZ', 'LED', 'NPN', 'PNP', 'NMOS', 'PMOS') o None."""
    if M.is_via(c):
        return None
    s = (M.comp_symbol_id(c) or "").split(":")[-1].upper()
    n = len(c["pins"])
    push = s.startswith("SW_PUSH") or (c.get("kind") or "").startswith("Pulsador")
    if push and n == 2:
        return "SW"
    if push and n == 4:
        return "SW4"
    if n == 2:
        if s.startswith("LED"):
            return "LED"
        if s.startswith("D_ZENER"):
            return "DZ"
        if s.startswith("D"):
            return "D"
        if s.startswith(("C_POL", "CP")):
            return "CP"
        if s.startswith("C") and not s.startswith("CRYSTAL"):
            return "C"
        if s.startswith(("R", "THERMISTOR")) and not s.startswith("R_POT"):
            return "R"
        if s.startswith(("L", "FERRITE")):
            return "L"
    if n == 3:
        for key in ("NMOS", "PMOS", "NPN", "PNP"):
            if s.startswith("Q_" + key):
                return key
    return None


def local_frame(item):
    """(transformación local → escena, ancho, alto) del rectángulo del cuerpo; el centro queda en (0, 0)."""
    c = item.comp
    g = c.get("gen")
    if g and g.get("body") and item.bpath is not None:
        from . import packages as P
        br = P.body_rect(g, P.template_local(g))
        o = P.frame(c)
        if br and o is not None:
            cx, cy, w, h, _ = br
            tr = QTransform()
            tr.translate(o[0], o[1])
            tr.rotate(c.get("angle", 0.0))
            if c.get("mirror"):
                tr.scale(-1, 1)
            tr.translate(cx, cy)
            return tr, w, h
    r = item.rect
    tr = QTransform()
    tr.translate(r.center().x(), r.center().y())
    return tr, r.width(), r.height()


def draw(painter, item, color):
    kind = symbol_kind(item.comp)
    if not kind:
        return
    if kind == "SW4":
        _push4(painter, item, color)
        return
    tr, w, h = local_frame(item)
    if w < 1 or h < 1:
        return
    painter.save()
    painter.setTransform(tr, True)
    rot = h > w and kind in ("R", "C", "CP", "L", "D", "DZ", "LED", "SW")
    if rot:                                                            # a lo largo del lado largo
        painter.rotate(90)
        w, h = h, w
    scale = painter.worldTransform().map(QPointF(1, 0)) - painter.worldTransform().map(QPointF(0, 0))
    zoom = math.hypot(scale.x(), scale.y())
    if max(w, h) * zoom < 16 or min(w, h) * zoom < 7:                 # muy chico en pantalla: no se entiende
        painter.restore()
        return
    px = 1.0 / max(zoom, 1e-6)                                         # 1 píxel de pantalla, en la escena
    # el extremo polarizado mira al pin 1 (diodo: cátodo = 1 · capacitor polarizado: + = 1)
    pins = item.comp["pins"]
    if kind in ("D", "DZ", "LED", "CP") and len(pins) == 2:
        p1 = _to_local(tr, rot, pins[0])
        want = 1 if kind in ("D", "DZ", "LED") else -1
        if (p1 > 0) != (want > 0):
            painter.scale(-1, 1)
    from PySide6.QtGui import QColor
    halo = QColor(0, 0, 0, 150)
    for col, width in ((halo, 3.6), (color, 1.5)):       # contorno oscuro debajo: se ve sobre fotos claras
        pen = QPen(col, width)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        _shapes(painter, kind, w, h, px)
    painter.restore()


def _shapes(painter, kind, w, h, px=0.0):
    L, H = w * 0.96, h * 0.96
    x0, x1 = -L / 2, L / 2
    if kind == "R":                                   # estilo US: zigzag
        bw, amp, n = L * 0.6, H * 0.3, 6
        path = QPainterPath(QPointF(-bw / 2, 0))
        step = bw / n
        for i in range(n):
            path.lineTo(QPointF(-bw / 2 + step * (i + 0.5), -amp if i % 2 == 0 else amp))
        path.lineTo(QPointF(bw / 2, 0))
        painter.drawPath(path)
        _leads(painter, x0, x1, bw / 2)
    elif kind in ("C", "CP"):
        g = max(min(H * 0.12, L * 0.08), px * 2.5)    # que las placas no se peguen en los SMD chicos
        ph = H * 0.85
        painter.drawLine(QPointF(-g, -ph / 2), QPointF(-g, ph / 2))
        if kind == "C":
            painter.drawLine(QPointF(g, -ph / 2), QPointF(g, ph / 2))
        else:
            path = QPainterPath(QPointF(g * 2.2, -ph / 2))
            path.quadTo(QPointF(g * 0.2, 0), QPointF(g * 2.2, ph / 2))
            painter.drawPath(path)
            s = min(H, L) * 0.1
            px, py = -g - s * 1.8, -ph / 2 + s
            painter.drawLine(QPointF(px - s / 2, py), QPointF(px + s / 2, py))
            painter.drawLine(QPointF(px, py - s / 2), QPointF(px, py + s / 2))
        _leads(painter, x0, x1, g, g * (1.2 if kind == "CP" else 1))
    elif kind == "L":
        n, lw = 4, L * 0.6
        r = lw / n / 2
        path = QPainterPath(QPointF(-lw / 2, 0))
        for i in range(n):
            cx = -lw / 2 + r * (2 * i + 1)
            path.arcTo(QRectF(cx - r, -r, 2 * r, 2 * r), 180, -180)
        painter.drawPath(path)
        _leads(painter, x0, x1, lw / 2)
    elif kind in ("D", "DZ", "LED"):
        a = min(H * 0.36, L * 0.22)
        tri = QPainterPath(QPointF(-a, -a))
        tri.lineTo(QPointF(a, 0))
        tri.lineTo(QPointF(-a, a))
        tri.closeSubpath()
        painter.drawPath(tri)
        painter.drawLine(QPointF(a, -a), QPointF(a, a))
        if kind == "DZ":
            painter.drawLine(QPointF(a, -a), QPointF(a + a * 0.3, -a - a * 0.2))
            painter.drawLine(QPointF(a, a), QPointF(a - a * 0.3, a + a * 0.2))
        if kind == "LED":
            for dx in (-0.3, 0.25):
                p0 = QPointF(a * dx, -a * 1.05)
                p1 = QPointF(a * dx + a * 0.55, -a * 1.6)
                _arrow(painter, p0, p1, a * 0.22)
        _leads(painter, x0, x1, a)
    elif kind == "SW":
        _push(painter, QPointF(x0, 0), QPointF(x1, 0), H * 0.9)
    else:
        _transistor(painter, kind, min(w, h) * 0.46)


def _to_local(tr, rot, pin):
    """Coordenada x (a lo largo del símbolo) del pin, en el marco local ya girado."""
    inv, _ = tr.inverted()
    p = inv.map(QPointF(pin["x"], pin["y"]))
    return p.y() if rot else p.x()


def _leads(painter, x0, x1, half, half_r=None):
    painter.drawLine(QPointF(x0, 0), QPointF(-half, 0))
    painter.drawLine(QPointF(half if half_r is None else half_r, 0), QPointF(x1, 0))


def _arrow(painter, p0, p1, s):
    painter.drawLine(p0, p1)
    ang = math.atan2(p1.y() - p0.y(), p1.x() - p0.x())
    for d in (2.6, -2.6):
        painter.drawLine(p1, QPointF(p1.x() + s * math.cos(ang + d), p1.y() + s * math.sin(ang + d)))


def _transistor(painter, kind, r):
    painter.drawEllipse(QPointF(0, 0), r, r)
    if kind in ("NPN", "PNP"):
        bx = -r * 0.25
        painter.drawLine(QPointF(-r, 0), QPointF(bx, 0))                        # base
        painter.drawLine(QPointF(bx, -r * 0.5), QPointF(bx, r * 0.5))
        c0, c1 = QPointF(bx, -r * 0.22), QPointF(r * 0.42, -r * 0.62)         # colector
        e0, e1 = QPointF(bx, r * 0.22), QPointF(r * 0.42, r * 0.62)           # emisor
        painter.drawLine(c0, c1)
        painter.drawLine(c1, QPointF(r * 0.42, -r))
        painter.drawLine(e1, QPointF(r * 0.42, r))
        if kind == "NPN":
            _arrow(painter, e0, e1, r * 0.22)
        else:
            painter.drawLine(e0, e1)
            m = QPointF((e0.x() + e1.x()) / 2, (e0.y() + e1.y()) / 2)
            _arrow(painter, e1, QPointF(m.x() - (e1.x() - e0.x()) * 0.05, m.y() - (e1.y() - e0.y()) * 0.05),
                   r * 0.22)
    else:
        gx, cx = -r * 0.42, -r * 0.2
        painter.drawLine(QPointF(-r, r * 0.4), QPointF(gx, r * 0.4))           # compuerta
        painter.drawLine(QPointF(gx, -r * 0.45), QPointF(gx, r * 0.45))
        for y0 in (-0.5, -0.1, 0.3):                                            # canal partido
            painter.drawLine(QPointF(cx, r * y0), QPointF(cx, r * (y0 + 0.2)))
        dx = r * 0.4
        painter.drawLine(QPointF(cx, -r * 0.4), QPointF(dx, -r * 0.4))         # drenador
        painter.drawLine(QPointF(dx, -r * 0.4), QPointF(dx, -r))
        painter.drawLine(QPointF(cx, r * 0.4), QPointF(dx, r * 0.4))           # fuente
        painter.drawLine(QPointF(dx, r * 0.4), QPointF(dx, r))
        painter.drawLine(QPointF(cx, 0), QPointF(dx, 0))
        painter.drawLine(QPointF(dx, 0), QPointF(dx, r * 0.4))
        if kind == "NMOS":
            _arrow(painter, QPointF(dx * 0.75, 0), QPointF(cx + r * 0.05, 0), r * 0.18)
        else:
            _arrow(painter, QPointF(cx + r * 0.05, 0), QPointF(dx * 0.75, 0), r * 0.18)


def _push(painter, a, b, width):
    """Pulsador entre los puntos a y b: patas, dos contactos, la barra que los une al apretar y el botón."""
    dx, dy = b.x() - a.x(), b.y() - a.y()
    d = math.hypot(dx, dy)
    if d < 1e-6:
        return
    ux, uy = dx / d, dy / d               # a lo largo
    nx, ny = -uy, ux                      # perpendicular (hacia el botón)

    def at(t, off=0.0):
        return QPointF(a.x() + ux * d * t + nx * off, a.y() + uy * d * t + ny * off)
    r = min(d * 0.05, width * 0.08)
    t0, t1 = 0.3, 0.7
    painter.drawLine(at(0), at(t0 - r / d))
    painter.drawLine(at(t1 + r / d), at(1))
    painter.drawEllipse(at(t0), r, r)
    painter.drawEllipse(at(t1), r, r)
    off = -min(width * 0.28, d * 0.18)
    painter.drawLine(at(t0 - 0.04, off), at(t1 + 0.04, off))           # barra móvil
    painter.drawLine(at(0.5, off), at(0.5, off * 2.1))                 # vástago
    painter.drawLine(at(0.42, off * 2.1), at(0.58, off * 2.1))         # botón


def _push4(painter, item, color):
    """Pulsador táctil de 4 patas: 1-4 es un lado y 2-3 el otro (unidos por dentro); el contacto, en el medio."""
    by = {q["num"]: q for q in item.comp["pins"]}
    pins = item.comp["pins"]
    p = [by.get(str(i)) or pins[i - 1] for i in range(1, 5)]
    P1, P2, P3, P4 = (QPointF(q["x"], q["y"]) for q in p)
    side_a, side_b = (P1, P4), (P2, P3)
    ma = QPointF((P1.x() + P4.x()) / 2, (P1.y() + P4.y()) / 2)
    mb = QPointF((P2.x() + P3.x()) / 2, (P2.y() + P3.y()) / 2)
    width = math.hypot(P1.x() - P4.x(), P1.y() - P4.y())
    scale = painter.worldTransform().map(QPointF(1, 0)) - painter.worldTransform().map(QPointF(0, 0))
    if min(width, math.hypot(ma.x() - mb.x(), ma.y() - mb.y())) * math.hypot(scale.x(), scale.y()) < 10:
        return
    from PySide6.QtGui import QColor
    for col, w in ((QColor(0, 0, 0, 150), 3.6), (color, 1.5)):
        pen = QPen(col, w)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        for s0, s1 in (side_a, side_b):                                 # cada lado: sus 2 patas unidas
            painter.drawLine(s0, s1)
        _push(painter, ma, mb, width)
