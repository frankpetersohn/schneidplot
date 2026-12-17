"""Bearbeitbares Textfeld auf der Arbeitsfläche."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import QGraphicsItem

from schneidplot import plotcore
from schneidplot.gui.items import PlotItem, to_path
from schneidplot.text.layout import TextLayout, layout_text
from schneidplot.text.spec import ArcArrangement, StampArrangement, TextSpec

if TYPE_CHECKING:
    from schneidplot.app import MainWindow

COL_MARK = QColor(190, 0, 110)
COL_GUIDE = QColor(120, 120, 120)
HANDLE_PX = 7  # halbe Größe des Griffs am Kreismittelpunkt


class TextItem(PlotItem):
    """Hält die TextSpec, die Konturen entstehen daraus bei jeder Änderung neu."""

    def __init__(self, spec: TextSpec, window: MainWindow):
        super().__init__("", window)
        self.spec = spec
        self.layout = TextLayout()
        self.font_missing = False
        self._guide_path = QPainterPath()
        self.refresh()

    def clone(self) -> TextItem:
        c = TextItem(self.spec, self.window)
        c.copy_transform(self)
        return c

    def is_round(self) -> bool:
        """Text auf einem Kreis, der Ausrichtungspunkt ist dann der Mittelpunkt."""
        return isinstance(self.spec.arrangement, ArcArrangement | StampArrangement)

    # --- Inhalt ----------------------------------------------------------- #

    def set_spec(self, spec: TextSpec) -> None:
        """Einziger Weg, den Text zu ändern. Der Ausrichtungspunkt bleibt liegen."""
        if spec == self.spec:
            return
        was_round, center = self.is_round(), self.rect_mm().center()
        anchor = self.anchor_scene()
        self.spec = spec
        self.refresh()
        if self.is_round() == was_round:
            self.place_anchor(anchor)
        else:  # der Ausrichtungspunkt bedeutet jetzt etwas anderes, Feldmitte halten
            self.place_anchor(self.anchor_scene() + center - self.rect_mm().center())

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
        texts = [self.spec.text]
        if isinstance(self.spec.arrangement, StampArrangement):
            texts.append(self.spec.arrangement.bottom_text)
        self.name = " / ".join(t for t in (" ".join(t.split()) for t in texts) if t) or "(leerer Text)"

        # Platzhalter, damit ein leeres Feld anklickbar bleibt
        if not self.layout.polylines and self.layout.guides:
            _, _, self.w, self.h = plotcore.bbox(self.layout.guides)
        elif not self.layout.polylines:
            self.h = 2 * self.spec.cap_height_mm
            self.w = self.spec.cap_height_mm
            self.layout.anchor = (0.0, {"left": self.h, "center": self.h / 2, "right": 0.0}[self.spec.align])
        self.prepareGeometryChange()
        self._guide_path = to_path(self.layout.guides)
        self.set_geometry(self.layout.letters_and_guides(), self.layout.weeding())

    # --- Ausrichtungspunkt ------------------------------------------------ #

    def anchor_scene(self) -> QPointF:
        return self.mapToScene(QPointF(*self.layout.anchor))

    def text_to_scene(self, x: float, y: float) -> QPointF:
        """Textkoordinaten (rechts, oben, ab Ausrichtungspunkt) -> Scene."""
        ax, ay = self.layout.anchor
        return self.mapToScene(QPointF(ax + y, ay - x))

    def scene_to_text(self, p: QPointF) -> tuple[float, float]:
        ax, ay = self.layout.anchor
        q = self.mapFromScene(p)
        return ay - q.y(), q.x() - ax

    def place_anchor(self, point: QPointF) -> None:
        """Verschiebt das Feld so, dass der Ausrichtungspunkt auf 'point' liegt."""
        p = self.pos() + point - self.anchor_scene()
        self.place(QPointF(round(p.x(), 4), round(p.y(), 4)))

    def itemChange(self, change, value):
        # Kreistext rastet mit dem Mittelpunkt ein, nicht mit der Ecke
        if (
            change == QGraphicsItem.ItemPositionChange
            and self._snap
            and self.is_round()
            and self.window.snap_enabled()
        ):
            g = self.window.snap_step()
            to_center = self.anchor_scene() - self.pos()
            center = value + to_center
            return QPointF(round(center.x() / g) * g, round(center.y() / g) * g) - to_center
        return super().itemChange(change, value)

    # --- Darstellung ------------------------------------------------------ #

    def _handle_rect(self) -> QRectF:
        """Griff am Kreismittelpunkt, auf dem Bildschirm immer gleich groß."""
        s = HANDLE_PX / self.window.view.px_per_mm()
        return QRectF(self.layout.anchor[0] - s, self.layout.anchor[1] - s, 2 * s, 2 * s)

    def boundingRect(self) -> QRectF:
        return super().boundingRect().united(self._guide_path.boundingRect())

    def shape(self) -> QPainterPath:
        p = super().shape()
        if self.is_round():
            p.addRect(self._handle_rect())
            p.setFillRule(Qt.WindingFill)
        return p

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
        if self.layout.guides and not self.layout.cut_guides:  # sonst gehört sie zu den Konturen
            painter.save()
            pen = QPen(COL_GUIDE, 1, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(self._guide_path)
            painter.restore()
        if self.is_round():
            painter.save()
            pen = QPen(COL_GUIDE, 1.5)
            pen.setCosmetic(True)
            painter.setPen(pen)
            r = self._handle_rect()
            c = r.center()
            painter.drawLine(QPointF(r.left(), c.y()), QPointF(r.right(), c.y()))
            painter.drawLine(QPointF(c.x(), r.top()), QPointF(c.x(), r.bottom()))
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
