"""Datos del proyecto: imágenes, componentes, pines, nodos y exportación de netlist."""
import colorsys
import copy
import csv
import datetime
import hashlib
import io
import json
import math
import re
import uuid

SIDES = [
    ("TH", "Pasante (TH) — se ve en las dos caras"),
    ("TOP", "SMD — cara superior"),
    ("BOTTOM", "SMD — cara inferior"),
]
SIDE_SHORT = {"TH": "TH", "TOP": "SMD sup.", "BOTTOM": "SMD inf."}
SIDE_COLOR = {"TH": "#FFD54A", "TOP": "#4FC3F7", "BOTTOM": "#F06292"}
COMMON_NETS = ["GND", "VCC", "5V", "3V3", "12V", "VIN"]
PACKAGES = ["0402", "0603", "0805", "1206", "2512", "MELF", "SOD-123", "SMA", "SMB", "SOT-23", "SOT-23-5",
            "SOT-223", "DPAK", "D2PAK", "TO-92", "TO-220", "TO-247", "DIP-8", "DIP-14", "DIP-16", "DIP-28",
            "DIP-40", "SOIC-8", "SOIC-14", "SOIC-16", "TSSOP-20", "QFP-44", "QFP-64", "QFN-32", "PLCC-44",
            "Axial", "Radial", "Conector", "Bornera", "Cristal HC-49"]

