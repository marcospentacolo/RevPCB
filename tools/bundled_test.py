"""Simula una PC sin KiCad: solo las bibliotecas incluidas en RevPCB."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from revpcb import kicad as K  # noqa: E402
from revpcb import model as M  # noqa: E402

K.detect_kicad_dirs = lambda: []
K.LIBS.configure([])
print(K.LIBS.describe())
ok, miss = 0, []
for k in M.KINDS:
    sid = M.kind_symbol(k[4], k[3])
    if not sid:
        continue
    if K.LIBS.has(sid):
        ok += 1
    else:
        miss.append(f"{k[0]} → {sid}")
print("tipos con símbolo disponible:", ok, "| faltan:", miss or "ninguno")
print("buscar 'pic16f877a':", [r[0] for r in K.LIBS.search("pic16f877a")][:3])
