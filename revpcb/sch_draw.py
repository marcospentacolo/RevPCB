"""Dibujo de símbolos de KiCad con QPainter (en mm, con textos siempre legibles)."""
import math
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainterPath, QPen, QPolygonF

# colores clásicos de Eeschema
C = {
    "paper": "#F5F4EF", "grid": "#B9B6AA", "body": "#840000", "fill": "#FFFFC2", "pin": "#840000",
    "pin_num": "#A90000", "pin_name": "#006464", "field": "#006464", "ref": "#006464", "wire": "#008400",
    "junction": "#008400", "label": "#000000", "rats": "#A020F0", "error": "#E00000", "sel": "#2A7FFF",
    "nc": "#2020C0", "hint": "#8E24AA",
}
FONT = "Segoe UI"


def fmt(s):
    """Notación de KiCad: ~{X} = barra arriba, _{x} subíndice, ^{x} superíndice."""
    s = re.sub(r"~\{([^}]*)\}", lambda m: "".join(ch + "̅" for ch in m.group(1)), s)
    s = re.sub(r"[_^]\{([^}]*)\}", r"\1", s)
    return s


def scale_of(t):
    return math.sqrt(abs(t.determinant())) or 1.0


def draw_text(p, s, x, y, size, color, h="center", v="center", vertical=False, bold=False, min_px=3.2):
    """Texto en (x, y) de la escena, horizontal (o vertical de abajo hacia arriba), nunca espejado."""
    if not s:
        return
    t = p.worldTransform()
    pt = t.map(QPointF(x, y))
    px = size * scale_of(t) * 1.18
    if px < min_px:
        return
    s = fmt(s)
    p.save()
    p.resetTransform()
    f = QFont(FONT)
    f.setPixelSize(max(1, int(round(px))))
    f.setBold(bold)
    p.setFont(f)
    p.setPen(QColor(color))
    p.translate(pt)
    if vertical:
        p.rotate(-90)
    fm = QFontMetricsF(f)
    w = fm.horizontalAdvance(s)
    asc, desc = fm.ascent(), fm.descent()
    dx = {"left": 0, "start": 0, "center": -w / 2, "right": -w, "end": -w}[h]
    gap = px * 0.18
    dy = {"top": asc, "center": (asc - desc) / 2, "bottom": -desc, "above": -desc - gap, "below": asc + gap}[v]
    p.drawText(QPointF(dx, dy), s)
    p.restore()


def device_dir(p, dx, dy):
    t = p.worldTransform()
    a, b = t.map(QPointF(0, 0)), t.map(QPointF(dx, dy))
    return b.x() - a.x(), b.y() - a.y()


def pen(color, w, p):
    q = QPen(QColor(color), w)
    if w * scale_of(p.worldTransform()) < 1.0:
        q = QPen(QColor(color), 1.0)
        q.setCosmetic(True)
    q.setCapStyle(Qt.RoundCap)
    q.setJoinStyle(Qt.RoundJoin)
    return q


def arc_path(s, m, e):
    (x1, y1), (x2, y2), (x3, y3) = s, m, e
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    path = QPainterPath(QPointF(x1, y1))
    if abs(d) < 1e-9:
        path.lineTo(x3, y3)
        return path
    ux = ((x1 * x1 + y1 * y1) * (y2 - y3) + (x2 * x2 + y2 * y2) * (y3 - y1) + (x3 * x3 + y3 * y3) * (y1 - y2)) / d
    uy = ((x1 * x1 + y1 * y1) * (x3 - x2) + (x2 * x2 + y2 * y2) * (x1 - x3) + (x3 * x3 + y3 * y3) * (x2 - x1)) / d
    r = math.hypot(x1 - ux, y1 - uy)

    def ang(x, y):
        return math.degrees(math.atan2(-(y - uy), x - ux))

    a0, am, a1 = ang(x1, y1), ang(x2, y2), ang(x3, y3)
    ccw = (a1 - a0) % 360
    sweep = ccw if (am - a0) % 360 < ccw else ccw - 360
    path.arcTo(QRectF(ux - r, uy - r, 2 * r, 2 * r), a0, sweep)
    return path