# tipo de componente: (nombre, prefijo, plantilla, cantidad de pines, símbolo KiCad "Biblioteca:Símbolo")
# símbolo "" = bloque genérico de N patitas; {n} = cantidad de pines con 2 dígitos
VIA = "Vía"          # pasa una pista de una cara a la otra: lleva su nodo, pero no va al esquemático
CONN_MATRIX = "Matriz de conectores N × M"   # en el programa es una matriz; en KiCad, una tira con todos los pines
_K = [
    ("Pasivos", [
        ("Resistencia", "R", "two", 2, "Device:R"),
        ("Potenciómetro / preset", "RV", "three", 3, "Device:R_Potentiometer"),
        ("Termistor NTC", "TH", "two", 2, "Device:Thermistor_NTC"),
        ("Termistor PTC", "TH", "two", 2, "Device:Thermistor_PTC"),
        ("LDR (fotorresistencia)", "R", "two", 2, "Device:R_Photo"),
        ("Varistor", "RV", "two", 2, "Device:Varistor"),
        ("Red de resistencias (SIP)", "RN", "sip", 9, ""),
        ("Capacitor", "C", "two", 2, "Device:C"),
        ("Capacitor electrolítico", "C", "two", 2, "Device:C_Polarized"),
        ("Capacitor variable / trimmer", "C", "two", 2, "Device:C_Variable"),
        ("Inductor / bobina", "L", "two", 2, "Device:L"),
        ("Ferrite", "FB", "two", 2, "Device:FerriteBead"),
        ("Cristal", "Y", "two", 2, "Device:Crystal"),
        ("Resonador cerámico (3 pines)", "Y", "three", 3, "Device:Resonator"),
        ("Fusible", "F", "two", 2, "Device:Fuse"),
        ("Fusible rearmable (PTC)", "F", "two", 2, "Device:Polyfuse"),
        ("Transformador", "T", "dual", 4, "Device:Transformer_1P_1S"),
    ]),
    ("Semiconductores discretos", [
        ("Diodo", "D", "two", 2, "Device:D"),
        ("Diodo zener", "D", "two", 2, "Device:D_Zener"),
        ("Diodo Schottky", "D", "two", 2, "Device:D_Schottky"),
        ("Diodo TVS", "D", "two", 2, "Device:D_TVS"),
        ("LED", "D", "two", 2, "Device:LED"),
        ("LED bicolor / RGB", "D", "sip", 4, "Device:LED_RGBA"),
        ("Puente rectificador", "D", "sip", 4, "Device:D_Bridge_+-AA"),
        ("Transistor NPN", "Q", "three", 3, "Device:Q_NPN"),
        ("Transistor PNP", "Q", "three", 3, "Device:Q_PNP"),
        ("Transistor SMD (SOT-23)", "Q", "sot23", 3, "Device:Q_NPN"),
        ("Darlington NPN", "Q", "three", 3, "Device:Q_NPN_Darlington"),
        ("MOSFET canal N", "Q", "three", 3, "Device:Q_NMOS"),
        ("MOSFET canal P", "Q", "three", 3, "Device:Q_PMOS"),
        ("JFET canal N", "Q", "three", 3, "Device:Q_NJFET_DSG"),
        ("IGBT", "Q", "three", 3, "Device:Q_NIGBT_GCE"),
        ("Triac", "Q", "three", 3, "Device:Q_Triac"),
        ("Tiristor (SCR)", "Q", "three", 3, "Device:Q_SCR_KAG"),
        ("Optoacoplador", "U", "dual", 4, "Isolator:PC817"),
    ]),
    ("Circuitos integrados", [
        ("Regulador 78xx / 79xx", "U", "three", 3, "Regulator_Linear:L7805"),
        ("Regulador ajustable (LM317)", "U", "three", 3, "Regulator_Linear:LM317_TO-220"),
        ("Regulador LDO (AMS1117)", "U", "three", 3, "Regulator_Linear:AMS1117-3.3"),
        ("Referencia de tensión (TL431)", "U", "three", 3, "Reference_Voltage:TL431LP"),
        ("Amplificador operacional doble (LM358)", "U", "dual", 8, "Amplifier_Operational:LM358"),
        ("Amplificador operacional cuádruple (LM324)", "U", "dual", 14, "Amplifier_Operational:LM324"),
        ("Comparador doble (LM393)", "U", "dual", 8, "Comparator:LM393"),
        ("Temporizador 555", "U", "dual", 8, "Timer:NE555P"),
        ("Registro de desplazamiento 74HC595", "U", "dual", 16, "74xx:74HC595"),
        ("Compuertas lógicas 74xx / 40xx", "U", "dual", 14, ""),
        ("EEPROM 24Cxx", "U", "dual", 8, "Memory_EEPROM:24LC256"),
        ("Interfaz RS-232 (MAX232)", "U", "dual", 16, "Interface_UART:MAX232"),
        ("Interfaz RS-485 (MAX485)", "U", "dual", 8, "Interface_UART:MAX485E"),
        ("Driver de transistores (ULN2003)", "U", "dual", 16, "Transistor_Array:ULN2003A"),
        ("Driver de motor (L293D)", "U", "dual", 16, "Driver_Motor:L293D"),
        ("Microcontrolador (2 filas)", "U", "dual", 40, ""),
        ("Microcontrolador (4 lados)", "U", "quad", 44, ""),
        ("Circuito integrado (2 filas)", "U", "dual", 8, ""),
        ("Circuito integrado (4 lados)", "U", "quad", 44, ""),
        ("Circuito integrado BGA", "U", "grid", 64, ""),
        ("Sensor de temperatura (LM35)", "U", "three", 3, "Sensor_Temperature:LM35-LP"),
        ("Oscilador encapsulado", "X", "dual", 4, ""),
    ]),
    ("Electromecánicos y conexión", [
        (CONN_MATRIX, "J", "matrix", 10, "Connector_Generic:Conn_01x{n}"),
        ("Bornera", "J", "sip", 2, "Connector:Screw_Terminal_01x{n}"),
        ("Jack de alimentación", "J", "three", 3, "Connector:Barrel_Jack_Switch"),
        ("Conector USB", "J", "sip", 5, "Connector:USB_B_Micro"),
        ("Pulsador", "SW", "two", 2, "Switch:SW_Push"),
        ("Pulsador táctil 4 pines", "SW", "dual", 4, ""),
        ("Llave / interruptor (SPST)", "SW", "two", 2, "Switch:SW_SPST"),
        ("Llave inversora (SPDT)", "SW", "three", 3, "Switch:SW_SPDT"),
        ("DIP switch", "SW", "dual", 8, "Switch:SW_DIP_x{h}"),
        ("Relé", "K", "sip", 5, "Relay:G5LE-1"),
        ("Buzzer", "BZ", "two", 2, "Device:Buzzer"),
        ("Parlante", "LS", "two", 2, "Device:Speaker"),
        ("Motor DC", "M", "two", 2, "Motor:Motor_DC"),
        ("Batería / pila", "BT", "two", 2, "Device:Battery"),
        ("Display 7 segmentos", "U", "dual", 10, ""),
        ("Puente / jumper", "JP", "two", 2, "Jumper:Jumper_2_Open"),
        ("Punto de prueba", "TP", "sip", 1, "Connector:TestPoint"),
        (VIA, "VIA", "sip", 1, ""),
        ("Otro", "X", "sip", 2, ""),
    ]),
]
# tipos de versiones anteriores: se siguen leyendo (proyectos viejos), pero ya no aparecen en la lista
LEGACY_KINDS = [("Conector (matriz N × M)", "J", "matrix", 10, "Connector_Generic:Conn_01x{n}"),
                ("Conector 1 fila", "J", "sip", 4, "Connector_Generic:Conn_01x{n}"),
                ("Conector 2 filas", "J", "header2", 10, "Connector_Generic:Conn_02x{h}_Odd_Even")]
