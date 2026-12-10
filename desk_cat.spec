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
    "ssl",
    "_ssl",
    "_hashlib",
]

# Strictly unused Qt5 DLLs/plugins pulled transitively by PyInstaller's Qt5 hook
# (verified against PE import tables of Qt5Core/Gui/Widgets, qwindows, qico, qwindowsvistastyle)
DROP_BINARY_NAMES = {
    "opengl32sw.dll",
    "libegl.dll",
    "libglesv2.dll",
    "libjpeg.dll",
    "libssl-3-x64.dll",
    "libcrypto-3-x64.dll",
    "qt5pdf_conda.dll",
    "qt5quick_conda.dll",
    "qt5qml_conda.dll",
    "qt5qmlmodels_conda.dll",
    "qt5virtualkeyboard_conda.dll",
    "qt5network_conda.dll",
    "qt5websockets_conda.dll",
    "qt5dbus_conda.dll",
    "qt5svg_conda.dll",
    # Unused Qt platform / imageformat / generic plugins
    "qdirect2d.dll",
    "qminimal.dll",
    "qoffscreen.dll",
    "qwebgl.dll",
    "qpdf.dll",
    "qgif.dll",
    "qicns.dll",
    "qjpeg.dll",
    "qsvg.dll",
    "qtga.dll",
    "qtiff.dll",
    "qwbmp.dll",
    "qwebp.dll",
    "qsvgicon.dll",
    "qtuiotouchplugin.dll",
    "qtvirtualkeyboardplugin.dll",
    "qxdgdesktopportal.dll",
}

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

# Prune unused binaries & Qt translations while keeping all required Qt5/Python deps intact
a.binaries = [
    entry
    for entry in a.binaries
    if Path(entry[0]).name.lower() not in DROP_BINARY_NAMES
]
a.datas = [
    entry
    for entry in a.datas
    if "pyqt5\\qt5\\translations\\" not in entry[0].lower().replace("/", "\\")
    and "pyqt5/qt5/translations/" not in entry[0].lower().replace("\\", "/")
]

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
