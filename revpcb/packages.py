"""Encapsulados genéricos con medidas estándar (en mm) y generación paramétrica de componentes.

Cada componente creado desde una plantilla guarda en c["gen"] cómo se generó (en píxeles de la placa), así sus
medidas se pueden cambiar después (paso, separación, tamaño de pad, cantidad de pines…) sin volver a crearlo, y
en c["angle"] / c["mirror"] cómo está girado. Las medidas son nominales (aprox. IPC-7351 / hojas de datos): sirven
para reconocer y calibrar a ojo sobre la foto, no para fabricar.

Disposiciones (tpl): two, three, sot23, sip, header2, dual, quad, grid, matrix y "pkg" (lista fija de pads).
Cuerpo: {"w": [modo, v], "h": [modo, v], "shape": "rect"|"round"} con modo "fix" (medida fija) o "ext"
(extensión de los centros de los pads en ese eje + v), así acompaña los cambios de paso, separación o cantidad.
"""
import copy
import math

# ------------------------------------------------------------------ catálogo

CATALOG = []          # lista de dicts
BY_NAME = {}
GROUPS = []           # [(categoría, [nombres])]


def _body(w, h, shape="rect"):
    return {"w": list(w) if isinstance(w, (list, tuple)) else ["fix", w],
            "h": list(h) if isinstance(h, (list, tuple)) else ["fix", h], "shape": shape}


def _add(cat, name, tpl, n=None, pitch=0.0, span=0.0, pad=None, body=None, pins=None, cols=None, rows=None,
         desc="", kinds=(), order="rows"):
    d = {"name": name, "cat": cat, "tpl": tpl, "n": n, "pitch": pitch, "span": span, "pad": pad, "body": body,
         "pins": pins, "cols": cols, "rows": rows, "desc": desc, "kinds": tuple(kinds), "order": order}
    CATALOG.append(d)
    BY_NAME[name] = d
    if not GROUPS or GROUPS[-1][0] != cat:
        GROUPS.append((cat, []))
    GROUPS[-1][1].append(name)


def _chip(cat, name, span, pw, ph, bl, bw, desc="", kinds=()):
    """2 pads rectangulares enfrentados (resistencias / capacitores SMD, diodos SMD)."""
    _add(cat, name, "two", 2, 0, span, [pw, ph, "rect"], _body(("ext", bl - span), bw), desc=desc, kinds=kinds)


R, C = ("Resistencia",), ("Capacitor",)
RC = ("Resistencia", "Capacitor", "Inductor / bobina", "Ferrite", "Fusible", "Fusible rearmable (PTC)",
      "Termistor NTC", "Termistor PTC", "Varistor")
D = ("Diodo", "Diodo zener", "Diodo Schottky", "Diodo TVS", "LED")

# --- SMD de 2 terminales
for nm, span, pw, ph, bl, bw in (("0201", 0.6, 0.32, 0.36, 0.6, 0.3), ("0402", 1.0, 0.5, 0.6, 1.0, 0.5),
                                 ("0603", 1.6, 0.8, 0.95, 1.6, 0.8), ("0805", 1.9, 1.0, 1.45, 2.0, 1.25),
                                 ("1206", 3.0, 1.15, 1.8, 3.2, 1.6), ("1210", 3.0, 1.15, 2.7, 3.2, 2.5),
                                 ("1812", 4.4, 1.4, 3.4, 4.5, 3.2), ("2010", 4.8, 1.25, 2.5, 5.0, 2.5),
                                 ("2512", 6.0, 1.4, 3.35, 6.3, 3.2)):
    _chip("SMD 2 terminales (chip)", f"Chip {nm}", span, pw, ph, bl, bw, f"{bl} × {bw} mm", RC)
for nm, span, pw, ph, bl, bw in (("MiniMELF (SOD-80)", 3.3, 1.0, 1.6, 3.5, 1.4), ("MELF", 5.0, 1.6, 2.5, 5.8, 2.2),
                                 ("SOD-523", 1.6, 0.6, 0.7, 1.2, 0.8), ("SOD-323", 2.2, 0.6, 0.5, 1.7, 1.25),
                                 ("SOD-123", 3.3, 0.9, 1.2, 2.7, 1.6), ("SMA (DO-214AC)", 4.0, 2.0, 1.7, 4.3, 2.6),
                                 ("SMB (DO-214AA)", 4.4, 2.2, 2.2, 4.6, 3.6), ("SMC (DO-214AB)", 6.8, 2.5, 3.3, 7.0, 5.9)):
    _chip("SMD 2 terminales (diodos)", nm, span, pw, ph, bl, bw, f"{bl} × {bw} mm", D + R)