KINDS = [k for _, items in _K for k in items] + LEGACY_KINDS
KIND_GROUPS = [(cat, [k[0] for k in items]) for cat, items in _K]

TEMPLATES = [
    ("free", "Pines libres: los marco uno por uno con clics"),
    ("two", "2 pines (resistencia, capacitor, diodo…)"),
    ("three", "3 pines en línea (TO-92, TO-220, regulador)"),
    ("sot23", "SOT-23 (1 y 2 abajo, 3 arriba)"),
    ("sip", "Tira de 1 × N pines"),
    ("header2", "Conector 2 × N (impares arriba, pares abajo)"),
    ("dual", "2 filas — DIP / SOIC / TSSOP (en U)"),
    ("quad", "4 lados — QFP / QFN / PLCC"),
    ("grid", "Grilla filas × columnas (BGA: A1, A2…)"),
    ("matrix", "Matriz N × M de conectores (filas × columnas)"),
]


def uid():
    return uuid.uuid4().hex[:10]


# ------------------------------------------------------------------ símbolos de esquemático

# orden habitual de las patas 1-2-3 para los símbolos que numeran sus pines con letras
SYMBOL_ORDER = {
    "Device:Q_NPN": ["C", "B", "E"], "Device:Q_PNP": ["C", "B", "E"], "Device:Q_NPN_Darlington": ["C", "B", "E"],
    "Device:Q_PNP_Darlington": ["C", "B", "E"], "Device:Q_NMOS": ["G", "D", "S"], "Device:Q_PMOS": ["G", "D", "S"],
    "Device:Q_Triac": ["A1", "A2", "G"],
}
GUESS = {("R", 2): "Device:R", ("RV", 3): "Device:R_Potentiometer", ("VR", 3): "Device:R_Potentiometer",
         ("C", 2): "Device:C", ("L", 2): "Device:L", ("D", 2): "Device:D", ("LED", 2): "Device:LED",
         ("Y", 2): "Device:Crystal", ("X", 2): "Device:Crystal", ("F", 2): "Device:Fuse", ("Q", 3): "Device:Q_NPN",
         ("T", 3): "Device:Q_NPN", ("SW", 2): "Switch:SW_Push", ("S", 2): "Switch:SW_Push",
         ("TP", 1): "Connector:TestPoint", ("BZ", 2): "Device:Buzzer", ("LS", 2): "Device:Speaker",
         ("BT", 2): "Device:Battery", ("M", 2): "Motor:Motor_DC", ("FB", 2): "Device:FerriteBead",
         ("T", 4): "Device:Transformer_1P_1S", ("JP", 2): "Jumper:Jumper_2_Open", ("ZD", 2): "Device:D_Zener",
         ("TH", 2): "Device:Thermistor_NTC", ("RN", 2): "Device:R"}


def new_schematic():
    # placed: id de componente → {unidad: {"x", "y", "rot", "mirror"}}; wires: [x1, y1, x2, y2]
    # labels: {"id", "x", "y", "rot", "net", "kind": "label" | "power", "symbol"}
    return {"placed": {}, "wires": [], "labels": [], "junctions": []}


def kind_info(name):
    return next((k for k in KINDS if k[0] == name), None)


