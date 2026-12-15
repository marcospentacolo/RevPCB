"""Empaqueta en revpcb/kicad_symbols.zip las bibliotecas de símbolos más usadas de una instalación de KiCad."""
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from revpcb.kicad import BUNDLED, detect_kicad_dirs  # noqa: E402

src = sys.argv[1] if len(sys.argv) > 1 else (detect_kicad_dirs() or [""])[0]
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "revpcb", "kicad_symbols.zip")
NOTE = """Bibliotecas de símbolos de KiCad (https://gitlab.com/kicad/libraries/kicad-symbols)
Copyright (c) KiCad Library Team y colaboradores.
Licencia: Creative Commons CC-BY-SA 4.0 con la excepción de KiCad: los símbolos pueden usarse
libremente en diseños propios sin que el diseño quede bajo esa licencia.
Texto completo: https://www.kicad.org/libraries/license/
"""
n = 0
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for name in BUNDLED:
        p = os.path.join(src, name + ".kicad_sym")
        if os.path.exists(p):
            z.write(p, name + ".kicad_sym")
            n += 1
        else:
            print("no está:", name)
    z.writestr("LICENCIA_KICAD.txt", NOTE)
print(f"{n} bibliotecas desde {src} → {out} ({os.path.getsize(out) / 1e6:.1f} MB)")
