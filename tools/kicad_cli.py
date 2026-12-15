"""Ubica kicad-cli (para las pruebas que comparan con KiCad). Devuelve None si KiCad no está instalado.

Orden: variable KICAD_CLI, el PATH y las rutas típicas de Windows, Linux (Flatpak) y macOS.
"""
import glob
import os
import shutil


def find_cli():
    env = os.environ.get("KICAD_CLI")
    if env and env.lower() == "none":       # para probar como en una máquina sin KiCad
        return None
    if env and os.path.isfile(env):
        return env
    p = shutil.which("kicad-cli")
    if p:
        return p
    pats = ["/usr/bin/kicad-cli", "/usr/local/bin/kicad-cli",
            "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"]
    if os.name == "nt":       # glob no acepta comodines en la letra de unidad: se recorren las unidades
        for drive in (f"{c}:\\" for c in "CDEFGHIJ" if os.path.exists(f"{c}:\\")):
            pats += [drive + r"Program Files\KiCad\*\bin\kicad-cli.exe", drive + r"*\KiCad*\bin\kicad-cli.exe",
                     drive + r"*\*\KiCad*\bin\kicad-cli.exe"]
    hits = {h for pat in pats for h in glob.glob(pat)}
    if hits:
        return max(hits, key=os.path.getmtime)      # si hay varias versiones instaladas, la más nueva
    if shutil.which("flatpak"):
        return "flatpak-kicad"    # se usa con: flatpak run --command=kicad-cli org.kicad.KiCad
    return None


def cmd(cli, *args):
    """Lista para subprocess.run([...])."""
    if cli == "flatpak-kicad":
        return ["flatpak", "run", "--command=kicad-cli", "org.kicad.KiCad", *args]
    return [cli, *args]


CLI = find_cli()
