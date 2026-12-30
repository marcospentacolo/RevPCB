"""Módulo 4 — lógica del esquemático: símbolos de cada componente, conectividad, referencias violetas y KiCad."""
import copy
import datetime
import math
import re
import uuid

from . import kicad as K
from . import model as M

GRID = 1.27
POWER = {"GND": "power:GND", "AGND": "power:GNDA", "GNDA": "power:GNDA", "DGND": "power:GNDD", "GNDD": "power:GNDD",
         "GNDPWR": "power:GNDPWR", "EARTH": "power:Earth", "VSS": "power:VSS", "VCC": "power:VCC",
         "VDD": "power:VDD", "VEE": "power:VEE", "VBAT": "power:VBAT", "5V": "power:+5V", "+5V": "power:+5V",
         "3V3": "power:+3V3", "+3V3": "power:+3V3", "3.3V": "power:+3V3", "12V": "power:+12V",
         "+12V": "power:+12V", "-12V": "power:-12V", "9V": "power:+9V", "+9V": "power:+9V", "24V": "power:+24V",
         "+24V": "power:+24V", "15V": "power:+15V", "+15V": "power:+15V", "-15V": "power:-15V", "-5V": "power:-5V",
         "1V8": "power:+1V8", "+1V8": "power:+1V8", "VIN": "power:VCC", "VPP": "power:VPP", "0": "power:GND"}


def is_ground(net):
    n = net.upper()
    return n in ("0", "VSS", "EARTH") or "GND" in n


def power_symbol(net):
    """Símbolo de alimentación para un nodo, o None si el nodo no parece una alimentación."""
    n = (net or "").strip()
    if not n:
        return None
    u = n.upper()
    if u in POWER:
        return POWER[u]
    if is_ground(u):
        return "power:GND"
    if re.match(r"^[+-]?\d+([.,]\d+)?V\d*$", u) or re.match(r"^[+-]?\d+V\d+$", u) or u.startswith(("VCC", "VDD")):
        return "power:-12V" if u.startswith("-") else "power:VCC"
    return None


def snap(v, g=GRID):
    return round(round(v / g) * g, 4)


def key(x, y):
    return (round(x * 100), round(y * 100))


# ---------------------------------------------------------------- transformaciones de ubicación

def tv(pl, x, y):
    r = int(pl.get("rot", 0)) % 360
    if r == 90:
        x, y = y, -x
    elif r == 180:
        x, y = -x, -y
    elif r == 270:
        x, y = -y, x
    m = pl.get("mirror", "")
    if m == "y":
        x = -x
    elif m == "x":
        y = -y
    return x, y


def tf(pl, x, y):
    a, b = tv(pl, x, y)
    return pl["x"] + a, pl["y"] + b


# ---------------------------------------------------------------- símbolos de cada componente

class Resolver:
    """Símbolo de cada componente (biblioteca de KiCad o bloque genérico), con caché."""

    def __init__(self, libs=None):
        self.libs = libs or K.LIBS
        self.generic = {}

    def __call__(self, c):
        return self.get(c)[0]

    def get(self, c):
        """(símbolo, aviso) — aviso no vacío si el símbolo pedido no existe y se usa un bloque genérico."""
        sid = M.comp_symbol_id(c)
        warn = ""
        if sid:
            s = self.libs.symbol(sid)
            if s is not None:
                return s, ""
            warn = f"no se encontró el símbolo {sid}; se usa un bloque genérico"
        pins = sorted(((q["num"], q["name"]) for q in c["pins"]), key=lambda t: M.natural_key(t[0]))
        val = c["value"] or c["name"]
        k = (c["ref"], tuple(pins), M.generic_style(c), val)
        if k not in self.generic:
            self.generic[k] = K.generic_symbol(c["ref"], pins, M.generic_style(c), M.ref_prefix(c["ref"]),
                                               val or "~")
        return self.generic[k], warn


def pin_map(c, sym):
    """Número de pin del símbolo → pin de la placa (o None)."""
    pm = c.get("pinmap") or M.default_pinmap(sym.lib_id, c["pins"])
    by_id = {q["id"]: q for q in c["pins"]}
    by_num = {q["num"]: q for q in c["pins"]}
    out = {}
    for sp in sym.all_pins():
        if sp.num in pm:
            out[sp.num] = by_id.get(pm[sp.num])
        else:
            out[sp.num] = by_num.get(sp.num)
    return out


