# RevPCB

**Ingeniería inversa y relevamiento de placas de circuito impreso.** A partir de fotos de una placa
(simple o doble faz) marcás los componentes y a qué nodo va cada pin; RevPCB arma la netlist y te ayuda a
dibujar el esquemático con símbolos de KiCad, verificando contra la placa que no falte ni sobre ninguna
conexión. Todo se exporta a KiCad.

Funciona en **Windows, Linux y macOS** (Python + Qt 6). Interfaz en español.

![Esquemático reconstruido a partir de las fotos de la placa](docs/img/4_esquematico.jpg)

<sub>El esquemático del ejemplo armado con RevPCB, verificado contra la placa y listo para abrir en KiCad.</sub>

---

## Qué hace

| Etapa | |
|---|---|
| **1 · Imágenes** | Carga la foto de cada cara, la endereza (detección automática del borde, 4 esquinas a mano o recorte), y la mejora: brillo, contraste, gamma, saturación, temperatura, nitidez, contraste local, filtros de ruido, canales, umbral adaptativo. **Alinea las dos caras** marcando 3 o más puntos iguales en cada una (3 puntos: posición, tamaño y giro; 4 o más: también perspectiva). Superposición con transparencia regulable. |
| **2 · Componentes y nodos** | 76 tipos de componentes y unos **180 encapsulados genéricos con sus pads y cuerpo** (chips 0201–2512, MELF, SOD, SMA/B/C, tántalos, electrolíticos, axiales, TO-92/220/247, SOT-23/89/223, DPAK, DIP, SOIC, TSSOP, QFP hasta 256 pines, QFN, PLCC, BGA, tiras, **matrices de conectores N × M** (con paso X / Y, pads y forma ajustables), vías, JST, borneras…) o pines libres. **«+ Componente»** abre una ventana aparte que recuerda lo último usado, y las medidas quedan en una ventanita flotante sobre la foto; la **rueda ajusta a ojo** el paso, la separación o el tamaño de los pines sobre la foto, también en componentes ya puestos. **Calibración de la escala con un encapsulado estándar** (calzando pads y cuerpo) (o midiendo dos puntos). Selección múltiple, recuadro, mover en grupo, copiar y pegar. TH / SMD superior / SMD inferior. Asignás nodos haciendo clic en los pines. Vistas: una cara, lado a lado, transparencia con miniaturas. Puntos de quiebre en las conexiones y **capas** para ver u ocultar cada cosa. |
| **3 · Netlist** | Avisos (pines sin nodo, nodos de una sola conexión…) y exportación a KiCad, Protel, SPICE, CSV, texto y JSON, más la lista de materiales. |
| **4 · Esquemático** | Cada componente con su símbolo de KiCad (o un bloque genérico de N patitas). Las **líneas violetas** muestran lo que falta unir según la placa; los errores (nodos distintos unidos) se marcan en rojo. Cables, etiquetas, alimentaciones automáticas, asignación de pines símbolo ↔ placa (ej. orden E-B-C de un transistor). Manejo como KiCad: zoom en el mouse, selección con Shift/Ctrl o recuadro, mover, girar, espejar, copiar y pegar. Exporta un proyecto de **KiCad** (`.kicad_sch`), PDF, PNG y SVG. |

<table><tr>
<td><img src="docs/img/2_componentes.jpg" alt="Componentes y nodos, lado a lado"><br><sub><b>2 · Componentes y nodos</b>: las dos caras lado a lado, con cada pin en su nodo.</sub></td>
<td><img src="docs/img/2b_capas.jpg" alt="Transparencia y capas"><br><sub><b>Transparencia y capas</b>: las dos caras mezcladas, con la lista de capas para ver u ocultar cada cosa.</sub></td>
</tr><tr>
<td><img src="docs/img/1_imagenes.jpg" alt="Etapa 1"><br><sub><b>1 · Imágenes</b>: encuadre y ajustes de color, nitidez y ruido.</sub></td>
<td><img src="docs/img/3_netlist.jpg" alt="Etapa 3"><br><sub><b>3 · Netlist</b>: nodos, revisión y exportación a KiCad y otros formatos.</sub></td>
</tr></table>

Las capturas son del ejemplo [`ejemplo/FrontPanel_ejemplo.rpcb`](ejemplo/) (un panel frontal con 3 LEDs, un pulsador
y un conector), que incluye también el esquemático exportado a KiCad (`FrontPanel_ejemplo.kicad_pro`).
Hay otro ejemplo más en `ejemplo/ejemplo_doble_faz.rpcb`, con sus dos fotos.