for nm, span, pw, ph, bl, bw in (("Tantalio A (3216)", 3.0, 1.3, 1.4, 3.2, 1.6), ("Tantalio B (3528)", 3.1, 1.5, 2.3, 3.5, 2.8),
                                 ("Tantalio C (6032)", 5.2, 2.2, 2.4, 6.0, 3.2), ("Tantalio D (7343)", 6.4, 2.4, 2.6, 7.3, 4.3)):
    _chip("Capacitores SMD", nm, span, pw, ph, bl, bw, f"{bl} × {bw} mm", ("Capacitor", "Capacitor electrolítico"))
for dia, span, pw, ph in ((4, 3.4, 2.0, 1.0), (5, 4.0, 2.4, 1.2), (6.3, 4.8, 2.8, 1.6), (8, 6.0, 3.2, 1.8),
                          (10, 7.6, 3.6, 1.8)):
    _add("Capacitores SMD", f"Electrolítico SMD Ø{dia}", "two", 2, 0, span, [pw, ph, "rect"],
         _body(dia + 0.3, dia + 0.3), desc=f"cuerpo {dia} × {dia} mm", kinds=("Capacitor electrolítico",))

# --- pasantes de 2 terminales
for nm, span, pad, bl, bw in (("Resistencia 1/8 W (0204)", 7.62, 1.4, 3.6, 1.6),
                              ("Resistencia 1/4 W (0207)", 10.16, 1.6, 6.3, 2.5),
                              ("Resistencia 1/2 W (0309)", 12.7, 1.8, 9.0, 3.2),
                              ("Resistencia 1 W (0411)", 15.24, 2.0, 11.0, 4.0),
                              ("Resistencia 2 W", 20.32, 2.2, 15.0, 5.0),
                              ("Resistencia 5 W (cerámica)", 27.94, 2.4, 22.0, 9.5)):
    _add("Pasantes axiales", nm, "two", 2, 0, span, [pad, pad, "round"], _body(bl, bw), desc=f"paso {span} mm",
         kinds=R + ("Inductor / bobina", "Ferrite", "Fusible"))
for nm, span, pad, bl, bw in (("Diodo DO-35", 7.62, 1.6, 4.0, 1.9), ("Diodo DO-41 (1N4007)", 10.16, 2.0, 5.2, 2.7),
                              ("Diodo DO-15", 12.7, 2.2, 7.6, 3.6), ("Diodo DO-201 (1N5408)", 15.24, 2.6, 9.5, 5.3)):
    _add("Pasantes axiales", nm, "two", 2, 0, span, [pad, pad, "round"], _body(bl, bw), desc=f"paso {span} mm",
         kinds=D)
for dia, p, pad in ((4, 1.5, 1.2), (5, 2.0, 1.4), (6.3, 2.5, 1.5), (8, 3.5, 1.7), (10, 5.0, 1.8),
                    (12.5, 5.0, 2.0), (16, 7.5, 2.2), (18, 7.5, 2.4), (22, 10.0, 2.6), (25, 10.0, 2.8),
                    (30, 10.0, 3.0), (35, 10.0, 3.0)):
    _add("Capacitores pasantes", f"Electrolítico radial Ø{dia} P{p}", "two", 2, 0, p, [pad, pad, "round"],
         _body(dia, dia, "round"), desc=f"Ø {dia} mm, paso {p} mm", kinds=("Capacitor electrolítico", "Capacitor"))
for nm, p, pad, bl, bw in (("Cerámico disco P2,54", 2.54, 1.4, 5.0, 2.5), ("Cerámico disco P5,08", 5.08, 1.5, 7.0, 3.0),
                           ("Poliéster / film P5", 5.0, 1.5, 7.2, 3.5), ("Poliéster / film P7,5", 7.5, 1.6, 10.0, 4.0),
                           ("Poliéster / film P10", 10.0, 1.8, 13.0, 5.0), ("Poliéster / film P15", 15.0, 2.0, 18.0, 6.0),
                           ("Poliéster / film P22,5", 22.5, 2.2, 26.5, 8.5)):
    _add("Capacitores pasantes", nm, "two", 2, 0, p, [pad, pad, "round"], _body(bl, bw), desc=f"paso {p} mm",
         kinds=("Capacitor",))
