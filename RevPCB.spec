# -*- mode: python ; coding: utf-8 -*-
# Receta de PyInstaller para Windows, Linux y macOS:   pyinstaller --noconfirm RevPCB.spec
#   Windows → dist/RevPCB.exe          (un solo archivo)
#   Linux   → dist/RevPCB              (un solo archivo ejecutable)
#   macOS   → dist/RevPCB.app          (aplicación; es una carpeta, como pide macOS)
import os
import sys

ROOT = os.path.abspath(SPECPATH)
PKG = os.path.join(ROOT, "revpcb")
WIN, MAC = sys.platform == "win32", sys.platform == "darwin"

datas = [(os.path.join(PKG, f), "revpcb")
         for f in ("revpcb.ico", "revpcb.png", "revpcb.icns", "kicad_symbols.zip")
         if os.path.exists(os.path.join(PKG, f))]
icon = os.path.join(PKG, "revpcb.icns" if MAC else "revpcb.ico")
excludes = ["tkinter", "PIL", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml",
            "PySide6.QtQuick", "PySide6.QtMultimedia", "PySide6.Qt3DCore", "PySide6.QtPdf", "PySide6.QtCharts",
            "PySide6.QtDataVisualization", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtSql"]

with open(os.path.join(PKG, "__init__.py"), encoding="utf-8") as f:
    VERSION = f.read().split('"')[1]

a = Analysis(
    [os.path.join(ROOT, "rev_pcb.py")],
    pathex=[ROOT],
    datas=datas,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

if MAC:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="RevPCB", console=False, icon=icon,
              argv_emulation=True)
    coll = COLLECT(exe, a.binaries, a.datas, name="RevPCB")
    app = BUNDLE(
        coll,
        name="RevPCB.app",
        icon=icon,
        bundle_identifier="ar.revpcb.RevPCB",
        version=VERSION,
        info_plist={
            "CFBundleShortVersionString": VERSION,
            "NSHighResolutionCapable": True,
            "CFBundleDocumentTypes": [{
                "CFBundleTypeName": "Relevamiento RevPCB",
                "CFBundleTypeExtensions": ["rpcb"],
                "CFBundleTypeRole": "Editor",
            }],
        },
    )
else:
    exe = EXE(
        pyz, a.scripts, a.binaries, a.datas, [],
        name="RevPCB",
        console=False,
        icon=icon if WIN else None,
        upx=False,
        strip=False,
    )
