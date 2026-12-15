"""¿Qué une KiCad? Casos: cable que termina en medio de otro, cable que pasa por la punta de un pin,
cable que pasa por el extremo de otro cable, cables que se cruzan."""
import os
import subprocess
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from revpcb import kicad as K  # noqa: E402

from kicad_cli import CLI, cmd  # noqa: E402  (None si KiCad no está instalado)
OUT = sys.argv[1]
if CLI is None:
    print("kicad-cli no encontrado: esta prueba necesita KiCad instalado")
    sys.exit(0)
K.LIBS.configure()
R = K.LIBS.symbol("Device:R")
Q = K.Q


def u():
    return Q(str(uuid.uuid4()))


root = str(uuid.uuid4())


def res(ref, x, y, rot=90):
    # R girada 90°: pin 1 a la izquierda (x-3.81), pin 2 a la derecha (x+3.81)
    return ["symbol", ["lib_id", Q("Device:R")], ["at", x, y, rot], ["unit", 1], ["exclude_from_sim", "no"],
            ["in_bom", "yes"], ["on_board", "yes"], ["dnp", "no"], ["uuid", u()],
            ["property", Q("Reference"), Q(ref), ["at", x, y - 3, 0], ["effects", ["font", ["size", 1.27, 1.27]]]],
            ["property", Q("Value"), Q("R"), ["at", x, y + 3, 0], ["effects", ["font", ["size", 1.27, 1.27]]]],
            ["pin", Q("1"), ["uuid", u()]], ["pin", Q("2"), ["uuid", u()]],
            ["instances", ["project", Q("t"), ["path", Q("/" + root), ["reference", Q(ref)], ["unit", 1]]]]]


def wire(x1, y1, x2, y2):
    return ["wire", ["pts", ["xy", x1, y1], ["xy", x2, y2]], ["stroke", ["width", 0], ["type", "default"]],
            ["uuid", u()]]


lib = list(R.node)
lib[1] = Q("Device:R")
body = [
    # caso A: cable vertical que TERMINA en medio de uno horizontal (T sin punto de unión)
    res("RA1", 20, 20), res("RA2", 60, 20), wire(23.81, 20, 56.19, 20),
    res("RA3", 40, 40, 0), wire(40, 36.19, 40, 20),            # R vertical: pin 1 arriba (y-3.81)
    # caso B: cable que PASA por la punta de un pin (sin terminar ahí)
    res("RB1", 20, 70), res("RB2", 60, 70), wire(23.81, 70, 56.19, 70),
    res("RB3", 40, 73.81, 0),                                   # pin 1 de RB3 en (40, 70), sobre el cable
    # caso C: cables que se CRUZAN (ninguno termina en el otro)
    res("RC1", 20, 110), res("RC2", 60, 110), wire(23.81, 110, 56.19, 110),
    res("RC3", 40, 95, 0), res("RC4", 40, 125, 0), wire(40, 98.81, 40, 121.19),
    # caso D: cable que pasa por el EXTREMO de otro cable
    res("RD1", 20, 150), res("RD2", 60, 150), wire(23.81, 150, 56.19, 150),
    res("RD3", 40, 170, 0), wire(40, 166.19, 40, 160), wire(40, 160, 45, 150 - 0),
    # caso E: T con punto de unión (junction) en el medio del cable horizontal
    res("RE1", 20, 200), res("RE2", 60, 200), wire(23.81, 200, 56.19, 200),
    res("RE3", 40, 220, 0), wire(40, 216.19, 40, 200),
    ["junction", ["at", 40, 200], ["diameter", 0], ["color", 0, 0, 0, 0], ["uuid", u()]],
]
doc = ["kicad_sch", ["version", "20250114"], ["generator", Q("eeschema")], ["generator_version", Q("9.0")],
       ["uuid", Q(root)], ["paper", Q("A3")], ["lib_symbols", lib]] + body + \
      [["sheet_instances", ["path", Q("/"), ["page", Q("1")]]], ["embedded_fonts", "no"]]
f = os.path.join(OUT, "conn_test.kicad_sch")
open(f, "w", encoding="utf-8").write(K.dump(doc))
net = os.path.join(OUT, "conn_test.net")
r = subprocess.run(cmd(CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", net, f), capture_output=True,
                   text=True)
print("cli", r.returncode, r.stderr[:200])
t = K.parse(open(net, encoding="utf-8").read())
for nt in K.findall(K.find(t, "nets"), "net"):
    nodes = sorted(f"{K.find(n, 'ref')[1]}-{K.find(n, 'pin')[1]}" for n in K.findall(nt, "node"))
    if len(nodes) > 1:
        print(" ", K.find(nt, "name")[1], nodes)