_add("Capacitores pasantes", "LED 3 mm", "two", 2, 0, 2.54, [1.6, 1.6, "round"], _body(3.8, 3.8, "round"),
     desc="paso 2,54 mm", kinds=("LED",))
_add("Capacitores pasantes", "LED 5 mm", "two", 2, 0, 2.54, [1.8, 1.8, "round"], _body(5.8, 5.8, "round"),
     desc="paso 2,54 mm", kinds=("LED",))
_add("Capacitores pasantes", "Buzzer Ø12", "two", 2, 0, 7.6, [2.0, 2.0, "round"], _body(12, 12, "round"),
     desc="paso 7,6 mm", kinds=("Buzzer",))
_add("Capacitores pasantes", "Cristal HC-49/S", "two", 2, 0, 4.88, [1.5, 1.5, "round"], _body(11.0, 4.65),
     desc="paso 4,88 mm", kinds=("Cristal",))
_add("Capacitores pasantes", "Cristal HC-49/U", "two", 2, 0, 4.88, [1.5, 1.5, "round"], _body(11.0, 4.65),
     desc="paso 4,88 mm", kinds=("Cristal",))

# --- transistores
Q3 = ("Transistor NPN", "Transistor PNP", "MOSFET canal N", "MOSFET canal P", "Darlington NPN", "JFET canal N",
      "IGBT", "Triac", "Tiristor (SCR)", "Regulador 78xx / 79xx", "Regulador ajustable (LM317)",
      "Referencia de tensión (TL431)", "Sensor de temperatura (LM35)")
for nm, p, pad, bl, bw in (("TO-92 (en línea 1,27)", 1.27, 1.1, 4.8, 3.8), ("TO-92 (patas abiertas 2,54)", 2.54, 1.5, 4.8, 3.8),
                           ("TO-126", 2.28, 1.8, 8.0, 3.2), ("TO-220", 2.54, 2.0, 10.2, 4.6),
                           ("TO-220F (aislado)", 2.54, 2.0, 10.2, 4.7), ("TO-247", 5.45, 2.8, 15.9, 5.0),
                           ("TO-3P", 5.45, 2.8, 15.6, 4.8)):
    _add("Transistores pasantes", nm, "three", 3, p, 0, [pad, pad, "round"], _body(bl, bw), desc=f"paso {p} mm",
         kinds=Q3)
_add("Transistores SMD", "SOT-23", "sot23", 3, 0.95, 2.2, [0.6, 1.0, "rect"], _body(2.9, 1.3), desc="3 pines",
     kinds=Q3 + ("Transistor SMD (SOT-23)",) + D)
_add("Transistores SMD", "SOT-323 (SC-70)", "sot23", 3, 0.65, 1.9, [0.4, 0.8, "rect"], _body(2.0, 1.25),
     kinds=Q3 + ("Transistor SMD (SOT-23)",))


def _pads(spec, w, h, shape="rect"):
    return [[str(n), x, y, w, h, shape] for n, x, y in spec]


_add("Transistores SMD", "SOT-23-5", "pkg", 5, pins=_pads(
    [(1, -0.95, 1.1), (2, 0, 1.1), (3, 0.95, 1.1), (4, 0.95, -1.1), (5, -0.95, -1.1)], 0.6, 1.1),
    body=_body(2.9, 1.6))
_add("Transistores SMD", "SOT-23-6", "pkg", 6, pins=_pads(
    [(1, -0.95, 1.1), (2, 0, 1.1), (3, 0.95, 1.1), (4, 0.95, -1.1), (5, 0, -1.1), (6, -0.95, -1.1)], 0.6, 1.1),
    body=_body(2.9, 1.6))
_add("Transistores SMD", "SOT-89", "pkg", 3, pins=_pads([(1, -1.5, 1.7), (3, 1.5, 1.7)], 0.9, 1.4) +
     [["2", 0, 0.4, 1.8, 3.9, "rect"]], body=_body(4.5, 2.5), kinds=Q3)
_add("Transistores SMD", "SOT-223", "pkg", 4, pins=_pads([(1, -2.3, 3.15), (2, 0, 3.15), (3, 2.3, 3.15)], 0.95, 2.0) +
     [["4", 0, -3.15, 3.3, 2.0, "rect"]], body=_body(6.5, 3.5), kinds=Q3 + ("Regulador LDO (AMS1117)",))