def comp_status(c, sym):
    """(pines del símbolo sin pin de placa, pines de la placa que no usa el símbolo)."""
    pm = pin_map(c, sym)
    missing = [sp for sp in sym.all_pins() if pm.get(sp.num) is None and not sp.hidden]
    used = {q["id"] for q in pm.values() if q}
    unused = [q for q in c["pins"] if q["id"] not in used]
    return missing, unused


# ---------------------------------------------------------------- conectividad

class PinRef:
    __slots__ = ("comp", "unit", "sp", "bp", "x", "y", "ox", "oy", "net", "key")

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)

    def label(self):
        nm = self.sp.name if self.sp.name not in ("", "~") else ""
        return f"{self.comp['ref']}-{self.sp.num}" + (f" ({nm})" if nm else "")


class UF:
    def __init__(self):
        self.p = {}

    def find(self, a):
        p = self.p
        p.setdefault(a, a)
        while p[a] != a:
            p[a] = p[p[a]]
            a = p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


class Analysis:
    pass


def placed_pins(project, resolver):
    comps = {c["id"]: c for c in project["components"]}
    out = []
    for cid, units in project["schematic"]["placed"].items():
        c = comps.get(cid)
        if not c:
            continue
        sym = resolver(c)
        pm = pin_map(c, sym)
        for u, pl in units.items():
            for sp in sym.unit_pins(int(u)):
                if sp.hidden:
                    continue
                x, y = tf(pl, sp.x, sp.y)
                ox, oy = tv(pl, -sp.dx, -sp.dy)
                bp = pm.get(sp.num)
                out.append(PinRef(comp=c, unit=int(u), sp=sp, bp=bp, x=round(x, 4), y=round(y, 4),
                                  ox=ox, oy=oy, net=(bp["net"] if bp else ""), key=key(x, y)))
    return out


def label_anchor(lb):
    return lb["x"], lb["y"]


def analyze(project, resolver):
    sch = project["schematic"]
    a = Analysis()
    a.pins = placed_pins(project, resolver)
    uf = UF()
    for w in sch["wires"]:
        uf.union(key(w[0], w[1]), key(w[2], w[3]))
    for pr in a.pins:
        uf.find(pr.key)
    for lb in sch["labels"]:
        if lb.get("net"):
            uf.union(key(*label_anchor(lb)), ("net", lb["net"]))
    # uniones: puntos donde se juntan 3 o más extremos/pines, más las puestas a mano (T). Como en KiCad, un punto
    # de unión también conecta a cualquier cable que pase por debajo de él.
    cnt = {}
    for w in sch["wires"]:
        for k in (key(w[0], w[1]), key(w[2], w[3])):
            cnt[k] = cnt.get(k, 0) + 1
    for pr in a.pins:
        if pr.key in cnt:
            cnt[pr.key] += 1
    jk = {k for k, n in cnt.items() if n >= 3} | {key(x, y) for x, y in sch.get("junctions", [])}
    a.junctions = [(k[0] / 100, k[1] / 100) for k in jk]
    for x, y in a.junctions:
        for w in sch["wires"]:
            if on_segment(x, y, w, 0.01):
                uf.union(key(x, y), key(w[0], w[1]))
    a.uf = uf
    names = {}
    members = {}
    for pr in a.pins:
        r = uf.find(pr.key)
        members.setdefault(r, []).append(pr)
        if pr.net:
            names.setdefault(r, set()).add(pr.net)
    for lb in sch["labels"]:
        if lb.get("net"):
            names.setdefault(uf.find(key(*label_anchor(lb))), set()).add(lb["net"])
    a.names = names
    # errores: un mismo cable une nodos distintos de la placa
    a.errors = []
    a.error_keys = set()
    for r, ns in names.items():
        if len(ns) > 1:
            prs = members.get(r, [])
            for pr in prs:
                if pr.net:
                    a.error_keys.add(pr.key)
            where = ", ".join(sorted({p.label() for p in prs})[:6])
            a.errors.append((f"Se unen nodos distintos: {', '.join(sorted(ns))}" + (f" — {where}" if where else ""),
                             (prs[0].x, prs[0].y) if prs else None))
    # pines que en la placa no van a ningún lado pero en el esquemático quedaron unidos a algo
    for r, prs in members.items():
        ns = names.get(r)
        if not ns:
            continue
        for pr in prs:
            if not pr.net:
                a.error_keys.add(pr.key)
                a.errors.append((f"{pr.label()} no tiene nodo en la placa pero quedó unido a {', '.join(sorted(ns))}",
                                 (pr.x, pr.y)))
    # referencias violetas: lo que falta unir de cada nodo (árbol mínimo entre grupos ya conectados)
    by_net = {}
    for pr in a.pins:
        if pr.net:
            by_net.setdefault(pr.net, []).append(pr)
    a.rats = []
    for net, prs in by_net.items():
        if len(prs) < 2:
            continue
        roots = [uf.find(p.key) for p in prs]
        if len(set(roots)) < 2:
            continue
        t = UF()
        pairs = []
        for i in range(len(prs)):
            for j in range(i + 1, len(prs)):
                if roots[i] != roots[j]:
                    d = (prs[i].x - prs[j].x) ** 2 + (prs[i].y - prs[j].y) ** 2
                    pairs.append((d, i, j))
        pairs.sort()
        for d, i, j in pairs:
            if t.find(roots[i]) != t.find(roots[j]):
                t.union(roots[i], roots[j])
                a.rats.append((net, prs[i], prs[j]))
    # pines con nodo que todavía no tocan nada
    connected = set(cnt)
    for lb in sch["labels"]:
        connected.add(key(*label_anchor(lb)))
    a.connected = connected
    a.open_pins = [pr for pr in a.pins if pr.net and pr.key not in connected
                   and sum(1 for q in a.pins if q.key == pr.key) == 1]
    a.nc_pins = [pr for pr in a.pins if not pr.net and pr.key not in connected
                 and sum(1 for q in a.pins if q.key == pr.key) == 1]
    a.pending = len(a.rats)
    return a


