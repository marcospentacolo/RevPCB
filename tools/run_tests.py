"""Corre todas las pruebas y termina con código ≠ 0 si alguna falla.

    python tools/run_tests.py [carpeta_de_salida] [--rapido]

Las pruebas de interfaz abren ventanas de verdad; en Linux sin pantalla (CI) usá QT_QPA_PLATFORM=offscreen.
Las comparaciones con KiCad se saltean solas si kicad-cli no está instalado (o definí KICAD_CLI).
"""
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = [
    # (archivo, necesita interfaz)
    ("bundled_test.py", False),
    ("sch_test.py", False),
    ("kicad_conn_test.py", False),
    ("ui_test.py", True),
    ("ui_test2.py", True),
    ("ui_test3.py", True),
    ("ui_test4.py", True),
    ("ui_test5.py", True),
    ("ui_test6.py", True),
    ("ui_test7.py", True),
    ("ui_test8.py", True),
]
SLOW = ["kicad_test.py"]       # lee las 229 bibliotecas de una instalación de KiCad (si la hay)

BAD = [
    (re.compile(r"Traceback \(most recent call last\)"), "excepción"),
    (re.compile(r"^FALLA", re.M), "verificación fallida"),
    (re.compile(r"iguales: False"), "la netlist de KiCad no coincide"),
    (re.compile(r"excepciones: (?!ninguna)"), "excepciones en la interfaz"),
    (re.compile(r"cable equivocado detectado: False"), "no detectó un cable equivocado"),
    (re.compile(r"^\[ERROR\]", re.M), "la aplicación mostró un error"),
]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = args[0] if args else tempfile.mkdtemp(prefix="revpcb_tests_")
    os.makedirs(out, exist_ok=True)
    tests = TESTS + ([(t, False) for t in SLOW] if "--completo" in sys.argv else [])
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    failed = []
    print(f"Salida de las pruebas en: {out}\n")
    for name, gui in tests:
        t0 = time.time()
        log = os.path.join(out, name.replace(".py", ".log"))
        try:
            r = subprocess.run([sys.executable, "-u", "-X", "faulthandler", os.path.join(HERE, name), out],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                               timeout=300)
            text, code = r.stdout + r.stderr, r.returncode
        except subprocess.TimeoutExpired as e:
            text, code = str(e.stdout or "") + "\nTIEMPO AGOTADO", -1
        open(log, "w", encoding="utf-8").write(text)
        why = [msg for rx, msg in BAD if rx.search(text)]
        if code != 0:
            why.insert(0, f"código {code}")
        m = re.findall(r"RESULTADO: (\d+) / (\d+)", text)
        extra = f" ({m[-1][0]}/{m[-1][1]})" if m else ""
        print(f"{'OK   ' if not why else 'FALLA'} {name:22}{time.time() - t0:6.1f} s{extra}"
              + (f"  ← {', '.join(why)} · ver {log}" if why else ""))
        if why:
            failed.append(name)
            tail = "\n".join(text.strip().splitlines()[-15:])
            print("      " + tail.replace("\n", "\n      "))
    print(f"\n{len(tests) - len(failed)} de {len(tests)} pruebas bien.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
