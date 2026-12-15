"""Lee todos los símbolos de las bibliotecas incluidas y verifica los símbolos que usa cada tipo de componente."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from revpcb import kicad as K  # noqa: E402
from revpcb import model as M  # noqa: E402

L = K.LIBS
L.configure()
print(L.describe())
t = time.time()
bad, total = [], 0
for name in K.BUNDLED:
    if name not in L.libs:
        print("falta biblioteca:", name)
        continue
    for sname in L._offs(name):
        total += 1
        try:
            s = L.symbol(f"{name}:{sname}")
            if s is None:
                bad.append(f"{name}:{sname} (None)")
            else:
                s.bbox(1)
        except Exception as e:  # noqa
            bad.append(f"{name}:{sname} {e!r}")
print(f"símbolos leídos: {total} en {time.time() - t:.1f} s · con error: {len(bad)}", bad[:5])
t = time.time()
idx = L.index()
print(f"índice: {len(idx)} símbolos en {time.time() - t:.1f} s")
t = time.time()
idx = (L.__setattr__("_index", None), L.index())[1]
print(f"índice (caché): {time.time() - t:.2f} s")
print("buscar 'lm358':", [r[0] for r in L.search("lm358")[:5]])
print("buscar 'pic16f877':", [r[0] for r in L.search("pic16f877")[:5]])
miss = []
for k in M.KINDS:
    sid = k[4].replace("{n}", f"{k[3]:02d}")
    if sid and not L.has(sid):
        miss.append(f"{k[0]} → {sid}")
print("tipos con símbolo inexistente:", miss or "ninguno")
for sid in ("Device:R", "Device:Q_NPN", "Amplifier_Operational:LM358", "power:GND", "Timer:NE555P",
            "Connector_Generic:Conn_01x04"):
    s = L.symbol(sid)
    print(sid, "unidades", s.units, "pines", [(p.num, p.name, p.unit) for p in s.all_pins()][:9], "bbox", s.bbox(1))
g = K.generic_symbol("U9", [("1", "VDD"), ("2", "OSC1"), ("3", ""), ("4", "GND"), ("5", "RB0")])
print("genérico:", [(p.num, p.name, p.x, p.y, p.dx) for p in g.all_pins()], g.bbox(1))
print("dump ok:", K.parse(K.dump(g.node))[1] == g.node[1])