def kind_symbol(sym, n):
    return (sym or "").replace("{n}", f"{n:02d}").replace("{h}", f"{max(1, (n + 1) // 2):02d}")


def ref_prefix(ref):
    m = re.match(r"[A-Za-z#_]+", ref or "")
    return m.group(0).upper() if m else "X"


def guess_symbol(c):
    """Símbolo razonable para un componente sin símbolo elegido (por su prefijo y cantidad de pines)."""
    pre, n = ref_prefix(c["ref"]), len(c["pins"])
    if (pre, n) in GUESS:
        return GUESS[(pre, n)]
    if pre in ("J", "P", "CN", "CON", "X") and 1 <= n <= 40:
        return f"Connector_Generic:Conn_01x{n:02d}"
    return ""


def comp_symbol_id(c):
    s = c.get("symbol")
    if s is not None:
        return s
    k = kind_info(c.get("kind", ""))
    if k:
        return kind_symbol(k[4], len(c["pins"]))
    return guess_symbol(c)


def generic_style(c):
    return "sip" if ref_prefix(c["ref"]) in ("J", "P", "CN", "CON", "TP", "RN") else "dual"


def default_pinmap(symbol, pins):
    order = SYMBOL_ORDER.get(symbol)
    if order and len(pins) == len(order):
        ps = sorted(pins, key=lambda q: natural_key(q["num"]))
        return {s: q["id"] for s, q in zip(order, ps)}
    return {}


def default_params():
    return {
        "brightness": 0, "contrast": 0, "gamma": 100, "saturation": 0, "hue": 0, "temperature": 0,
        "auto_wb": False, "clahe": 0, "sharpness": 0, "sharp_radius": 15,
        "denoise": "none", "denoise_strength": 5,
        "grayscale": False, "channel": "all", "invert": False, "threshold": False, "threshold_block": 31,
    }


def new_image(file):
    return {"file": file, "quad": None, "rotate": 0, "flip_h": False, "flip_v": False,
            "params": default_params(), "board_flip": "h", "align": None}


def new_project():
    return {"version": 1, "images": {},
            "board": {"w": 0, "h": 0, "width_mm": 0.0, "height_mm": 0.0, "ppm": 0.0},
            "components": [], "nets": [], "net_colors": {}, "title": "",
            "routes": {},                              # "pinA|pinB" → puntos de quiebre [[x, y], …]
            "overlay": {"mix": 50, "front": "top"},    # superposición de caras: % de la cara de adelante
            "schematic": new_schematic()}


def normalize(p):
    base = new_project()
    for k, v in base.items():
        p.setdefault(k, copy.deepcopy(v))
    for k in ("board", "overlay", "schematic"):
        for kk, v in base[k].items():
            p[k].setdefault(kk, v)
    for side, info in p["images"].items():
        d = new_image(info.get("file", ""))
        for k, v in d.items():
            info.setdefault(k, v)
        for k, v in default_params().items():
            info["params"].setdefault(k, v)
    for c in p["components"]:
        d = new_component(c.get("ref", "X?"))
        for k, v in d.items():
            c.setdefault(k, v)
        for pin in c["pins"]:
            pin.setdefault("id", uid())
            pin.setdefault("name", "")
            pin.setdefault("net", "")
            pin["num"] = str(pin.get("num", ""))
    for n in all_nets(p):
        if n not in p["nets"]:
            p["nets"].append(n)
    return p


def new_component(ref, side="TH"):
    return {"id": uid(), "ref": ref, "name": "", "value": "", "package": "", "side": side, "notes": "",
            "pin_size": 14.0, "pins": [],
            "kind": "", "symbol": None, "pinmap": {}}   # símbolo KiCad (None = automático, "" = bloque genérico)


def new_pin(num, x, y, name="", net=""):
    return {"id": uid(), "num": str(num), "name": name, "x": float(x), "y": float(y), "net": net}


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


BGA_ROWS = [c for c in "ABCDEFGHJKLMNPRTUVWY"] + ["AA", "AB", "AC", "AD", "AE", "AF"]


