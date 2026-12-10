# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for 桌角小猫 (Desk Cat) standalone Windows build.

Excludes heavy scientific/Anaconda packages not used at runtime so the
resulting dist/桌角小猫/ folder stays lean and launches instantaneously.
"""

from pathlib import Path

ROOT = Path(SPECPATH)
ICON_PATH = ROOT / "assets" / "app_icon.ico"

EXCLUDES = [
    "numpy",
    "scipy",
    "pandas",
    "matplotlib",
    "PIL",
    "Pillow",
    "tkinter",
    "IPython",
    "jupyter",
    "notebook",
    "torch",
    "tensorflow",
    "cv2",
    "sklearn",
    "pytest",
    "unittest",
    "pydoc",
    "xmlrpc",
    "PyQt5.QtWebEngine",
    "PyQt5.QtWebEngineWidgets",
    "PyQt5.QtQml",
    "PyQt5.QtQuick",
    "PyQt5.QtSql",
    "PyQt5.QtMultimedia",
    "PyQt5.QtNetwork",
    "PyQt5.QtBluetooth",
    "PyQt5.QtPositioning",
    "PyQt5.QtPrintSupport",
    "PyQt5.QtSvg",
    "PyQt5.QtTest",
]

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[("assets", "assets")],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="桌角小猫",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ICON_PATH) if ICON_PATH.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="桌角小猫",
)