def cluster_nets(a, x, y):
    return sorted(a.names.get(a.uf.find(key(x, y)), set()))


# ---------------------------------------------------------------- cables

def on_segment(px, py, w, tol=0.006):
    x1, y1, x2, y2 = w
    dx, dy = x2 - x1, y2 - y1
    ln = dx * dx + dy * dy
    if ln < 1e-9:
        return False
    t = ((px - x1) * dx + (py - y1) * dy) / ln
    if t <= 1e-6 or t >= 1 - 1e-6:
        return False
    cx, cy = x1 + t * dx, y1 + t * dy
    return (cx - px) ** 2 + (cy - py) ** 2 < tol * tol


def seg_dist(px, py, w):
    x1, y1, x2, y2 = w
    dx, dy = x2 - x1, y2 - y1
    ln = dx * dx + dy * dy
    t = 0 if ln < 1e-9 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / ln))
    cx, cy = x1 + t * dx, y1 + t * dy
    return math.hypot(px - cx, py - cy), (cx, cy)


def normalize_wires(wires, points=()):
    """Sin tramos nulos ni repetidos, y cortados solo en los puntos dados (uniones y etiquetas).
    Como en KiCad, los cables se conectan únicamente por sus extremos: cruzarse, pasar por la punta de un pin o
    por el extremo de otro cable NO los une (para una T hace falta un punto de unión)."""
    segs = []
    for w in wires:
        w = [round(float(v), 4) for v in w]
        if abs(w[0] - w[2]) + abs(w[1] - w[3]) > 1e-4:
            segs.append(w)
    pts = {(round(x, 4), round(y, 4)) for x, y in points}
    out, seen = [], set()
    for s in segs:
        inner = [p for p in pts if on_segment(p[0], p[1], s)]
        if inner:
            inner.sort(key=lambda p: (p[0] - s[0]) ** 2 + (p[1] - s[1]) ** 2)
            chain = [(s[0], s[1])] + inner + [(s[2], s[3])]
            parts = [[a[0], a[1], b[0], b[1]] for a, b in zip(chain, chain[1:])]
        else:
            parts = [s]
        for p in parts:
            k = tuple(sorted([(p[0], p[1]), (p[2], p[3])]))
            if k not in seen and k[0] != k[1]:
                seen.add(k)
                out.append(p)
    return out


def connection_points(project, resolver=None):
    """Puntos donde un cable se corta a propósito: uniones (T) y etiquetas."""
    sch = project["schematic"]
    return [tuple(j) for j in sch.get("junctions", [])] + [label_anchor(lb) for lb in sch["labels"]]