def paint_symbol(p, sym, unit, ref="", value="", color=None, show_pins=True, show_fields=True):
    """Dibuja una unidad del símbolo en coordenadas locales (el pintor ya trae rotación/espejo)."""
    body = color or C["body"]
    lw = 0.1524
    for pr in sym.unit_prims(unit):
        k = pr[0]
        if k == "text":
            _, s, x, y, ang, size = pr
            vx, vy = device_dir(p, math.cos(math.radians(ang)), -math.sin(math.radians(ang)))
            draw_text(p, s, x, y, size, C["field"], vertical=abs(vy) > abs(vx))
            continue
        w, fill = pr[-2], pr[-1]
        p.setPen(pen(body, w or lw, p))
        if fill == "outline":
            p.setBrush(QBrush(QColor(body)))
        elif fill == "background":
            p.setBrush(QBrush(QColor(C["fill"])))
        else:
            p.setBrush(Qt.NoBrush)
        if k == "rect":
            p.drawRect(QRectF(QPointF(pr[1], pr[2]), QPointF(pr[3], pr[4])).normalized())
        elif k == "poly":
            poly = QPolygonF([QPointF(x, y) for x, y in pr[1]])
            if fill != "none" and len(pr[1]) > 2:
                p.drawPolygon(poly)
            else:
                p.drawPolyline(poly)
        elif k == "bezier":
            pts = pr[1]
            path = QPainterPath(QPointF(*pts[0]))
            if len(pts) == 4:
                path.cubicTo(QPointF(*pts[1]), QPointF(*pts[2]), QPointF(*pts[3]))
            else:
                for q in pts[1:]:
                    path.lineTo(QPointF(*q))
            p.drawPath(path)
        elif k == "circle":
            p.drawEllipse(QPointF(pr[1], pr[2]), pr[3], pr[3])
        elif k == "arc":
            path = arc_path(pr[1], pr[2], pr[3])
            if fill == "none":
                p.setBrush(Qt.NoBrush)
            p.drawPath(path)
    if show_pins:
        for pin in sym.unit_pins(unit):
            if pin.hidden:
                continue
            paint_pin(p, sym, pin, body)
    if show_fields:
        for which, txt in (("Reference", ref), ("Value", value)):
            f = sym.fields.get(which)
            if not txt or f is None or (f.hidden and not sym.power):
                continue
            j = f.justify.split()
            h = "left" if "left" in j else ("right" if "right" in j else "center")
            vx, vy = device_dir(p, 1, 0)
            if h != "center":
                if abs(vx) < abs(vy):
                    h = "center"
                elif vx < 0:
                    h = "right" if h == "left" else "left"
            draw_text(p, txt, f.x, f.y, f.size, C["ref"] if which == "Reference" else C["field"], h, "center")


def paint_pin(p, sym, pin, body):
    x, y, L = pin.x, pin.y, pin.length
    ex, ey = x + pin.dx * L, y + pin.dy * L
    p.setPen(pen(C["pin"], 0.1524, p))
    p.setBrush(Qt.NoBrush)
    shape = pin.shape
    r = 0.4
    if "inverted" in shape and L > 2 * r:
        p.drawLine(QPointF(x, y), QPointF(ex - pin.dx * 2 * r, ey - pin.dy * 2 * r))
        p.drawEllipse(QPointF(ex - pin.dx * r, ey - pin.dy * r), r, r)
    else:
        p.drawLine(QPointF(x, y), QPointF(ex, ey))
    if "clock" in shape:
        nx, ny = -pin.dy, pin.dx
        c = 0.6
        p.drawPolyline(QPolygonF([QPointF(ex + nx * c, ey + ny * c), QPointF(ex + pin.dx * c, ey + pin.dy * c),
                                  QPointF(ex - nx * c, ey - ny * c)]))
    vx, vy = device_dir(p, pin.dx, pin.dy)
    horiz = abs(vx) >= abs(vy)
    reading = vx if horiz else -vy
    name = pin.name if pin.name not in ("", "~") else ""
    mx, my = (x + ex) / 2, (y + ey) / 2
    if sym.show_pin_names and name and sym.pin_names_offset > 0:
        off = sym.pin_names_offset
        draw_text(p, name, ex + pin.dx * off, ey + pin.dy * off, 1.27, C["pin_name"],
                  "start" if reading > 0 else "end", "center", not horiz)
    elif sym.show_pin_names and name:
        draw_text(p, name, mx, my, 1.27, C["pin_name"], "center", "above", not horiz)
    if sym.show_pin_numbers and pin.num:
        draw_text(p, pin.num, mx, my, 1.27, C["pin_num"], "center",
                  "below" if (sym.show_pin_names and name and sym.pin_names_offset <= 0) else "above", not horiz)
