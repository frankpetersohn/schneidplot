"""Bézierkurve auf der Arbeitsfläche zeichnen und mit Anfassern bearbeiten."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainterPath, QPainterPathStroker, QPen, QTransform
from PySide6.QtWidgets import QGraphicsItem

from schneidplot.text import curves
from schneidplot.text.spec import BezierArrangement, BezierNode, PathArrangement

if TYPE_CHECKING:
    from schneidplot.app import MainWindow
    from schneidplot.gui.text_item import TextItem

COL_CURVE = QColor(0, 120, 215)
NODE_PX = 5
HANDLE_PX = 4
GRAB_PX = 8
UPDATE_MS = 40  # so oft folgt der Text höchstens beim Ziehen


def _curve_path(nodes, to_scene) -> QPainterPath:
    path = QPainterPath()
    if nodes:
        path.moveTo(to_scene(nodes[0].x, nodes[0].y))
    for a, b in zip(nodes, nodes[1:], strict=False):
        _, p1, p2, p3 = curves.controls(a, b)
        path.cubicTo(to_scene(*p1), to_scene(*p2), to_scene(*p3))
    return path


def _paint_nodes(painter, nodes, to_scene, selected: int | None = None) -> None:
    """Knoten (Quadrat, Ecke = Raute) und Anfasser (Kreis) in fester Bildschirmgröße."""
    world = painter.worldTransform()
    painter.save()
    painter.setWorldTransform(QTransform())
    for i, n in enumerate(nodes):
        p = world.map(to_scene(n.x, n.y))
        for dx, dy in ((n.in_dx, n.in_dy), (n.out_dx, n.out_dy)):
            if dx or dy:
                h = world.map(to_scene(n.x + dx, n.y + dy))
                painter.setPen(QPen(COL_CURVE, 1))
                painter.drawLine(p, h)
                painter.setBrush(Qt.white)
                painter.drawEllipse(h, HANDLE_PX, HANDLE_PX)
        painter.setPen(QPen(COL_CURVE, 1.5))
        painter.setBrush(COL_CURVE if i == selected else Qt.white)
        painter.save()
        painter.translate(p)
        if n.corner:
            painter.rotate(45)
        painter.drawRect(QRectF(-NODE_PX, -NODE_PX, 2 * NODE_PX, 2 * NODE_PX))
        painter.restore()
    painter.restore()


class CurveEditor(QGraphicsItem):
    """
    Liegt über dem ausgewählten Textfeld. Ziehen verschiebt Knoten und Anfasser,
    Doppelklick auf die Kurve fügt einen Knoten ein, Entf löscht den gewählten.
    Alt+Ziehen am Anfasser macht eine Ecke, Alt+Ziehen am Knoten rundet ihn wieder.
    """

    def __init__(self, item: TextItem, window: MainWindow):
        super().__init__()
        self.item, self.window = item, window
        self.nodes = item.spec.arrangement.nodes
        self.selected: int | None = None
        self._drag: tuple[int, str] | None = None  # Knoten, "node" | "in" | "out" | "pull"
        self._timer = QTimer()
        self._timer.setSingleShot(True)
        self._timer.setInterval(UPDATE_MS)
        self._timer.timeout.connect(self.flush)
        self.setZValue(1000)
        self.setCursor(Qt.PointingHandCursor)

    # --- Verbindung zum Textfeld ------------------------------------------ #

    def sync(self) -> None:
        """Kurve aus dem Textfeld übernehmen, wenn gerade nichts aussteht."""
        self.prepareGeometryChange()
        if not self._timer.isActive() and self.nodes != self.item.spec.arrangement.nodes:
            self.nodes = self.item.spec.arrangement.nodes
            if self.selected is not None and self.selected >= len(self.nodes):
                self.selected = None
        self.update()

    def set_nodes(self, nodes: curves.Nodes) -> None:
        self.prepareGeometryChange()
        self.nodes = nodes
        self.update()
        if not self._timer.isActive():
            self._timer.start()

    def flush(self) -> None:
        """Ausstehende Änderung ins Textfeld schreiben."""
        self._timer.stop()
        a = self.item.spec.arrangement
        if self.item.scene() is None or not isinstance(a, BezierArrangement) or a.nodes == self.nodes:
            return
        self.item.set_spec(replace(self.item.spec, arrangement=replace(a, nodes=self.nodes)))
        self.window.on_text_changed(self.item)

    def delete_selected(self) -> bool:
        """Gewählten Knoten löschen. False, wenn keiner gewählt ist."""
        if self.selected is None:
            return False
        self.set_nodes(curves.delete_node(self.nodes, self.selected))
        self.selected = None
        self.flush()
        return True

    # --- Geometrie -------------------------------------------------------- #

    def _px(self) -> float:
        return 1 / self.window.view.px_per_mm()

    def _hit(self, pos: QPointF) -> tuple[int, str] | None:
        """Knoten oder Anfasser unter dem Mauszeiger. Anfasser gehen vor."""
        best, limit = None, GRAB_PX * self._px()
        for i, n in enumerate(self.nodes):
            for kind, dx, dy in (("out", n.out_dx, n.out_dy), ("in", n.in_dx, n.in_dy), ("node", 0, 0)):
                if kind != "node" and not (dx or dy):
                    continue
                d = self.item.text_to_scene(n.x + dx, n.y + dy) - pos
                distance = math.hypot(d.x(), d.y())
                if distance < limit:
                    best, limit = (i, kind), distance
        return best

    def boundingRect(self) -> QRectF:
        path = _curve_path(self.nodes, self.item.text_to_scene)
        r = path.controlPointRect()
        for n in self.nodes:  # äußere Anfasser an den Enden
            for dx, dy in ((n.in_dx, n.in_dy), (n.out_dx, n.out_dy)):
                r = r.united(QRectF(self.item.text_to_scene(n.x + dx, n.y + dy), r.topLeft()).normalized())
        m = 2 * GRAB_PX * self._px()
        return r.adjusted(-m, -m, m, m)

    def shape(self) -> QPainterPath:
        s = GRAB_PX * self._px()
        stroker = QPainterPathStroker()
        stroker.setWidth(s)
        path = stroker.createStroke(_curve_path(self.nodes, self.item.text_to_scene))
        for n in self.nodes:
            for dx, dy in ((0, 0), (n.in_dx, n.in_dy), (n.out_dx, n.out_dy)):
                path.addEllipse(self.item.text_to_scene(n.x + dx, n.y + dy), s, s)
        path.setFillRule(Qt.WindingFill)
        return path

    def paint(self, painter, option, widget=None):
        pen = QPen(COL_CURVE, 1)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(_curve_path(self.nodes, self.item.text_to_scene))
        _paint_nodes(painter, self.nodes, self.item.text_to_scene, self.selected)

    # --- Maus ------------------------------------------------------------- #

    def mousePressEvent(self, event):
        hit = self._hit(event.scenePos()) if event.button() == Qt.LeftButton else None
        self.selected = hit[0] if hit else None
        self.update()
        if hit is None:
            event.ignore()  # Klick auf die Kurve selbst gilt dem Textfeld darunter
            return
        if hit[1] == "node" and event.modifiers() & Qt.AltModifier:
            hit = (hit[0], "pull")
        self._drag = hit
        event.accept()

    def mouseMoveEvent(self, event):
        if self._drag is None:
            return
        i, kind = self._drag
        pos = event.scenePos()
        if kind == "node":
            pos = self.window.snap_point(pos)
        x, y = self.item.scene_to_text(pos)
        if kind == "node":
            self.set_nodes(curves.move_node(self.nodes, i, x, y))
        elif kind == "pull":
            self.set_nodes(curves.pull_handles(self.nodes, i, x, y))
        else:
            alt = bool(event.modifiers() & Qt.AltModifier)
            self.set_nodes(curves.move_handle(self.nodes, i, kind == "out", x, y, alt))

    def mouseReleaseEvent(self, event):
        self._drag = None
        self.flush()

    def mouseDoubleClickEvent(self, event):
        if self._hit(event.scenePos()) is None:
            segment, t, _ = curves.nearest(self.nodes, *self.item.scene_to_text(event.scenePos()))
            self.set_nodes(curves.insert_node(self.nodes, segment, t))
            self.selected = segment + 1
            self.flush()
        event.accept()


class StartHandle(QGraphicsItem):
    """Griff für den Startpunkt des Texts auf einer geschlossenen Kontur."""

    def __init__(self, item: TextItem, window: MainWindow):
        super().__init__()
        self.item, self.window = item, window
        self.start = item.spec.arrangement.start_mm
        self._points = None
        self._line: curves.SampledPath | None = None
        self._timer = QTimer()
        self._timer.setSingleShot(True)
        self._timer.setInterval(UPDATE_MS)
        self._timer.timeout.connect(self.flush)
        self.setZValue(1000)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Ziehen: Startpunkt des Texts")

    def sync(self) -> None:
        self.prepareGeometryChange()
        if not self._timer.isActive():
            self.start = self.item.spec.arrangement.start_mm
        self.update()

    def flush(self) -> None:
        self._timer.stop()
        a = self.item.spec.arrangement
        if self.item.scene() is None or not isinstance(a, PathArrangement) or a.start_mm == self.start:
            return
        self.item.set_spec(replace(self.item.spec, arrangement=replace(a, start_mm=self.start)))
        self.window.on_text_changed(self.item)

    def delete_selected(self) -> bool:
        return False  # Entf löscht das Textfeld

    def position(self) -> QPointF:
        a = self.item.spec.arrangement
        if self._points is not a.points:
            self._points = a.points
            path = curves.polyline_samples(a.points, a.closed)
            self._line = curves.SampledPath(path, closed=a.closed) if path else None
        x, y = self._line.at(self.start)[:2] if self._line else a.points[0]
        return self.item.text_to_scene(x, y)

    def boundingRect(self) -> QRectF:
        s = GRAB_PX / self.window.view.px_per_mm()
        p = self.position()
        return QRectF(p.x() - s, p.y() - s, 2 * s, 2 * s)

    def paint(self, painter, option, widget=None):
        p = painter.worldTransform().map(self.position())
        painter.save()
        painter.setWorldTransform(QTransform())
        painter.setPen(QPen(Qt.white, 2))
        painter.setBrush(COL_CURVE)
        painter.drawEllipse(p, GRAB_PX - 1, GRAB_PX - 1)
        painter.restore()

    def mousePressEvent(self, event):
        event.setAccepted(event.button() == Qt.LeftButton)

    def mouseMoveEvent(self, event):
        a = self.item.spec.arrangement
        s, _ = curves.nearest_on_polyline(a.points, a.closed, *self.item.scene_to_text(event.scenePos()))
        self.prepareGeometryChange()
        self.start = round(s, 1)
        self.update()
        if not self._timer.isActive():
            self._timer.start()

    def mouseReleaseEvent(self, event):
        self.flush()


class CurveDrawing:
    """
    Neue Kurve zeichnen: Klick setzt einen Knoten, Klicken und Ziehen rundet ihn.
    Gezeichnet wird in Scene-Koordinaten, erst finish() rechnet ins Textfeld um.
    """

    HINT = "Klicken = Knoten · Ziehen = Rundung · Enter oder Esc = fertig"

    def __init__(self, item: TextItem):
        self.item = item
        self.nodes: curves.Nodes = ()
        self.cursor: QPointF | None = None
        self._pressed = False

    def press(self, pos: QPointF) -> None:
        self.nodes = (*self.nodes, BezierNode(pos.x(), pos.y(), corner=True))
        self._pressed = True
        self._start = pos

    def move(self, pos: QPointF, px: float) -> None:
        self.cursor = pos
        if self._pressed and math.dist(pos.toTuple(), self._start.toTuple()) > 4 * px:
            self.nodes = curves.pull_handles(self.nodes, len(self.nodes) - 1, pos.x(), pos.y())

    def release(self) -> None:
        self._pressed = False

    def result(self) -> tuple[QPointF, curves.Nodes] | None:
        """(Anfang in der Scene, Knoten relativ dazu im Textsystem). None bei < 2 Knoten."""
        nodes: list[BezierNode] = []
        for n in self.nodes:  # doppelt gesetzte Punkte weglassen
            if not nodes or math.hypot(n.x - nodes[-1].x, n.y - nodes[-1].y) > 0.01:
                nodes.append(n)
        if len(nodes) < 2:
            return None
        start = QPointF(nodes[0].x, nodes[0].y)
        ox, oy = self.item.scene_to_text(start)

        def vector(dx: float, dy: float) -> tuple[float, float]:
            x, y = self.item.scene_to_text(start + QPointF(dx, dy))
            return x - ox, y - oy

        return start, tuple(
            BezierNode(
                *vector(n.x - start.x(), n.y - start.y()),
                *vector(n.in_dx, n.in_dy),
                *vector(n.out_dx, n.out_dy),
                n.corner,
            )
            for n in nodes
        )

    def paint(self, painter) -> None:
        nodes = self.nodes
        if nodes and self.cursor is not None and not self._pressed:
            nodes = (*nodes, BezierNode(self.cursor.x(), self.cursor.y()))  # Gummiband
        pen = QPen(COL_CURVE, 1.5)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(_curve_path(nodes, QPointF))
        _paint_nodes(painter, self.nodes, QPointF)
        painter.save()
        painter.setWorldTransform(QTransform())
        size = painter.fontMetrics().size(0, self.HINT)
        box = QRectF(10, 10, size.width() + 16, size.height() + 10)
        painter.fillRect(box, COL_CURVE)
        painter.setPen(Qt.white)
        painter.drawText(box, Qt.AlignCenter, self.HINT)
        painter.restore()