def clean(project, resolver):
    sch = project["schematic"]
    ids = {c["id"] for c in project["components"]}
    for cid in list(sch["placed"]):
        if cid not in ids:
            del sch["placed"][cid]
    sch.setdefault("junctions", [])
    sch["wires"] = normalize_wires(sch["wires"], connection_points(project))
    ends = {key(w[0], w[1]) for w in sch["wires"]} | {key(w[2], w[3]) for w in sch["wires"]}
    sch["junctions"] = [j for j in sch["junctions"] if key(*j) in ends]      # uniones sin cable: afuera


# ---------------------------------------------------------------- etiquetas y alimentaciones

def dir_rot(ox, oy, base):
    """Rotación para que un símbolo cuya «salida» por defecto es base=(bx, by) apunte hacia (ox, oy)."""
    for r in (0, 90, 180, 270):
        x, y = tv({"rot": r}, *base)
        if abs(x - ox) < 0.5 and abs(y - oy) < 0.5:
            return r
    return 0


def label_for(net, x, y, ox=1.0, oy=0.0):
    """Etiqueta (o símbolo de alimentación) para el nodo, con su ancla en (x, y) y apuntando hacia (ox, oy)."""
    ps = power_symbol(net)
    if ps:
        base = (0, 1) if is_ground(net) or ps in ("power:GND", "power:GNDA", "power:GNDD", "power:VSS",
                                                   "power:Earth", "power:GNDPWR") else (0, -1)
        return {"id": M.uid(), "x": round(x, 4), "y": round(y, 4), "rot": dir_rot(ox, oy, base), "net": net,
                "kind": "power", "symbol": ps}
    rot = {(1, 0): 0, (0, -1): 90, (-1, 0): 180, (0, 1): 270}.get((round(ox), round(oy)), 0)
    return {"id": M.uid(), "x": round(x, 4), "y": round(y, 4), "rot": rot, "net": net, "kind": "label"}


def add_label_at_pin(project, pr, net=None, stub=2.54):
    """Cable corto hacia afuera del pin y la etiqueta/alimentación del nodo en la punta."""
    net = net or pr.net
    if not net:
        return None
    ox, oy = round(pr.ox), round(pr.oy)
    ex, ey = round(pr.x + ox * stub, 4), round(pr.y + oy * stub, 4)
    project["schematic"]["wires"].append([pr.x, pr.y, ex, ey])
    lb = label_for(net, ex, ey, ox, oy)
    project["schematic"]["labels"].append(lb)
    return lb


def auto_power(project, resolver):
    """Pone símbolos de alimentación en todos los pines de nodos de alimentación que todavía no los tienen."""
    a = analyze(project, resolver)
    n = 0
    done = set()
    for pr in a.pins:
        if not pr.net or not power_symbol(pr.net):
            continue
        r = a.uf.find(pr.key)
        if r in done:
            continue
        # ¿ya hay una etiqueta de este nodo en ese grupo de conexión?
        if a.uf.find(("net", pr.net)) == r and any(lb.get("net") == pr.net for lb in project["schematic"]["labels"]):
            done.add(r)
            continue
        if any(q.key == pr.key and q is not pr for q in a.pins):
            continue
        if pr.key in {key(w[0], w[1]) for w in project["schematic"]["wires"]} | \
                {key(w[2], w[3]) for w in project["schematic"]["wires"]}:
            continue      # el pin ya tiene un cable: lo resuelve el usuario
        add_label_at_pin(project, pr)
        done.add(r)
        n += 1
    clean(project, resolver)
    return n


# ---------------------------------------------------------------- ubicación automática

def unit_list(sym):
    return [u for u in range(1, sym.units + 1) if sym.unit_pins(u) or sym.unit_prims(u)] or [1]