_add("Transistores SMD", "DPAK (TO-252)", "pkg", 3, pins=_pads([(1, -2.28, 4.0), (3, 2.28, 4.0)], 1.2, 2.2) +
     [["2", 0, -1.5, 5.8, 6.0, "rect"]], body=_body(6.6, 6.2), kinds=Q3)
_add("Transistores SMD", "D2PAK (TO-263)", "pkg", 3, pins=_pads([(1, -2.54, 6.2), (3, 2.54, 6.2)], 1.1, 3.0) +
     [["2", 0, -1.6, 10.6, 9.0, "rect"]], body=_body(10.2, 8.9), kinds=Q3)
_add("Transistores SMD", "PowerPAK SO-8 / DFN 5×6", "dual", 8, 1.27, 5.4, [1.4, 0.65, "rect"],
     _body(("ext", 5.0 - 5.4), ("ext", 0.0)), kinds=Q3)

# --- integrados de 2 filas
IC = ("Circuito integrado (2 filas)", "Microcontrolador (2 filas)", "Amplificador operacional doble (LM358)",
      "Amplificador operacional cuádruple (LM324)", "Comparador doble (LM393)", "Temporizador 555",
      "Registro de desplazamiento 74HC595", "Compuertas lógicas 74xx / 40xx", "EEPROM 24Cxx",
      "Interfaz RS-232 (MAX232)", "Interfaz RS-485 (MAX485)", "Driver de transistores (ULN2003)",
      "Driver de motor (L293D)", "Optoacoplador")


def _dual(cat, name, n, pitch, span, pw, ph, bw, blen_extra, kinds=IC, desc=""):
    _add(cat, name, "dual", n, pitch, span, [pw, ph, "rect" if ph != pw else "round"],
         _body(("ext", bw - span), ("ext", blen_extra)), desc=desc, kinds=kinds)


for n in (4, 6, 8, 14, 16, 18, 20, 22, 24, 28):
    _dual("DIP (pasante)", f"DIP-{n}", n, 2.54, 7.62, 1.6, 1.6, 6.4, 1.7, desc="300 mil")
for n in (24, 28, 32, 40, 48):
    _dual("DIP (pasante)", f"DIP-{n} ancho", n, 2.54, 15.24, 1.6, 1.6, 13.7, 1.7, desc="600 mil")
for n in (8, 14, 16):
    _dual("SOIC / SOP", f"SOIC-{n}", n, 1.27, 5.4, 1.55, 0.6, 3.9, 1.0, desc="3,9 mm")
for n in (16, 18, 20, 24, 28):
    _dual("SOIC / SOP", f"SOIC-{n} ancho", n, 1.27, 9.3, 2.0, 0.6, 7.5, 1.0, desc="7,5 mm")
for n in (8, 14, 16, 20, 24, 28, 38):
    _dual("SOIC / SOP", f"TSSOP-{n}", n, 0.65, 5.8, 1.5, 0.4, 4.4, 0.8, desc="4,4 mm, paso 0,65")
for n in (16, 20, 24, 28):
    _dual("SOIC / SOP", f"SSOP-{n}", n, 0.65, 7.0, 1.5, 0.4, 5.3, 0.8, desc="5,3 mm, paso 0,65")
_dual("SOIC / SOP", "MSOP-8", 8, 0.65, 4.4, 1.45, 0.42, 3.0, 1.0, desc="paso 0,65")
_dual("SOIC / SOP", "MSOP-10", 10, 0.5, 4.4, 1.45, 0.3, 3.0, 1.0, desc="paso 0,5")
_dual("SOIC / SOP", "TSOP-48 (memorias)", 48, 0.5, 19.6, 1.3, 0.3, 18.4, 0.5, desc="12 × 18 mm")


def _quad(cat, name, n, pitch, span, pw, ph, body, kinds=("Circuito integrado (4 lados)",
                                                          "Microcontrolador (4 lados)"), desc=""):
    _add(cat, name, "quad", n, pitch, span, [pw, ph, "rect"], _body(("ext", body - span), ("ext", body - span)),
         desc=desc or f"{body} × {body} mm, paso {pitch}", kinds=kinds)


