# PyInstaller-Spezifikation für SchneidPlot
# Bauen:  pyinstaller packaging/schneidplot.spec --noconfirm
# Ergebnis: dist/SchneidPlot/SchneidPlot.exe (Ordner-Variante, startet schnell)

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821  (SPECPATH stellt PyInstaller bereit)

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=[(str(ROOT / "examples"), "examples")],
    # fontTools lädt die Tabellenmodule erst zur Laufzeit über ihren Namen
    hiddenimports=["win32print", "uharfbuzz", "pyclipper",
                   *collect_submodules("fontTools.ttLib.tables")],
    excludes=[
        # nicht benötigte Qt-Module weglassen -> kleineres Paket
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
        "PySide6.QtMultimedia", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtCharts",
        "PySide6.QtDataVisualization", "PySide6.QtPdf", "PySide6.QtSql",
        "tkinter",
        # svgelements nutzt diese nur optional – ohne sie bleibt das Paket ~250 MB kleiner
        "numpy", "scipy", "pandas", "PIL", "matplotlib",
        "pkg_resources", "setuptools",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

icon = ROOT / "packaging" / "schneidplot.ico"

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SchneidPlot",
    console=False,  # kein schwarzes Konsolenfenster
    icon=str(icon) if icon.exists() else None,
    version=str(ROOT / "packaging" / "version_info.txt")
    if (ROOT / "packaging" / "version_info.txt").exists() else None,
)

coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    name="SchneidPlot",
)
