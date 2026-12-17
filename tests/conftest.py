"""Gemeinsame Testhilfen. Alle Tests nutzen die Schriften aus tests/fonts."""

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FONTS = Path(__file__).parent / "fonts"


@pytest.fixture(scope="session")
def font_index(tmp_path_factory):
    from schneidplot.text.fonts import FontIndex

    index = FontIndex([FONTS], tmp_path_factory.mktemp("cache") / "fonts.json")
    index.scan()
    return index


class Dialogs:
    """Ersetzt QMessageBox: merkt sich die Texte, beantwortet Fragen mit 'answer'."""

    def __init__(self):
        from PySide6.QtWidgets import QMessageBox

        self.texts = []
        self.answer = QMessageBox.Yes

    def show(self, parent, title, text, *args, **kwargs):
        self.texts.append(text)
        return self.answer


@pytest.fixture
def dialogs(monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    d = Dialogs()
    for name in ("information", "warning", "critical", "question"):
        monkeypatch.setattr(QMessageBox, name, d.show)
    return d


@pytest.fixture
def window(tmp_path, monkeypatch, dialogs):
    """Hauptfenster mit eigenen Einstellungen, ohne echte Drucker."""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox

    from schneidplot import app, plotcore
    from schneidplot.text import fonts

    qapp = QApplication.instance() or QApplication([])
    ini = str(tmp_path / "settings.ini")
    monkeypatch.setattr(app, "QSettings", lambda *a: QSettings(ini, QSettings.IniFormat))
    monkeypatch.setattr(plotcore, "list_printers", lambda: [])
    monkeypatch.setattr(fonts, "system_font_dirs", lambda: [FONTS])
    monkeypatch.setattr(fonts, "default_cache_path", lambda: tmp_path / "fonts.json")
    w = app.MainWindow()
    w.show()
    yield w
    dialogs.answer = QMessageBox.Discard
    w.fonts()  # Einlesen beenden, sonst bleibt der Garbage Collector pausiert
    w.close()
    w.deleteLater()
    qapp.processEvents()