def template_pins(kind, n, pitch, span, cols=4):
    """Lista de (número, dx, dy) centrada en (0, 0)."""
    out = []
    if kind == "two":
        out = [("1", -span / 2, 0), ("2", span / 2, 0)]
    elif kind == "three":
        out = [(str(i + 1), (i - 1) * pitch, 0) for i in range(3)]
    elif kind == "sot23":
        out = [("1", -pitch, span / 2), ("2", pitch, span / 2), ("3", 0, -span / 2)]
    elif kind == "sip":
        out = [(str(i + 1), (i - (n - 1) / 2) * pitch, 0) for i in range(n)]
    elif kind == "header2":
        m = max(1, (n + 1) // 2)
        for i in range(n):
            col, row = i // 2, i % 2
            out.append((str(i + 1), (col - (m - 1) / 2) * pitch, (row - 0.5) * span))
    elif kind == "dual":
        m = max(1, n // 2)
        for i in range(m):
            out.append((str(i + 1), -span / 2, (i - (m - 1) / 2) * pitch))
        for i in range(n - m):
            out.append((str(m + i + 1), span / 2, ((m - 1) / 2 - i) * pitch))
    elif kind == "quad":
        m = max(1, n // 4)
        s = span / 2
        k = 1
        for i in range(m):   # izquierda, de arriba hacia abajo
            out.append((str(k), -s, (i - (m - 1) / 2) * pitch)); k += 1
        for i in range(m):   # abajo, de izquierda a derecha
            out.append((str(k), (i - (m - 1) / 2) * pitch, s)); k += 1
        for i in range(m):   # derecha, de abajo hacia arriba
            out.append((str(k), s, ((m - 1) / 2 - i) * pitch)); k += 1
        for i in range(n - 3 * m):   # arriba, de derecha a izquierda
            out.append((str(k), ((m - 1) / 2 - i) * pitch, -s)); k += 1
    elif kind == "matrix":            # filas × columnas, numerada por filas
        cols = max(1, cols)
        rows = max(1, math.ceil(n / cols))
        for i in range(n):
            r, c = i // cols, i % cols
            out.append((str(i + 1), (c - (cols - 1) / 2) * pitch, (r - (rows - 1) / 2) * span))
    elif kind == "grid":
        cols = max(1, cols)
        rows = max(1, math.ceil(n / cols))
        for r in range(rows):
            for c in range(cols):
                if len(out) >= n:
                    break
                name = f"{BGA_ROWS[r % len(BGA_ROWS)]}{c + 1}"
                out.append((name, (c - (cols - 1) / 2) * pitch, (r - (rows - 1) / 2) * pitch))
    return out


# ------------------------------------------------------------------ componentes

def find_component(p, cid):
    return next((c for c in p["components"] if c["id"] == cid), None)


def find_pin(p, pid):
    for c in p["components"]:
        for pin in c["pins"]:
            if pin["id"] == pid:
                return c, pin
    return None, None


def next_ref(p, prefix):
    used = {c["ref"] for c in p["components"]}
    n = 1
    while f"{prefix}{n}" in used:
        n += 1
    return f"{prefix}{n}"


def comp_center(c):
    if not c["pins"]:
        return 0.0, 0.0
    xs = [q["x"] for q in c["pins"]]
    ys = [q["y"] for q in c["pins"]]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def rotate_component(c, deg=90, center=None):
    cx, cy = center if center is not None else comp_center(c)
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    for q in c["pins"]:
        dx, dy = q["x"] - cx, q["y"] - cy
        q["x"], q["y"] = cx + dx * ca - dy * sa, cy + dx * sa + dy * ca
    c["angle"] = (c.get("angle", 0.0) + deg) % 360


def scale_component(c, f):
    cx, cy = comp_center(c)
    for q in c["pins"]:
        q["x"], q["y"] = cx + (q["x"] - cx) * f, cy + (q["y"] - cy) * f
        if q.get("pad"):
            q["pad"] = [q["pad"][0] * f, q["pad"][1] * f, q["pad"][2]]
    c["pin_size"] = max(1.0, c["pin_size"] * f)
    if c.get("gen"):
        from .packages import scale_gen
        c["gen"] = scale_gen(c["gen"], f)


def mirror_component(c, cx=None):
    if cx is None:
        cx, _ = comp_center(c)
    for q in c["pins"]:
        q["x"] = 2 * cx - q["x"]
    c["angle"] = (-c.get("angle", 0.0)) % 360
    c["mirror"] = not c.get("mirror", False)


def clone_component(p, c, dx=40, dy=40):
    d = copy.deepcopy(c)
    d["id"] = uid()
    m = re.match(r"^([A-Za-z_]+)", c["ref"])
    d["ref"] = next_ref(p, m.group(1) if m else "X")
    ids = {}
    for q in d["pins"]:
        new = uid()
        ids[q["id"]] = new
        q["id"] = new
        q["x"] += dx
        q["y"] += dy          # los nodos se conservan (se borran con «Limpiar pines»)
    d["pinmap"] = {k: ids.get(v, "") for k, v in (d.get("pinmap") or {}).items()}
    return d


# ------------------------------------------------------------------ nodos

def all_nets(p):
    seen = list(p.get("nets", []))
    for c in p["components"]:
        for q in c["pins"]:
            if q["net"] and q["net"] not in seen:
                seen.append(q["net"])
    return seen


def pins_by_net(p):
    out = {n: [] for n in p["nets"]}
    for c in p["components"]:
        for q in c["pins"]:
            if q["net"]:
                out.setdefault(q["net"], []).append((c, q))
    for n in out:
        out[n].sort(key=lambda cq: (natural_key(cq[0]["ref"]), natural_key(cq[1]["num"])))
    return out


def next_node_name(p, base="Nodo-"):
    used = set(all_nets(p))
    n = 1
    while f"{base}{n}" in used:
        n += 1
    return f"{base}{n}"


def add_net(p, name):
    name = name.strip()
    if name and name not in p["nets"]:
        p["nets"].append(name)
    return name


def rename_net(p, old, new):
    new = new.strip()
    if not new or old == new:
        return
    merged = new in p["nets"]
    for c in p["components"]:
        for q in c["pins"]:
            if q["net"] == old:
                q["net"] = new
    for lb in p.get("schematic", {}).get("labels", []):
        if lb.get("net") == old:
            lb["net"] = new
    if merged:
        p["nets"] = [n for n in p["nets"] if n != old]
    else:
        p["nets"] = [new if n == old else n for n in p["nets"]]
    if old in p["net_colors"]:
        p["net_colors"].setdefault(new, p["net_colors"].pop(old))


def delete_net(p, name):
    for c in p["components"]:
        for q in c["pins"]:
            if q["net"] == name:
                q["net"] = ""
    p["nets"] = [n for n in p["nets"] if n != name]
    p["net_colors"].pop(name, None)


SPECIAL_COLORS = {"GND": "#9E9E9E", "AGND": "#8D8D8D", "DGND": "#8D8D8D", "0": "#9E9E9E"}


def net_color(p, name):
    if not name:
        return "#B0B0B0"
    if name in p.get("net_colors", {}):
        return p["net_colors"][name]
    up = name.upper()
    if up in SPECIAL_COLORS:
        return SPECIAL_COLORS[up]
    if up.startswith(("VCC", "VDD", "V+", "VIN")) or re.match(r"^\+?\d+(V\d*|\.\d+V)$", up) or up in ("3V3", "5V"):
        return "#FF5252"
    h = int(hashlib.md5(name.encode()).hexdigest()[:6], 16)
    r, g, b = colorsys.hsv_to_rgb((h % 360) / 360.0, 0.65 + (h >> 9) % 30 / 100, 0.95)
    return "#%02X%02X%02X" % (int(r * 255), int(g * 255), int(b * 255))


def route_key(a, b):
    return "|".join(sorted((a, b)))


def net_edges(p, pins):
    """Conexiones (i, j) que unen los pines de un nodo: árbol mínimo, pero las conexiones con puntos de
    quiebre dibujados por el usuario se mantienen mientras ambos pines sigan en el nodo."""
    n = len(pins)
    routes = p.get("routes", {})
    cand = []
    for i in range(n):
        for j in range(i + 1, n):
            a, b = pins[i], pins[j]
            w = -1.0 if routes.get(route_key(a["id"], b["id"])) else math.hypot(a["x"] - b["x"], a["y"] - b["y"])
            cand.append((w, i, j))
    cand.sort()
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    edges = []
    for _, i, j in cand:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj
            edges.append((i, j))
            if len(edges) == n - 1:
                break
    return edges


def mst_edges(points):
    """Árbol de expansión mínima (Prim) para dibujar las conexiones de un nodo."""
    n = len(points)
    if n < 2:
        return []
    used = [False] * n
    dist = [math.inf] * n
    parent = [-1] * n
    dist[0] = 0
    edges = []
    for _ in range(n):
        u = min((i for i in range(n) if not used[i]), key=lambda i: dist[i])
        used[u] = True
        if parent[u] >= 0:
            edges.append((parent[u], u))
        for v in range(n):
            if not used[v]:
                d = math.dist(points[u], points[v])
                if d < dist[v]:
                    dist[v], parent[v] = d, u
    return edges


# ------------------------------------------------------------------ netlist

def check(p):
    """Avisos sobre el relevamiento (lista de textos)."""
    out = []
    refs = {}
    for c in p["components"]:
        refs.setdefault(c["ref"], []).append(c)
        if not c["pins"]:
            out.append(f"{c['ref']}: no tiene pines")
        free = [q["num"] for q in c["pins"] if not q["net"]]
        if free and c["pins"]:
            out.append(f"{c['ref']}: pin(es) sin nodo: {', '.join(sorted(free, key=natural_key))}")
        nums = [q["num"] for q in c["pins"]]
        dup = sorted({x for x in nums if nums.count(x) > 1}, key=natural_key)
        if dup:
            out.append(f"{c['ref']}: número de pin repetido: {', '.join(dup)}")
    for r, cs in refs.items():
        if len(cs) > 1:
            out.append(f"Referencia repetida: {r} ({len(cs)} componentes)")
    for net, pins in pins_by_net(p).items():
        if len(pins) == 1:
            c, q = pins[0]
            out.append(f"Nodo «{net}» tiene una sola conexión ({c['ref']}-{q['num']})")
    return out


def is_via(c):
    return c.get("kind") == VIA


def sorted_components(p):
    return sorted(p["components"], key=lambda c: natural_key(c["ref"]))


def used_nets(p):
    return {n: v for n, v in pins_by_net(p).items() if v}


def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def export_kicad(p):
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    L = ["(export (version \"E\")",
         f"  (design (source {_q(p.get('title') or 'relevamiento')}) (date {_q(now)}) (tool \"RevPCB\"))",
         "  (components"]
    for c in sorted_components(p):
        L.append(f"    (comp (ref {_q(c['ref'])})")
        L.append(f"      (value {_q(c['value'] or c['name'] or '~')})")
        if c["package"]:
            L.append(f"      (footprint {_q(c['package'])})")
        L.append(f"      (libsource (lib \"revpcb\") (part {_q(c['name'] or c['ref'])}) (description {_q(c['notes'])}))")
        L.append("      (fields (field (name \"Lado\") " + _q(SIDE_SHORT[c['side']]) + "))")
        L.append("    )")
    L.append("  )")
    L.append("  (nets")
    for code, (net, pins) in enumerate(used_nets(p).items(), 1):
        L.append(f"    (net (code {_q(code)}) (name {_q(net)})")
        for c, q in pins:
            extra = f" (pinfunction {_q(q['name'])})" if q["name"] else ""
            L.append(f"      (node (ref {_q(c['ref'])}) (pin {_q(q['num'])}){extra})")
        L.append("    )")
    L.append("  )")
    L.append(")")
    return "\n".join(L) + "\n"


def export_protel(p):
    L = []
    for c in sorted_components(p):
        L += ["[", c["ref"], c["package"] or "", c["value"] or c["name"] or "", "", "", "]"]
    for net, pins in used_nets(p).items():
        L += ["(", net] + [f"{c['ref']}-{q['num']}" for c, q in pins] + [")"]
    return "\n".join(L) + "\n"


def export_csv(p):
    f = io.StringIO()
    w = csv.writer(f, delimiter=";", lineterminator="\n")
    w.writerow(["Referencia", "Pin", "Nombre del pin", "Nodo", "Componente", "Valor", "Encapsulado", "Lado"])
    for c in sorted_components(p):
        for q in sorted(c["pins"], key=lambda q: natural_key(q["num"])):
            w.writerow([c["ref"], q["num"], q["name"], q["net"], c["name"], c["value"], c["package"],
                        SIDE_SHORT[c["side"]]])
    return f.getvalue()


def export_text(p):
    L = [f"NETLIST — {p.get('title') or 'relevamiento'}",
         f"Generado: {datetime.datetime.now():%Y-%m-%d %H:%M}", "", "COMPONENTES", "-----------"]
    for c in sorted_components(p):
        parts = [x for x in (c["name"], c["value"], c["package"], SIDE_SHORT[c["side"]]) if x]
        L.append(f"{c['ref']:8s} {' | '.join(parts)}")
        for q in sorted(c["pins"], key=lambda q: natural_key(q["num"])):
            nm = f" ({q['name']})" if q["name"] else ""
            L.append(f"         pin {q['num']}{nm} → {q['net'] or '(sin conectar)'}")
    L += ["", "NODOS", "-----"]
    for net, pins in used_nets(p).items():
        L.append(f"{net}: " + ", ".join(f"{c['ref']}-{q['num']}" for c, q in pins))
    return "\n".join(L) + "\n"


def _spice_node(net, ref, num):
    if not net:
        return re.sub(r"\W", "_", f"NC_{ref}_{num}")
    if net.upper() in ("GND", "0", "AGND", "DGND"):
        return "0"
    return re.sub(r"\W", "_", net)


def export_spice(p):
    L = [f"* {p.get('title') or 'relevamiento'} — netlist generada por RevPCB", "* GND se exporta como nodo 0", ""]
    for c in sorted_components(p):
        pins = sorted(c["pins"], key=lambda q: natural_key(q["num"]))
        nodes = " ".join(_spice_node(q["net"], c["ref"], q["num"]) for q in pins)
        ref = re.sub(r"\W", "_", c["ref"])
        letter = ref[:1].upper()
        val = c["value"] or c["name"] or "?"
        if letter in "RCL" and len(pins) == 2:
            L.append(f"{ref} {nodes} {val.replace(' ', '')}")
        elif letter == "D" and len(pins) == 2:
            L.append(f"{ref} {nodes} {re.sub(r'\W', '_', val)}")
        else:
            L.append(f"X{ref} {nodes} {re.sub(r'\W', '_', c['name'] or val)}")
    L += ["", ".end"]
    return "\n".join(L) + "\n"


def export_json(p):
    data = {"title": p.get("title", ""),
            "components": [{k: c[k] for k in ("ref", "name", "value", "package", "side", "notes")} |
                           {"pins": [{"num": q["num"], "name": q["name"], "net": q["net"]}
                                     for q in sorted(c["pins"], key=lambda q: natural_key(q["num"]))]}
                           for c in sorted_components(p)],
            "nets": {n: [f"{c['ref']}-{q['num']}" for c, q in v] for n, v in used_nets(p).items()}}
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def export_bom(p):
    groups = {}
    for c in sorted_components(p):
        if is_via(c):              # las vías no son piezas
            continue
        key = (c["name"], c["value"], c["package"])
        groups.setdefault(key, []).append(c["ref"])
    f = io.StringIO()
    w = csv.writer(f, delimiter=";", lineterminator="\n")
    w.writerow(["Cantidad", "Referencias", "Componente", "Valor", "Encapsulado"])
    for (name, value, pkg), refs in sorted(groups.items(), key=lambda kv: natural_key(kv[1][0])):
        w.writerow([len(refs), ", ".join(refs), name, value, pkg])
    return f.getvalue()


FORMATS = [
    ("kicad", "KiCad (.net)", "net", export_kicad),
    ("protel", "Protel / Tango / PADS (.net)", "net", export_protel),
    ("spice", "SPICE (.cir)", "cir", export_spice),
    ("csv", "Tabla CSV (Excel)", "csv", export_csv),
    ("text", "Texto legible (.txt)", "txt", export_text),
    ("json", "JSON (para el esquemático automático)", "json", export_json),
    ("bom", "Lista de materiales — BOM (.csv)", "csv", export_bom),
]