def placed_bounds(project, resolver):
    comps = {c["id"]: c for c in project["components"]}
    xs, ys = [], []
    for cid, units in project["schematic"]["placed"].items():
        c = comps.get(cid)
        if not c:
            continue
        sym = resolver(c)
        for u, pl in units.items():
            b = sym.bbox(int(u))
            for x, y in ((b[0], b[1]), (b[2], b[3]), (b[0], b[3]), (b[2], b[1])):
                X, Y = tf(pl, x, y)
                xs.append(X)
                ys.append(Y)
    for lb in project["schematic"]["labels"]:
        xs.append(lb["x"])
        ys.append(lb["y"])
    for w in project["schematic"]["wires"]:
        xs += [w[0], w[2]]
        ys += [w[1], w[3]]
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def auto_place(project, resolver, comps=None, width=360.0, origin=None):
    """Ubica en filas los componentes (o unidades) que todavía no están en el esquemático."""
    sch = project["schematic"]
    todo = [c for c in (comps if comps is not None else M.sorted_components(project))
            if (c["id"] not in sch["placed"] or not sch["placed"][c["id"]]) and not M.is_via(c)]
    if not todo:
        return 0
    if origin is None:
        b = placed_bounds(project, resolver)
        origin = (25.4, 25.4) if b is None else (25.4, snap(b[3] + 15.24, 2.54))
    x0, y = origin
    x, rowh, gap = x0, 0.0, 12.7
    n = 0
    for c in todo:
        sym = resolver(c)
        units = {}
        for u in unit_list(sym):
            b = sym.bbox(u)
            w, h = b[2] - b[0] + 5.08, b[3] - b[1] + 5.08     # lugar para referencia y valor
            if x > x0 and x + w > x0 + width:
                x, y, rowh = x0, y + rowh + gap, 0.0
            units[str(u)] = {"x": snap(x - b[0] + 2.54, 2.54), "y": snap(y - b[1] + 2.54, 2.54), "rot": 0,
                             "mirror": ""}
            x += w + gap
            rowh = max(rowh, h)
            n += 1
        sch["placed"][c["id"]] = units
    return n


# ---------------------------------------------------------------- textos de los campos

def field_text(c, sym, which, unit=1):
    if which == "Reference":
        if sym.power:
            return ""
        letter = sym.unit_letter(unit) if sym.units > 1 else ""
        return c["ref"] + letter
    if which == "Value":
        v = c.get("value") or c.get("name") or ("" if sym.lib_id.startswith("RevPCB:") else sym.value)
        return "" if v == "~" else v
    return ""