for n, b, p in ((32, 7, 0.8), (44, 10, 0.8), (48, 7, 0.5), (64, 10, 0.5), (80, 12, 0.5), (100, 14, 0.5),
                (128, 14, 0.4), (144, 20, 0.5), (176, 24, 0.5), (208, 28, 0.5), (256, 28, 0.4)):
    _quad("QFP (4 lados)", f"LQFP / TQFP-{n}", n, p, b + 1.4, 1.5, min(0.55, p * 0.6), b)
for n, b, p in ((44, 10, 0.8), (64, 14, 0.8), (80, 14, 0.65), (100, 20, 0.65)):
    _quad("QFP (4 lados)", f"PQFP-{n}", n, p, b + 3.0, 2.0, min(0.55, p * 0.6), b)
for n, b, p in ((16, 3, 0.5), (20, 4, 0.5), (24, 4, 0.5), (28, 5, 0.5), (32, 5, 0.5), (40, 6, 0.5), (48, 7, 0.5),
                (56, 8, 0.5), (64, 9, 0.5)):
    _quad("QFN (4 lados, sin patas)", f"QFN-{n}", n, p, b - 0.1, 0.8, 0.3, b)
for n, b in ((20, 9.0), (28, 11.5), (44, 16.6), (52, 19.1), (68, 24.2), (84, 29.3)):
    _quad("PLCC (4 lados)", f"PLCC-{n}", n, 1.27, b - 0.7, 2.0, 0.6, b)
for n, cols, p, pad in ((64, 8, 1.0, 0.5), (100, 10, 1.0, 0.5), (144, 12, 0.8, 0.4), (196, 14, 0.8, 0.4),
                        (256, 16, 1.0, 0.5), (324, 18, 0.8, 0.4), (484, 22, 1.0, 0.5)):
    _add("BGA", f"BGA-{n} ({cols}×{cols}, {p})", "grid", n, p, 0, [pad, pad, "round"],
         _body(("ext", 1.6), ("ext", 1.6)), cols=cols, kinds=("Circuito integrado BGA",))

# --- vías y puntos de prueba (un solo pad redondo)
for drill, pad in ((0.3, 0.6), (0.4, 0.8), (0.5, 1.0), (0.8, 1.5)):
    _add("Vías y puntos de prueba", f"Vía {drill:g} / {pad:g} mm".replace(".", ","), "sip", 1, 0, 0,
         [pad, pad, "round"], desc="agujero / pad", kinds=("Vía",))
for pad in (1.0, 1.5, 2.0):
    _add("Vías y puntos de prueba", f"Punto de prueba Ø{pad:g} mm".replace(".", ","), "sip", 1, 0, 0,
         [pad, pad, "round"], desc="pad redondo", kinds=("Punto de prueba",))

# --- conectores
CONN = "Matriz de conectores N × M"
J1 = (CONN, "Conector 1 fila", "Bornera", "Otro", "Punto de prueba", "Conector USB", "Red de resistencias (SIP)")
J2 = (CONN, "Conector 2 filas")
for p, pad, bh, desc in ((2.54, 1.7, 2.54, "tira de pines / header"), (2.0, 1.35, 2.0, "header 2,0 mm"),
                         (1.27, 0.9, 1.27, "header 1,27 mm")):
    nm = f"{p:g}".replace(".", ",")
    # todas matrices: 1 × N, 2 × N (impares arriba = numerada por columnas) y N × M
    _add("Conectores", f"Tira 1 × N paso {nm}", "matrix", None, p, p, [pad, pad, "round"],
         _body(("ext", p), bh), rows=1, desc=desc, kinds=J2)
    _add("Conectores", f"Tira 2 × N paso {nm}", "matrix", None, p, p, [pad, pad, "round"],
         _body(("ext", p), ("ext", p)), rows=2, desc=desc + " (impares arriba)", kinds=J2, order="cols")
    _add("Conectores", f"Matriz N × M paso {nm}", "matrix", None, p, p, [pad, pad, "round"],
         _body(("ext", p), ("ext", p)), desc=desc + " (filas × columnas)", kinds=J2)
_add("Conectores", "IDC / caja 2 × N 2,54", "matrix", None, 2.54, 2.54, [1.7, 1.7, "round"],
     _body(("ext", 10.2), 8.9), rows=2, desc="conector de cinta plana", kinds=J2, order="cols")
