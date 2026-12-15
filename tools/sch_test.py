"""Prueba del esquemático sin interfaz: ubicar, alimentar, cablear, exportar a KiCad y comparar con kicad-cli."""
import json
import os
import re
import subprocess
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from revpcb import kicad as K  # noqa: E402
from revpcb import model as M  # noqa: E402
from revpcb import schematic as S  # noqa: E402

OUT = sys.argv[1]
from kicad_cli import CLI, cmd  # noqa: E402  (None si KiCad no está instalado)
src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ejemplo", "ejemplo_doble_faz.rpcb")
with zipfile.ZipFile(src) as z:
    p = M.normalize(json.loads(z.read("project.json")))
K.LIBS.configure()
R = S.Resolver()
for c in M.sorted_components(p):
    sym, warn = R.get(c)
    miss, unused = S.comp_status(c, sym)
    print(f"{c['ref']:4} {len(c['pins'])}p → {sym.lib_id:32} unidades={sym.units} faltan={[s.num for s in miss]}"
          f" sobran={[q['num'] for q in unused]} {warn}")
n = S.auto_place(p, R)
a = S.analyze(p, R)
print("ubicados:", n, "| conexiones pendientes:", a.pending, "| errores:", len(a.errors))
n = S.auto_power(p, R)
a = S.analyze(p, R)
print("alimentaciones puestas:", n, "| pendientes:", a.pending, "| errores:", len(a.errors))
# cablear lo que falta (en L) como lo haría el usuario
nw = nl = 0
for net, pa, pb in a.rats:
    ok = False
    for route in ([[pa.x, pa.y, pb.x, pa.y], [pb.x, pa.y, pb.x, pb.y]], [[pa.x, pa.y, pa.x, pb.y], [pa.x, pb.y, pb.x, pb.y]]):
        trial = json.loads(json.dumps(p))
        trial["schematic"]["wires"] += route
        S.clean(trial, R)
        if not S.analyze(trial, R).errors:
            p, ok = trial, True
            nw += 1
            break
    if not ok:
        aa = S.analyze(p, R)
        for pr in aa.pins:
            if pr.key in (pa.key, pb.key):
                S.add_label_at_pin(p, pr)
        S.clean(p, R)
        nl += 1
print("cableadas:", nw, "| con etiquetas:", nl)
a = S.analyze(p, R)
print("después de cablear: pendientes", a.pending, "| errores", len(a.errors), [e[0] for e in a.errors][:3])
# un cable mal puesto: tiene que aparecer como error
bad = M.uid()
pins = [pr for pr in a.pins if pr.net]
x = next(pr for pr in pins if pr.net == "VCC")
y = next(pr for pr in pins if pr.net not in ("VCC",) and not S.power_symbol(pr.net))
p2 = json.loads(json.dumps(p))
p2["schematic"]["wires"].append([x.x, x.y, y.x, y.y])
S.clean(p2, R)
print("cable equivocado detectado:", len(S.analyze(p2, R).errors) > 0)

d = os.path.join(OUT, "kicad_proj")
os.makedirs(d, exist_ok=True)
for old in os.listdir(d):
    os.remove(os.path.join(d, old))
f = os.path.join(d, "prueba_sch.kicad_sch")
files = S.export_kicad_files(p, R, f, "Prueba")
print("exportado:", [os.path.basename(x) for x in files])
if CLI is None:
    print("kicad-cli no encontrado: se saltea la comparación con KiCad (definí KICAD_CLI para usarla)")
    sys.exit(0)
net = os.path.join(OUT, "prueba_sch.net")
r = subprocess.run(cmd(CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", net, f),
                   capture_output=True, text=True)
print("kicad-cli netlist:", r.returncode, r.stderr.strip()[:300])
if r.returncode == 0:
    t = open(net, encoding="utf-8").read()
    kic = []
    for nt in K.findall(K.find(K.parse(t), "nets"), "net"):
        nodes = [(str(K.find(nd, "ref")[1]), str(K.find(nd, "pin")[1])) for nd in K.findall(nt, "node")]
        nodes = [(rf, pn) for rf, pn in nodes if not rf.startswith("#")]
        if len(nodes) > 1:
            kic.append(frozenset(nodes))
    # lo esperado: pines de la placa traducidos a números de pin del símbolo
    exp = {}
    for c in p["components"]:
        sym = R(c)
        pm = S.pin_map(c, sym)
        for snum, bp in pm.items():
            if bp and bp["net"]:
                exp.setdefault(bp["net"], set()).add((c["ref"], snum))
    exp = {frozenset(v) for v in exp.values() if len(v) > 1}
    print("nodos KiCad:", len(kic), "| esperados:", len(exp), "| iguales:", set(kic) == exp)
    if set(kic) != exp:
        print("  solo KiCad:", [sorted(x) for x in set(kic) - exp][:4])
        print("  solo esperados:", [sorted(x) for x in exp - set(kic)][:4])
r = subprocess.run(cmd(CLI, "sch", "erc", "-o", os.path.join(OUT, "erc.rpt"), f), capture_output=True, text=True)
print("ERC:", r.returncode, (r.stdout + r.stderr).strip()[-300:])