def unit_rect(sym, unit, pl):
    b = sym.bbox(unit)
    pts = [tf(pl, x, y) for x, y in ((b[0], b[1]), (b[2], b[3]), (b[0], b[3]), (b[2], b[1]))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def field_positions(sym, unit, pl):
    """Posición en el esquemático de referencia y valor: {campo: (x, y, alineación)}.
    Los símbolos chicos se acomodan solos (al costado si están parados, arriba y abajo si están acostados)."""
    out = {}
    if len(sym.unit_pins(unit)) <= 4 and not sym.power:
        x0, y0, x1, y1 = unit_rect(sym, unit, pl)
        body = [p for p in sym.unit_prims(unit) if p[0] != "text"]
        if body:      # sin las patas: el cuerpo dibujado
            xs, ys = [], []
            for p in body:
                k = p[0]
                pts = ([(p[1], p[2]), (p[3], p[4])] if k == "rect" else p[1] if k in ("poly", "bezier") else
                       [(p[1] - p[3], p[2] - p[3]), (p[1] + p[3], p[2] + p[3])] if k == "circle" else list(p[1:4]))
                for x, y in pts:
                    X, Y = tf(pl, x, y)
                    xs.append(X)
                    ys.append(Y)
            bx0, by0, bx1, by1 = min(xs), min(ys), max(xs), max(ys)
        else:
            bx0, by0, bx1, by1 = x0, y0, x1, y1
        if (y1 - y0) >= (x1 - x0):
            cy = (by0 + by1) / 2
            out["Reference"] = (bx1 + 1.0, cy - 1.0, "left")
            out["Value"] = (bx1 + 1.0, cy + 1.0, "left")
        else:
            cx = (bx0 + bx1) / 2
            out["Reference"] = (cx, by0 - 1.4, "center")
            out["Value"] = (cx, by1 + 1.4, "center")
        return out
    for k in ("Reference", "Value"):
        f = sym.fields.get(k)
        if f:
            x, y = tf(pl, f.x, f.y)
            out[k] = (x, y, field_justify(pl, f))
    return out


def field_justify(pl, f):
    """Alineación horizontal en pantalla de un campo (izquierda / derecha / centro)."""
    j = f.justify.split()
    h = "left" if "left" in j else ("right" if "right" in j else "center")
    if h == "center":
        return h
    vx, vy = tv(pl, 1, 0)
    if abs(vx) < 0.5:
        return "center"
    if vx < 0:
        h = "right" if h == "left" else "left"
    return h


# ---------------------------------------------------------------- exportación a KiCad

def _uid():
    return K.Q(str(uuid.uuid4()))


def _font(size=1.27):
    return ["font", ["size", size, size]]


def generic_library(project, resolver):
    """Biblioteca .kicad_sym con los bloques genéricos usados (para que KiCad los encuentre), o None."""
    nodes = []
    for c in M.sorted_components(project):
        if c["id"] not in project["schematic"]["placed"]:
            continue
        sym = resolver(c)
        if sym.lib_id.startswith("RevPCB:"):
            n = copy.deepcopy(sym.node)
            n[1] = K.Q(sym.lib_id.split(":", 1)[1])
            nodes.append(n)
    if not nodes:
        return None
    return K.dump(["kicad_symbol_lib", ["version", "20241209"], ["generator", K.Q("revpcb")],
                   ["generator_version", K.Q("1.0")]] + nodes) + "\n"


def sym_lib_table(existing, lib_file):
    """Tabla de bibliotecas del proyecto con la entrada RevPCB agregada (o actualizada)."""
    entry = f'  (lib (name "RevPCB")(type "KiCad")(uri "${{KIPRJMOD}}/{lib_file}")(options "")(descr "Bloques genéricos de RevPCB"))'
    if existing and "(sym_lib_table" in existing:
        lines = [ln for ln in existing.rstrip().splitlines() if '(name "RevPCB")' not in ln]
        last = len(lines) - 1
        while last > 0 and lines[last].strip() != ")":
            last -= 1
        return "\n".join(lines[:last] + [entry] + lines[last:]) + "\n"
    return f"(sym_lib_table\n  (version 7)\n{entry}\n)\n"


def export_kicad_files(project, resolver, path, title=""):
    """Escribe el .kicad_sch y, al lado, el proyecto .kicad_pro (si no existe), la biblioteca de bloques
    genéricos y la tabla de bibliotecas. Devuelve la lista de archivos escritos."""
    import json
    import os
    folder, base = os.path.dirname(path), os.path.splitext(os.path.basename(path))[0]
    written = []
    txt = export_kicad_sch(project, resolver, title, base)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    written.append(path)
    pro = os.path.join(folder, base + ".kicad_pro")
    if not os.path.exists(pro):
        with open(pro, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"meta": {"filename": base + ".kicad_pro", "version": 1},
                       "sheets": [], "boards": [], "text_variables": {}}, f, indent=2)
        written.append(pro)
    lib = generic_library(project, resolver)
    if lib:
        lib_file = base + "-revpcb.kicad_sym"
        with open(os.path.join(folder, lib_file), "w", encoding="utf-8", newline="\n") as f:
            f.write(lib)
        written.append(os.path.join(folder, lib_file))
        tbl = os.path.join(folder, "sym-lib-table")
        old = open(tbl, encoding="utf-8").read() if os.path.exists(tbl) else ""
        with open(tbl, "w", encoding="utf-8", newline="\n") as f:
            f.write(sym_lib_table(old, lib_file))
        written.append(tbl)
    return written