for nm, p, pad, bh in (("JST XH 2,5", 2.5, 1.7, 5.75), ("JST PH 2,0", 2.0, 1.2, 4.5), ("JST EH 2,5", 2.5, 1.6, 3.8),
                       ("JST SH 1,0 (SMD)", 1.0, 0.6, 4.2), ("Molex KK 2,54", 2.54, 1.7, 5.8),
                       ("Molex Micro-Fit 3,0", 3.0, 1.9, 5.8), ("Molex Mini-Fit 4,2", 4.2, 2.4, 6.5),
                       ("Dupont 2,54", 2.54, 1.7, 2.54)):
    _add("Conectores", nm, "sip", None, p, 0, [pad, pad, "round" if "SMD" not in nm else "rect"],
         _body(("ext", p + 2.4), bh), desc=f"paso {nm.split()[-1]} mm", kinds=J1)
for p, pad, bh in ((5.08, 2.4, 9.0), (5.0, 2.4, 9.0), (3.81, 2.1, 8.0), (3.5, 2.0, 7.0), (2.54, 1.6, 6.5),
                   (7.62, 2.8, 11.0)):
    nm = f"{p:g}".replace(".", ",")
    _add("Conectores", f"Bornera paso {nm}", "sip", None, p, 0, [pad, pad, "round"], _body(("ext", p), bh),
         desc="bornera a tornillo", kinds=("Bornera",) + J1)

# --- electromecánicos
_add("Electromecánicos", "Pulsador táctil 6 × 6", "pkg", 4,
     pins=_pads([(1, -3.25, -2.25), (2, 3.25, -2.25), (3, -3.25, 2.25), (4, 3.25, 2.25)], 2.0, 2.0, "round"),
     body=_body(6.0, 6.0), kinds=("Pulsador táctil 4 pines", "Pulsador"))
_add("Electromecánicos", "Pulsador táctil 12 × 12", "pkg", 4,
     pins=_pads([(1, -6.25, -2.5), (2, 6.25, -2.5), (3, -6.25, 2.5), (4, 6.25, 2.5)], 2.2, 2.2, "round"),
     body=_body(12.0, 12.0), kinds=("Pulsador táctil 4 pines", "Pulsador"))
_add("Electromecánicos", "Pulsador SMD 6 × 3,5", "pkg", 2,
     pins=_pads([(1, -3.6, 0), (2, 3.6, 0)], 1.6, 1.4), body=_body(6.0, 3.5), kinds=("Pulsador",))
_add("Electromecánicos", "Cristal SMD 3225 (4 pads)", "pkg", 4,
     pins=_pads([(1, -1.1, 0.8), (2, 1.1, 0.8), (3, 1.1, -0.8), (4, -1.1, -0.8)], 1.4, 1.15),
     body=_body(3.2, 2.5), kinds=("Cristal", "Oscilador encapsulado"))
_add("Electromecánicos", "Cristal SMD HC-49 (2 pads)", "two", 2, 0, 9.5, [5.5, 2.0, "rect"], _body(11.4, 4.7),
     kinds=("Cristal",))
_add("Electromecánicos", "Preset 3386 (pasante)", "pkg", 3,
     pins=_pads([(1, -2.54, 2.54), (2, 0, -2.54), (3, 2.54, 2.54)], 1.7, 1.7, "round"), body=_body(9.5, 9.5),
     kinds=("Potenciómetro / preset",))
_add("Electromecánicos", "Relé 5 pines (Songle / G5LE)", "pkg", 5,
     pins=_pads([(1, -6.0, 6.0), (2, -6.0, -6.0), (3, 6.0, 6.0), (4, 6.0, -6.0), (5, -8.0, 0)], 2.2, 2.2, "round"),
     body=_body(19.0, 15.5), kinds=("Relé",))


def packages_for_kind(kind):
    return [d["name"] for d in CATALOG if kind in d["kinds"]]


# ------------------------------------------------------------------ geometría paramétrica

def gen_from_package(name, k, n=None, cols=None, rows=None):
    """Parámetros (en px, con k = px/mm) del encapsulado `name`. n / cols / rows: para los de tamaño variable."""
    d = BY_NAME[name]
    g = {"tpl": d["tpl"], "pkg": name, "n": d["n"] or n or 4, "cols": d["cols"] or cols or 4,
         "rows": d["rows"] or rows or 2, "pitch": d["pitch"] * k, "span": d["span"] * k,
         "order": d.get("order") or "rows",
         "pad": None, "body": None, "pins": None}
    if d["tpl"] == "header2" and g["n"] % 2:
        g["n"] += 1
    if d["pad"]:
        g["pad"] = [d["pad"][0] * k, d["pad"][1] * k, d["pad"][2]]
    if d["body"]:
        b = d["body"]
        g["body"] = {"w": [b["w"][0], b["w"][1] * k], "h": [b["h"][0], b["h"][1] * k], "shape": b["shape"]}
    if d["pins"]:
        g["pins"] = [[n_, x * k, y * k, w * k, h * k, s] for n_, x, y, w, h, s in d["pins"]]
        g["n"] = len(g["pins"])
    g["size"] = pad_size(g) or 1.6 * k
    g["k"] = k
    return g


