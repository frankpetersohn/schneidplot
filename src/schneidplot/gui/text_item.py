"""Bearbeitbares Textfeld auf der Arbeitsfläche."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPen, QTransform

from schneidplot.gui.items import PlotItem
from schneidplot.text.layout import TextLayout, layout_text
from schneidplot.text.spec import TextSpec

if TYPE_CHECKING:
    from schneidplot.app import MainWindow

COL_MARK = QColor(190, 0, 110)


class TextItem(PlotItem):
    """Hält die TextSpec, die Konturen entstehen daraus bei jeder Änderung neu."""

    def __init__(self, spec: TextSpec, window: MainWindow):
        super().__init__("", window)
        self.spec = spec
        self.layout = TextLayout()
        self.font_missing = False
        self.refresh()

    def clone(self) -> TextItem:
        c = TextItem(self.spec, self.window)
        c.copy_transform(self)
        return c

    # --- Inhalt ----------------------------------------------------------- #

    def set_spec(self, spec: TextSpec) -> None:
        """Einziger Weg, den Text zu ändern. Der Ausrichtungspunkt bleibt liegen."""
        if spec == self.spec:
            return
        anchor = self.anchor_scene()
        self.spec = spec
        self.refresh()
        self.place_anchor(anchor)

    def refresh_in_place(self) -> None:
        anchor = self.anchor_scene()
        self.refresh()
        self.place_anchor(anchor)

    def refresh(self) -> None:
        """Konturen neu berechnen (auch nach geänderten Einstellungen)."""
        face = self.window.fonts().find(self.spec.font)
        self.font_missing = face is None
        if face is None:
            face = self.window.fonts().substitute(self.spec.font)
        if face is None:
            self.layout = TextLayout(
                cap_height_mm=self.spec.cap_height_mm, warnings=["Keine Schriften gefunden."]
            )
        else:
            try:
                self.layout = layout_text(
                    self.spec, face, self.window.segment.value(), self.window.text_limits()
                )
            except Exception as e:  # noqa: BLE001  (defekte Schrift darf nicht abstürzen)
                self.layout = TextLayout(
                    cap_height_mm=self.spec.cap_height_mm, warnings=[f"Schrift nicht nutzbar: {e}"]
                )
        if self.font_missing:
            f = self.spec.font
            self.layout.warnings.insert(
                0,
                f"Die Schrift „{f.family} {f.style}“ fehlt auf diesem PC, angezeigt wird eine Ersatzschrift.",
            )
        self.name = " ".join(self.spec.text.split()) or "(leerer Text)"

        if not self.layout.polylines:  # Platzhalter, damit das Feld anklickbar bleibt
            self.h = 2 * self.spec.cap_height_mm
            self.w = self.spec.cap_height_mm
            self.layout.anchor = (0.0, {"left": self.h, "center": self.h / 2, "right": 0.0}[self.spec.align])
        weed = self.layout.weed_lines + ([self.layout.frame] if self.layout.frame else [])
        self.set_geometry(self.layout.polylines, weed)

    # --- Ausrichtungspunkt ------------------------------------------------ #

    def anchor_scene(self) -> QPointF:
        return self.mapToScene(QPointF(*self.layout.anchor))

    def place_anchor(self, point: QPointF) -> None:
        """Verschiebt das Feld so, dass der Ausrichtungspunkt auf 'point' liegt."""
        p = self.pos() + point - self.anchor_scene()
        self.place(QPointF(round(p.x(), 4), round(p.y(), 4)))

    # --- Darstellung ------------------------------------------------------ #

    def mouseDoubleClickEvent(self, event):
        self.window.edit_text(self)
        event.accept()

    def paint(self, painter, option, widget=None):
        rect = self.local_rect()
        if self.mirrored:
            painter.save()
            pen = QPen(COL_MARK, 1.2, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            brush = QBrush(QColor(190, 0, 110, 60), Qt.BDiagPattern)
            # Schraffur in Bildschirmpixeln, unabhängig vom Zoom
            brush.setTransform(painter.worldTransform().inverted()[0])
            painter.setBrush(brush)
            painter.drawRect(rect)
            painter.restore()
        elif not self.polylines:
            painter.save()
            pen = QPen(QColor(130, 130, 130), 1, Qt.DotLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawRect(rect)
            painter.restore()
        super().paint(painter, option, widget)

        marks = [t for t, on in (("GESPIEGELT", self.mirrored), ("SCHRIFT FEHLT", self.font_missing)) if on]
        if marks:
            self._paint_label(painter, " · ".join(marks))

    def _paint_label(self, painter, text: str) -> None:
        corner = painter.worldTransform().mapRect(self.local_rect()).topLeft()
        painter.save()
        font = QFont()
        font.setBold(True)
        font.setPixelSize(11)
        size = QFontMetricsF(font).size(0, text)
        painter.setWorldTransform(QTransform())
        box = QRectF(corner.x(), corner.y() - size.height() - 5, size.width() + 10, size.height() + 3)
        painter.setPen(Qt.NoPen)
        painter.setBrush(COL_MARK)
        painter.drawRect(box)
        painter.setPen(Qt.white)
        painter.setFont(font)
        painter.drawText(box, Qt.AlignCenter, text)
        painter.restore()