### Alinear las dos caras: una placa T-CON de TV

Con fotos sacadas a mano, cada cara queda con distinto tamaño, giro y perspectiva. Marcando **los mismos puntos en
las dos caras** (agujeros, pads pasantes, esquinas) RevPCB corrige la cara inferior para que calce exactamente sobre
la superior: con 3 puntos ajusta posición, tamaño y giro; con 4 o más, también la perspectiva.

<img src="docs/img/5_placaT_alinear.jpg" alt="Puntos de alineación en las dos caras de la placa T">

Superponiendo las dos caras al 50 % se ve la diferencia:

<p align="center"><img src="docs/img/5d_placaT_antes_despues.jpg" width="780" alt="Antes y después de alinear"></p>

Es el ejemplo [`ejemplo/PlacaT_ejemploAlin.rpcb`](ejemplo/): una placa larga y densa, alineada con 6 pares de
puntos y un error de medio píxel. Abrilo y mirá «Alinear» y «Superponer» (moviendo la «Mezcla»).

---

## Descargar el programa ya compilado

En la página del repositorio → **Releases** están los ejecutables de cada versión:

| Sistema | Archivo | Cómo abrirlo |
|---|---|---|
| Windows 10/11 (64 bits) | `RevPCB-x.y.z-windows-x86_64.zip` | Descomprimir y abrir `RevPCB.exe`. Si SmartScreen avisa: «Más información» → «Ejecutar de todas formas». |
| Linux x86_64 | `RevPCB-x.y.z-linux-x86_64.tar.gz` | `tar xzf RevPCB-*.tar.gz && ./RevPCB` (si falta alguna biblioteca de Qt, ver [Linux](#linux)). |
| macOS (Apple Silicon / Intel) | `RevPCB-x.y.z-macos-arm64.zip` / `-x86_64.zip` | Descomprimir y mover `RevPCB.app` a Aplicaciones. No está firmada por Apple: la primera vez macOS la bloquea. Abrila una vez, andá a *Ajustes del Sistema → Privacidad y seguridad* y tocá «Abrir igualmente» (en macOS 14 o anterior alcanza con clic derecho → «Abrir»). O en la Terminal: `xattr -dr com.apple.quarantine /Applications/RevPCB.app`. |

> El ejecutable de un solo archivo tarda unos segundos en abrir la primera vez (se descomprime solo).

---

## Compilar desde el código

### Requisitos
- **Python 3.10 o más nuevo** (probado con 3.12) — <https://www.python.org/downloads/>
- **Git** para bajar el código (o el botón «Code → Download ZIP» de GitHub)
- Opcional: **KiCad 7 o más nuevo**. RevPCB trae 35 bibliotecas de símbolos incluidas; si KiCad está
  instalado usa además todas las suyas (≈ 23 000 símbolos), y las pruebas comparan la exportación con
  `kicad-cli`.

```bash
git clone https://github.com/<tu-usuario>/revpcb.git
cd revpcb
```

### Linux

```bash
make deps-linux      # bibliotecas del sistema que necesita Qt (apt, dnf o pacman; pide sudo)
make run             # crea .venv, instala dependencias y abre RevPCB
make test            # pruebas (sin pantalla usa Qt «offscreen» automáticamente)
make build           # → dist/RevPCB   (un solo ejecutable)
make install         # copia a ~/.local/bin/revpcb y lo agrega al menú de aplicaciones (.rpcb se abre con RevPCB)
```

`make install PREFIX=/usr/local` (con `sudo`) lo instala para todos los usuarios; `make uninstall` lo quita.

Si al abrir aparece *«Could not load the Qt platform plugin "xcb"»*, faltan bibliotecas del sistema:
`make deps-linux`, o a mano en Debian/Ubuntu `sudo apt install libxcb-cursor0 libxkbcommon-x11-0 libegl1`.
En Wayland funciona directamente; si hubiera problemas probá `QT_QPA_PLATFORM=xcb ./RevPCB`.

### macOS

```bash
xcode-select --install   # si todavía no tenés las herramientas de línea de comandos (trae make)
make run
make build               # → dist/RevPCB.app
```

### Windows

Con PowerShell (no hace falta `make`):

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1 run     # abre RevPCB
powershell -ExecutionPolicy Bypass -File build.ps1 test    # pruebas
powershell -ExecutionPolicy Bypass -File build.ps1 build   # → dist\RevPCB.exe
powershell -ExecutionPolicy Bypass -File build.ps1 dist    # → dist\RevPCB-x.y.z-windows.zip
```

Si tenés GNU make (Git Bash, MSYS2 o `choco install make`), también funcionan los `make …` de arriba.

### A mano (cualquier sistema)

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate      Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python rev_pcb.py                              # o: python -m revpcb  [proyecto.rpcb]
python tools/run_tests.py                      # pruebas
pyinstaller --noconfirm --clean RevPCB.spec    # ejecutable en dist/
```

También se puede instalar como paquete: `pip install .` y abrirlo con el comando `revpcb`.

### Todas las tareas de `make`

| Tarea | |
|---|---|
| `make venv` | Crea `.venv` e instala las dependencias |
| `make run` | Abre RevPCB desde el código |
| `make test` | Pruebas automáticas (interfaz, esquemático, alineación, capas; comparación con KiCad si está) |
| `make test-full` | Además lee todas las bibliotecas de la instalación de KiCad |
| `make build` | Compila el ejecutable con PyInstaller |
| `make dist` | `build` + archivo `.zip` / `.tar.gz` para publicar |
| `make install` / `uninstall` | (Linux) instala o quita del usuario |
| `make deps-linux` | (Linux) bibliotecas del sistema para Qt |
| `make icons` | Regenera `revpcb.png` y `revpcb.icns` desde `revpcb.ico` |
| `make clean` / `distclean` | Borra lo compilado (y `.venv`) |

---

## Compilación automática en GitHub

El flujo [`.github/workflows/build.yml`](.github/workflows/build.yml) corre las pruebas, compila y
**abre el ejecutable compilado con los ejemplos** para comprobar que arranca:

- en cada `push`: **Linux y Windows**;
- al publicar una versión (etiqueta `v…`) o a mano desde *Actions → Compilar → Run workflow*: además
  **macOS Apple Silicon y macOS Intel** (las Mac de GitHub suelen estar ocupadas, por eso no van en cada `push`).

Los ejecutables quedan en la pestaña **Actions** (sección *Artifacts* de cada ejecución). Si una Mac falla porque
GitHub no consiguió máquina («The job was not acquired by Runner»), alcanza con *Re-run failed jobs*.

Para publicar una versión con descargas en **Releases**:

```bash
# cambiar __version__ en revpcb/__init__.py, hacer commit, y:
git tag v1.1.0
git push origin v1.1.0
```

---

## Estructura

```
rev_pcb.py              punto de entrada
revpcb/
  app.py                ventana principal, abrir/guardar, deshacer, procesamiento en segundo plano
  imaging.py            OpenCV: perspectiva, filtros, alineación de caras
  images_tab.py         etapa 1
  board_tab.py          etapa 2 (componentes, pines, nodos, capas)
  model.py              datos del proyecto, tipos de componentes, nodos
  netlist_tab.py        etapa 3 y exportadores de netlist
  kicad.py              lectura de bibliotecas .kicad_sym, índice y búsqueda de símbolos
  schematic.py          conectividad (reglas de KiCad), ubicación automática, exportar .kicad_sch
  sch_tab.py            etapa 4 (editor de esquemático)
  sch_dialogs.py        buscador de símbolos y asignación de pines
  sch_draw.py           dibujo de símbolos
  kicad_symbols.zip     35 bibliotecas de KiCad incluidas (ver THIRD_PARTY_NOTICES.md)
tools/                  pruebas automáticas y utilidades (run_tests.py, pack_kicad.py…)
packaging/linux/        acceso para el menú y tipo de archivo .rpcb
ejemplo/                proyectos de ejemplo (FrontPanel con su esquemático de KiCad)
RevPCB.spec             receta de PyInstaller (Windows / Linux / macOS)
Makefile, build.ps1     tareas de compilación
```

El archivo `.rpcb` es un ZIP con `project.json` y las fotos originales.

---

## Licencia

El código de RevPCB está bajo licencia [MIT](LICENSE). Las bibliotecas de símbolos de KiCad incluidas
están bajo CC-BY-SA 4.0 con excepción para diseños (los esquemáticos que hagas son tuyos): ver
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