def pad_size(g):
    """Tamaño representativo del pin (lado corto del pad)."""
    if g.get("pad"):
        return min(g["pad"][0], g["pad"][1])
    if g.get("pins"):
        return min(min(p[3], p[4]) for p in g["pins"])
    return None


def template_local(g):
    """[(número, x, y, pad)] en el marco propio del componente (centrado en 0, sin girar). pad = [w, h, forma]."""
    from .model import template_pins
    tpl = g["tpl"]
    if tpl == "pkg" and g.get("pins"):
        return [(p[0], p[1], p[2], [p[3], p[4], p[5]]) for p in g["pins"]]
    if tpl == "matrix":
        rows, cols = max(1, int(g.get("rows", 2))), max(1, int(g.get("cols", 4)))
        out = []
        by_cols = g.get("order") == "cols"
        for i in range(rows * cols):
            r, c = (i % rows, i // rows) if by_cols else (i // cols, i % cols)
            out.append((str(i + 1), (c - (cols - 1) / 2) * g["pitch"], (r - (rows - 1) / 2) * g["span"]))
        pts = out
    else:
        pts = template_pins(tpl, int(g["n"]), g["pitch"], g["span"], int(g.get("cols", 4)))
    pad = g.get("pad")
    res = []
    for num, x, y in pts:
        pd = None
        if pad:
            w, h, s = pad
            if tpl == "quad" and abs(y) > abs(x):      # lados de arriba y abajo: el pad va vertical
                w, h = h, w
            pd = [w, h, s]
        res.append((num, x, y, pd))
    return res


def body_rect(g, local):
    """(cx, cy, w, h, forma) del cuerpo en el marco propio, o None."""
    b = g.get("body")
    if not b or not local:
        return None
    xs = [p[1] for p in local]
    ys = [p[2] for p in local]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2

    def dim(rule, ext):
        mode, v = rule
        return max(0.5, ext + v) if mode == "ext" else v
    return cx, cy, dim(b["w"], max(xs) - min(xs)), dim(b["h"], max(ys) - min(ys)), b.get("shape", "rect")


def _xf(x, y, angle, mirror):
    if mirror:
        x = -x
    a = math.radians(angle)
    ca, sa = math.cos(a), math.sin(a)
    return x * ca - y * sa, x * sa + y * ca


def frame(c):
    """(ox, oy) del origen del marco propio en la placa, a partir de los pines (None si no hay plantilla)."""
    g = c.get("gen")
    if not g or not c["pins"]:
        return None
    local = {p[0]: p for p in template_local(g)}
    pairs = [(q, local[q["num"]]) for q in c["pins"] if q["num"] in local]
    if not pairs:
        return None
    ang, mir = c.get("angle", 0.0), c.get("mirror", False)
    sx = sy = 0.0
    for q, lp in pairs:
        dx, dy = _xf(lp[1], lp[2], ang, mir)
        sx += q["x"] - dx
        sy += q["y"] - dy
    return sx / len(pairs), sy / len(pairs)


def apply_gen(c, g, origin=None):
    """Regenera los pines de `c` con los parámetros `g` (conserva id, nombre y nodo de los pines por número)."""
    from .model import new_pin
    if origin is None:
        origin = frame(c)
    if origin is None:
        if c["pins"]:
            xs = [q["x"] for q in c["pins"]]
            ys = [q["y"] for q in c["pins"]]
            origin = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
        else:
            origin = (0.0, 0.0)
    old = {}
    for q in c["pins"]:                       # por número (si hay números repetidos, en orden)
        old.setdefault(q["num"], []).append(q)
    ang, mir = c.get("angle", 0.0), c.get("mirror", False)
    pins = []
    for num, x, y, pad in template_local(g):
        dx, dy = _xf(x, y, ang, mir)
        q = old[num].pop(0) if old.get(num) else new_pin(num, 0, 0)
        q["x"], q["y"] = origin[0] + dx, origin[1] + dy
        if pad and pad[2] != "none":
            q["pad"] = list(pad)
        else:
            q.pop("pad", None)
        pins.append(q)
    c["pins"] = pins
    c["gen"] = copy.deepcopy(g)
    size = g.get("size") or pad_size(g)
    if size:
        c["pin_size"] = float(size)
    return c


def scale_gen(g, f):
    """Agranda / achica todas las medidas."""
    g = copy.deepcopy(g)
    for k in ("pitch", "span", "size"):
        if g.get(k):
            g[k] *= f
    if g.get("pad"):
        g["pad"] = [g["pad"][0] * f, g["pad"][1] * f, g["pad"][2]]
    if g.get("pins"):
        g["pins"] = [[n, x * f, y * f, w * f, h * f, s] for n, x, y, w, h, s in g["pins"]]
    if g.get("body"):
        b = g["body"]
        g["body"] = {"w": [b["w"][0], b["w"][1] * f], "h": [b["h"][0], b["h"][1] * f], "shape": b["shape"]}
    if "k" in g and g["k"]:
        g["k"] *= f
    return g


def set_size(g, size):
    """Cambia el tamaño del pin (y el pad en proporción)."""
    g = copy.deepcopy(g)
    old = pad_size(g) or g.get("size") or size
    f = size / old if old else 1.0
    if g.get("pad"):
        g["pad"] = [g["pad"][0] * f, g["pad"][1] * f, g["pad"][2]]
    if g.get("pins"):
        g["pins"] = [[n, x, y, w * f, h * f, s] for n, x, y, w, h, s in g["pins"]]
    g["size"] = size
    return g


def pad_long(g):
    if g.get("pad"):
        return max(g["pad"][0], g["pad"][1])
    return None


def set_pad_long(g, v):
    g = copy.deepcopy(g)
    if g.get("pad"):
        w, h, s = g["pad"]
        if w >= h:
            g["pad"] = [v, h, s if s != "round" or abs(v - h) < 1e-6 else "oval"]
        else:
            g["pad"] = [w, v, s if s != "round" or abs(v - w) < 1e-6 else "oval"]
    return g


def body_size(g):
    """(ancho, alto) del cuerpo en px, o None."""
    br = body_rect(g, template_local(g)) if g.get("body") else None
    return (br[2], br[3]) if br else None


def scale_body(g, f):
    """Agranda / achica sólo el cuerpo (los pads y el paso quedan como están)."""
    g = copy.deepcopy(g)
    b = g.get("body")
    local = template_local(g)
    if not b or not local:
        return g
    xs = [p[1] for p in local]
    ys = [p[2] for p in local]
    ext = {"w": max(xs) - min(xs), "h": max(ys) - min(ys)}
    nb = dict(b)
    for ax in ("w", "h"):
        mode, v = b[ax]
        cur = max(0.5, ext[ax] + v) if mode == "ext" else v
        new = max(0.5, cur * f)
        nb[ax] = [mode, new - ext[ax] if mode == "ext" else new]
    g["body"] = nb
    return g


def set_body_w(g, w):
    sz = body_size(g)
    return scale_body(g, w / sz[0]) if sz and sz[0] > 0 else g


def synth_gen(c):
    """Parámetros para un componente que no se creó desde una plantilla (pines libres, proyectos viejos):
    sus pines tal como están, para poder agrandarlo, achicarlo o cambiar el tamaño de los pines."""
    xs = [q["x"] for q in c["pins"]] or [0]
    ys = [q["y"] for q in c["pins"]] or [0]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    a = math.radians(-c.get("angle", 0.0))
    ca, sa = math.cos(a), math.sin(a)
    s = c.get("pin_size", 14.0)
    pins = []
    for q in c["pins"]:
        dx, dy = q["x"] - cx, q["y"] - cy
        lx, ly = dx * ca - dy * sa, dx * sa + dy * ca
        if c.get("mirror"):
            lx = -lx
        pad = q.get("pad") or [s, s, "none"]
        pins.append([q["num"], lx, ly, pad[0], pad[1], pad[2]])
    return {"tpl": "pkg", "pkg": "", "n": len(pins), "cols": 4, "rows": 2, "order": "rows", "pitch": 0.0,
            "span": 0.0, "size": s, "pad": None, "body": None, "pins": pins}, (cx, cy)