def export_kicad_sch(project, resolver, title="", project_name="revpcb"):
    """Texto de un .kicad_sch (formato de KiCad 9, lo abre KiCad 9 y 10)."""
    Q = K.Q
    sch = project["schematic"]
    clean(project, resolver)
    a = analyze(project, resolver)
    root = str(uuid.uuid4())
    comps = {c["id"]: c for c in project["components"]}
    lib_nodes = {}
    body = []

    def lib_node(sym):
        if sym.lib_id not in lib_nodes:
            n = copy.deepcopy(sym.node)
            n[1] = Q(sym.lib_id)
            n = [x for x in n if not (isinstance(x, list) and x and x[0] == "extends")]
            lib_nodes[sym.lib_id] = n

    def instance(sym, pl, ref, value, unit, extra=()):
        lib_node(sym)
        node = ["symbol", ["lib_id", Q(sym.lib_id)], ["at", pl["x"], pl["y"], int(pl.get("rot", 0)) % 360]]
        if pl.get("mirror"):
            node.append(["mirror", pl["mirror"]])
        node += [["unit", unit], ["exclude_from_sim", "no"], ["in_bom", "no" if sym.power else "yes"],
                 ["on_board", "no" if sym.power else "yes"], ["dnp", "no"], ["fields_autoplaced", "yes"],
                 ["uuid", _uid()]]
        vals = {"Reference": ref, "Value": value}
        ang = 90 if int(pl.get("rot", 0)) % 180 == 90 else 0
        auto = field_positions(sym, unit, pl)
        for fname in ("Reference", "Value", "Footprint", "Datasheet", "Description"):
            f = sym.fields.get(fname) or K.Field()
            x, y = tf(pl, f.x, f.y)
            h = field_justify(pl, f)
            if fname in auto:
                x, y, h = auto[fname]
            eff = ["effects", _font(f.size)]
            if h != "center":
                eff.append(["justify", h])
            if f.hidden or fname in ("Footprint", "Datasheet", "Description") or (fname == "Reference" and sym.power):
                eff.append(["hide", "yes"])
            txt = vals.get(fname, sym.props.get(fname, ""))
            node.append(["property", Q(fname), Q(txt), ["at", round(x, 4), round(y, 4), ang], eff])
        for fname, txt in extra:
            node.append(["property", Q(fname), Q(txt), ["at", pl["x"], pl["y"], 0],
                         ["effects", _font(), ["hide", "yes"]]])
        seen = set()
        for sp in sym.unit_pins(unit):
            if sp.num not in seen:
                seen.add(sp.num)
                node.append(["pin", Q(sp.num), ["uuid", _uid()]])
        node.append(["instances", ["project", Q(project_name),
                                   ["path", Q("/" + root), ["reference", Q(ref)], ["unit", unit]]]])
        return node

    for c in M.sorted_components(project):
        units = sch["placed"].get(c["id"])
        if not units:
            continue
        sym = resolver(c)
        extra = [("Encapsulado", c["package"])] if c["package"] else []
        if c["notes"]:
            extra.append(("Notas", c["notes"]))
        for u, pl in sorted(units.items()):
            body.append(instance(sym, pl, c["ref"], field_text(c, sym, "Value") or "~", int(u), extra))
    npwr = 0
    for lb in sch["labels"]:
        if lb.get("kind") == "power":
            sym = K.LIBS.symbol(lb.get("symbol") or power_symbol(lb["net"]) or "power:VCC")
            if sym is None:
                continue
            npwr += 1
            body.append(instance(sym, lb, f"#PWR{npwr:03d}", lb["net"], 1))
        else:
            r = int(lb.get("rot", 0)) % 360
            body.append(["label", Q(lb["net"]), ["at", lb["x"], lb["y"], r], ["fields_autoplaced", "yes"],
                         ["effects", _font(), ["justify", "right bottom" if r in (180, 270) else "left bottom"]],
                         ["uuid", _uid()]])
    for pr in a.nc_pins:
        body.append(["no_connect", ["at", pr.x, pr.y], ["uuid", _uid()]])
    for x, y in a.junctions:
        body.append(["junction", ["at", x, y], ["diameter", 0], ["color", 0, 0, 0, 0], ["uuid", _uid()]])
    for w in sch["wires"]:
        body.append(["wire", ["pts", ["xy", w[0], w[1]], ["xy", w[2], w[3]]],
                     ["stroke", ["width", 0], ["type", "default"]], ["uuid", _uid()]])
    b = placed_bounds(project, resolver)
    paper = "A4"
    if b and (b[2] > 287 or b[3] > 200):
        paper = "A3"
    if b and (b[2] > 410 or b[3] > 287):
        paper = "A2"
    head = ["kicad_sch", ["version", "20250114"], ["generator", Q("eeschema")], ["generator_version", Q("9.0")],
            ["uuid", Q(root)], ["paper", Q(paper)],
            ["title_block", ["title", Q(title or "Relevamiento RevPCB")],
             ["date", Q(datetime.date.today().isoformat())], ["comment", 1, Q("Generado con RevPCB")]],
            ["lib_symbols"] + list(lib_nodes.values())]
    doc = head + body + [["sheet_instances", ["path", Q("/"), ["page", Q("1")]]], ["embedded_fonts", "no"]]
    return K.dump(doc) + "\n"
