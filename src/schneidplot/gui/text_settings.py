"""Einstellungen für Texte: Warngrenzen und eigener Schriftordner."""

from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
)

from schneidplot.gui.widgets import spin
from schneidplot.text.layout import Limits


def read_limits(settings: QSettings) -> Limits:
    d = Limits()
    return Limits(
        float(settings.value("min_cap_height", d.min_cap_height_mm)),
        float(settings.value("min_stroke", d.min_stroke_mm)),
    )


class TextSettingsDialog(QDialog):
    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Einstellungen für Texte")
        self.settings = settings
        limits = read_limits(settings)
        f = QFormLayout(self)
        self.min_cap = spin(0, 100, limits.min_cap_height_mm)
        self.min_stroke = spin(0, 20, limits.min_stroke_mm, 2, " mm", 0.1)
        f.addRow("Warnen unter Versalhöhe:", self.min_cap)
        f.addRow("Warnen unter Strichstärke:", self.min_stroke)
        self.folder = QLineEdit(str(settings.value("font_dir", "") or ""))
        self.folder.setPlaceholderText("keiner")
        self.folder.setMinimumWidth(280)
        browse = QPushButton("…")
        browse.setFixedWidth(30)
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.folder)
        row.addWidget(browse)
        f.addRow("Eigener Schriftordner:", row)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        f.addRow(buttons)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Eigener Schriftordner", self.folder.text())
        if path:
            self.folder.setText(path)

    def accept(self) -> None:
        self.settings.setValue("min_cap_height", self.min_cap.value())
        self.settings.setValue("min_stroke", self.min_stroke.value())
        self.settings.setValue("font_dir", self.folder.text().strip())
        super().accept()
