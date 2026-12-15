# Componentes de terceros

## Bibliotecas de símbolos de KiCad — `revpcb/kicad_symbols.zip`

RevPCB incluye 35 bibliotecas de símbolos oficiales de KiCad (`.kicad_sym`) para que el editor de
esquemáticos funcione aunque KiCad no esté instalado. Si KiCad está instalado, se usan además todas sus
bibliotecas.

- Origen: <https://gitlab.com/kicad/libraries/kicad-symbols>
- Licencia: **Creative Commons CC-BY-SA 4.0** con la siguiente excepción:

  > To the extent that the creation of electronic designs that use 'Licensed Material' can be considered to
  > be 'Adapted Material', then the copyright holder waives article 3 of the license with respect to these
  > designs and any generated files which use data provided as part of the 'Licensed Material'.

  Es decir: los esquemáticos que hagas con estos símbolos son tuyos y no quedan alcanzados por CC-BY-SA.
  Redistribuir las bibliotecas en sí (como hace este repositorio) sí requiere mantener esta atribución
  y la misma licencia. Texto completo: <https://www.kicad.org/libraries/license/>

El archivo se regenera desde una instalación de KiCad con `tools/pack_kicad.py`.

## Bibliotecas que se descargan al instalar (no están en el repositorio)

| Biblioteca | Licencia |
|---|---|
| [Qt 6](https://www.qt.io/) / [PySide6](https://doc.qt.io/qtforpython/) | LGPL v3 |
| [OpenCV](https://opencv.org/) (`opencv-python-headless`) | Apache 2.0 |
| [NumPy](https://numpy.org/) | BSD 3-Clause |
| [PyInstaller](https://pyinstaller.org/) (solo para compilar) | GPL 2 con excepción para los ejecutables generados |

Los ejecutables compilados incluyen Qt/PySide6 (LGPL v3) enlazado dinámicamente: quien los reciba puede
reemplazar esas bibliotecas por otras versiones.
