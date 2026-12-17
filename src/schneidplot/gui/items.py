"""Elemente auf der Arbeitsfläche: gemeinsame Basis und Motive aus Dateien."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPathItem

from schneidplot import plotcore

if TYPE_CHECKING:
    from schneidplot.app import MainWindow

COL_ITEM = QColor(20, 90, 200)
COL_SELECTED = QColor(230, 110, 0)
COL_OUTSIDE = QColor(210, 30, 30)
COL_WEED = QColor(0, 150, 70)


def to_path(polylines: list[plotcore.Polyline]) -> QPainterPath:
    path = QPainterPath()
    for pts, _closed in polylines:
        path.moveTo(*pts[0])
        for p in pts[1:]:
            path.lineTo(*p)
    return path


class PlotItem(QGraphicsPathItem):
    """
    Basis für alles, was geschnitten wird. Geometrie lokal in mm, linke untere Ecke = (0,0).
    Skalierung, Drehung und Spiegelung stecken in der Transformation, die Lage in pos().
    """

    def __init__(self, name: str, window: MainWindow):
        super().__init__()
        self.name = name
        self.window = window
        self.polylines: list[plotcore.Polyline] = []
        self.w = self.h = 0.0
        self.scale_x = 1.0
        self.scale_y = 1.0
        self.rotation_deg = 0
        self.mirrored = False
        self._snap = True
        self._weed_path = QPainterPath()
        self._cut_length: float | None = None

        self.setFlags(
            QGraphicsItem.ItemIsMovable
            | QGraphicsItem.ItemIsSelectable
            | QGraphicsItem.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.SizeAllCursor)

    # --- Geometrie -------------------------------------------------------- #

    def set_geometry(self, polylines: list[plotcore.Polyline], weed: list[plotcore.Polyline] = ()) -> None:
        """Konturen und zugehörige Entgitterlinien setzen. Geschnitten wird beides."""
        self.prepareGeometryChange()
        self.polylines = polylines + list(weed) if weed else polylines
        self._weed_path = to_path(weed)
        self.setPath(to_path(polylines))
        if self.polylines:
            _, _, self.w, self.h = plotcore.bbox(self.polylines)
        self.apply_transform()

    def clone(self) -> PlotItem:
        """Kopie mit gleicher Transformation, noch ohne Lage und nicht in der Scene."""
        raise NotImplementedError

    def copy_transform(self, other: PlotItem) -> None:
        self.scale_x, self.scale_y = other.scale_x, other.scale_y
        self.rotation_deg, self.mirrored = other.rotation_deg, other.mirrored
        self.apply_transform()

    def place(self, pos: QPointF) -> None:
        """Genau hierhin setzen, auch wenn das Einrasten am Raster an ist."""
        self._snap = False
        try:
            self.setPos(pos)
        finally:
            self._snap = True

    def apply_transform(self) -> None:
        """Skalierung, Spiegelung, Drehung anwenden; linke untere Ecke bleibt bei pos()."""
        # erst skalieren, dann drehen, dann spiegeln (Spiegelachse = Bildschirm-senkrecht,
        # d. h. Plotter-Y wird umgedreht -> auf dem Bildschirm links/rechts gespiegelt)
        t = (
            QTransform.fromScale(self.scale_x, self.scale_y)
            * QTransform().rotate(self.rotation_deg)
            * QTransform.fromScale(1, -1 if self.mirrored else 1)
        )
        r = t.mapRect(self.local_rect())
        self.setTransform(t * QTransform.fromTranslate(-r.left(), -r.top()))
        self._cut_length = None
        self.update_pen()

    def local_rect(self) -> QRectF:
        return QRectF(0, 0, self.w, self.h)

    def rect_mm(self) -> QRectF:
        """Exakte Ausdehnung in Plotter-Koordinaten (ohne Strichbreite)."""
        return self.sceneTransform().mapRect(self.local_rect())

    def size_mm(self) -> tuple[float, float]:
        r = self.transform().mapRect(self.local_rect())
        return r.width(), r.height()

    def plot_polylines(self) -> list[plotcore.Polyline]:
        t = self.sceneTransform()
        return [([t.map(x, y) for x, y in pts], closed) for pts, closed in self.polylines]

    def cut_length_mm(self) -> float:
        """Schnittlänge, zwischengespeichert, weil sie sich beim Verschieben nicht ändert."""
        if self._cut_length is None:
            self._cut_length = plotcore.cut_length_mm(self.plot_polylines())
        return self._cut_length

    def is_outside(self) -> bool:
        return not self.window.material_rect().contains(self.rect_mm().adjusted(0.01, 0.01, -0.01, -0.01))

    # --- Darstellung ------------------------------------------------------ #

    def update_pen(self) -> None:
        if self.isSelected():
            col = COL_SELECTED
        elif self.scene() is not None and self.is_outside():
            col = COL_OUTSIDE
        else:
            col = COL_ITEM
        pen = QPen(col, 2 if self.isSelected() else 1.4)
        pen.setCosmetic(True)
        self.setPen(pen)

    def boundingRect(self) -> QRectF:
        return super().boundingRect().united(self.local_rect())

    def shape(self) -> QPainterPath:
        # ganze Fläche anklickbar machen, nicht nur die Linien
        p = QPainterPath()
        p.addRect(self.local_rect())
        return p

    def paint(self, painter, option, widget=None):
        if self.isSelected():
            painter.save()
            pen = QPen(COL_SELECTED, 1, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QColor(230, 110, 0, 18))
            painter.drawRect(self.local_rect())
            painter.restore()
        if not self._weed_path.isEmpty():
            painter.save()
            pen = QPen(COL_WEED, 1.4)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawPath(self._weed_path)
            painter.restore()
        option.state &= ~option.state.State_Selected  # Qt-Standardrahmen unterdrücken
        super().paint(painter, option, widget)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self._snap and self.window.snap_enabled():
            g = self.window.snap_step()
            return QPointF(round(value.x() / g) * g, round(value.y() / g) * g)
        if change in (QGraphicsItem.ItemPositionHasChanged, QGraphicsItem.ItemSelectedHasChanged):
            try:
                self.update_pen()
                self.window.on_item_changed(self)
            except RuntimeError:
                pass  # Fenster wird gerade geschlossen
        return super().itemChange(change, value)


class JobItem(PlotItem):
    """Ein Motiv aus einer SVG- oder HPGL-Datei."""

    def __init__(self, name: str, polylines: list[plotcore.Polyline], window: MainWindow):
        super().__init__(name, window)
        self.set_geometry(polylines)

    def clone(self) -> JobItem:
        c = JobItem(self.name, self.polylines, self.window)
        c.copy_transform(self)
        return c
