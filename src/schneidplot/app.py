"""
SchneidPlot – Schneideplotter-Software für den Mimaki CG-60SR

- SVG- und HPGL-Dateien öffnen (auch mehrere, auch per Drag & Drop)
- Darstellung auf dem Material mit Raster und Linealen (mm)
- Verschieben (Maus, Pfeiltasten, Zahlenfelder), Skalieren, Drehen, Spiegeln, Duplizieren
- Entgitterrahmen, Überschnitt, Schneidreihenfolge (innen vor außen)
- Plotten per RAW-Druck an den Windows-Drucker oder als HPGL-Datei speichern

Start:  schneidplot [dateien ...]   bzw.   python -m schneidplot [dateien ...]
"""

from __future__ import annotations

import math
import os
import sys

from PySide6.QtCore import QPointF, QRectF, QSettings, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QKeySequence, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from schneidplot import __version__, plotcore

APP_NAME = "SchneidPlot"
SAVE_TO_FILE = "– Als HPGL-Datei speichern –"

COL_ITEM = QColor(20, 90, 200)
COL_SELECTED = QColor(230, 110, 0)
COL_OUTSIDE = QColor(210, 30, 30)
COL_MATERIAL = QColor(255, 255, 255)
COL_BG = QColor(225, 228, 232)
COL_GRID_MINOR = QColor(0, 0, 0, 22)
COL_GRID_MAJOR = QColor(0, 0, 0, 55)


# =========================================================================== #
# Ein geladenes Motiv
# =========================================================================== #


class JobItem(QGraphicsPathItem):
    """Ein Motiv (SVG/HPGL). Geometrie lokal in mm, linke untere Ecke = (0,0)."""

    def __init__(self, name: str, polylines: list[plotcore.Polyline], window: MainWindow):
        super().__init__()
        self.name = name
        self.polylines = polylines
        self.window = window
        self.scale_x = 1.0
        self.scale_y = 1.0
        self.rotation_deg = 0
        self.mirrored = False

        path = QPainterPath()
        for pts, _closed in polylines:
            path.moveTo(*pts[0])
            for p in pts[1:]:
                path.lineTo(*p)
        self.setPath(path)
        _, _, self.w, self.h = plotcore.bbox(polylines)

        self.setFlags(
            QGraphicsItem.ItemIsMovable
            | QGraphicsItem.ItemIsSelectable
            | QGraphicsItem.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.SizeAllCursor)
        self.apply_transform()

    # --- Geometrie -------------------------------------------------------- #

    def apply_transform(self) -> None:
        """Skalierung, Spiegelung, Drehung anwenden; linke untere Ecke bleibt bei pos()."""
        # erst skalieren, dann drehen, dann spiegeln (Spiegelachse = Bildschirm-senkrecht,
        # d. h. Plotter-Y wird umgedreht -> auf dem Bildschirm links/rechts gespiegelt)
        t = (
            QTransform.fromScale(self.scale_x, self.scale_y)
            * QTransform().rotate(self.rotation_deg)
            * QTransform.fromScale(1, -1 if self.mirrored else 1)
        )
        r = t.mapRect(QRectF(0, 0, self.w, self.h))
        self.setTransform(t * QTransform.fromTranslate(-r.left(), -r.top()))
        self.update_pen()

    def rect_mm(self) -> QRectF:
        """Exakte Ausdehnung in Plotter-Koordinaten (ohne Strichbreite)."""
        return self.sceneTransform().mapRect(QRectF(0, 0, self.w, self.h))

    def size_mm(self) -> tuple[float, float]:
        r = self.transform().mapRect(QRectF(0, 0, self.w, self.h))
        return r.width(), r.height()

    def plot_polylines(self) -> list[plotcore.Polyline]:
        t = self.sceneTransform()
        return [([t.map(x, y) for x, y in pts], closed) for pts, closed in self.polylines]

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

    def shape(self) -> QPainterPath:
        # ganze Fläche anklickbar machen, nicht nur die Linien
        p = QPainterPath()
        p.addRect(QRectF(0, 0, self.w, self.h))
        return p

    def paint(self, painter, option, widget=None):
        if self.isSelected():
            painter.save()
            pen = QPen(COL_SELECTED, 1, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QColor(230, 110, 0, 18))
            painter.drawRect(QRectF(0, 0, self.w, self.h))
            painter.restore()
        option.state &= ~option.state.State_Selected  # Qt-Standardrahmen unterdrücken
        super().paint(painter, option, widget)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self.window.snap_enabled():
            g = self.window.snap_step()
            return QPointF(round(value.x() / g) * g, round(value.y() / g) * g)
        if change in (QGraphicsItem.ItemPositionHasChanged, QGraphicsItem.ItemSelectedHasChanged):
            try:
                self.update_pen()
                self.window.on_item_changed(self)
            except RuntimeError:
                pass  # Fenster wird gerade geschlossen
        return super().itemChange(change, value)


# =========================================================================== #
# Ansicht mit Raster, Zoom, Pan
# =========================================================================== #


class PlotView(QGraphicsView):
    view_changed = Signal()
    mouse_moved = Signal(QPointF)

    def __init__(self, scene: QGraphicsScene, window: MainWindow):
        super().__init__(scene)
        self.window = window
        self.setRenderHint(QPainter.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setMouseTracking(True)
        self.setBackgroundBrush(COL_BG)
        self._pan_start = None
        # Sicht von vorn auf den Plotter (wie FineCut):
        # Ursprung unten rechts, X (Vorschub) nach oben, Y (Wagen) nach links
        self.setTransform(QTransform(0, -3, -3, 0, 0, 0))  # 3 px/mm
        self.horizontalScrollBar().valueChanged.connect(self.view_changed)
        self.verticalScrollBar().valueChanged.connect(self.view_changed)

    def px_per_mm(self) -> float:
        t = self.transform()
        return math.hypot(t.m11(), t.m12())

    def zoom(self, factor: float) -> None:
        new = self.px_per_mm() * factor
        if 0.2 <= new <= 200:
            self.scale(factor, factor)
            self.view_changed.emit()

    def fit(self, rect: QRectF) -> None:
        self.fitInView(rect.adjusted(-15, -15, 15, 15), Qt.KeepAspectRatio)
        self.view_changed.emit()

    # --- Raster ----------------------------------------------------------- #

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawBackground(painter, rect)
        mat = self.window.material_rect()
        painter.fillRect(mat, COL_MATERIAL)

        minor = self.window.grid_step()
        while minor * self.px_per_mm() < 6:  # nicht zu dicht zeichnen
            minor *= 5
        major = minor * 5

        area = rect.intersected(mat)
        if area.isEmpty():
            return
        for step, col in ((minor, COL_GRID_MINOR), (major, COL_GRID_MAJOR)):
            pen = QPen(col, 1)
            pen.setCosmetic(True)
            painter.setPen(pen)
            x = math.ceil(area.left() / step) * step
            while x <= area.right():
                painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
                x += step
            y = math.ceil(area.top() / step) * step
            while y <= area.bottom():
                painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
                y += step

        # Materialrand
        pen = QPen(QColor(90, 90, 90), 1.5)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(mat)

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        # Vorschau Entgitterrahmen
        frame = self.window.weed_frame_rect()
        if frame is not None:
            pen = QPen(QColor(0, 150, 70), 1.2, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(frame)
        # Plotter-Ursprung markieren
        s = 8 / self.px_per_mm()
        pen = QPen(QColor(200, 0, 0), 2)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawLine(QPointF(0, 0), QPointF(s * 2, 0))
        painter.drawLine(QPointF(0, 0), QPointF(0, s * 2))
        painter.drawEllipse(QPointF(0, 0), s / 3, s / 3)

    # --- Maus/Tastatur ---------------------------------------------------- #

    def wheelEvent(self, event):
        self.zoom(1.2 if event.angleDelta().y() > 0 else 1 / 1.2)

    def mousePressEvent(self, event):
        if event.button() == Qt.MiddleButton:
            self._pan_start = event.position()
            self.setCursor(Qt.ClosedHandCursor)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pan_start is not None:
            d = event.position() - self._pan_start
            self._pan_start = event.position()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - d.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - d.y()))
        self.mouse_moved.emit(self.mapToScene(event.position().toPoint()))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MiddleButton:
            self._pan_start = None
            self.unsetCursor()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.view_changed.emit()

    def keyPressEvent(self, event):
        # Bildschirmrichtung -> Plotterachsen (links = +Y, oben = +X)
        moves = {Qt.Key_Left: (0, 1), Qt.Key_Right: (0, -1), Qt.Key_Up: (1, 0), Qt.Key_Down: (-1, 0)}
        if event.key() in moves:
            f = 10 if event.modifiers() & Qt.ShiftModifier else 1
            dx, dy = moves[event.key()]
            self.window.nudge(dx * f, dy * f)
            return
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.window.remove_selected()
            return
        super().keyPressEvent(event)


# =========================================================================== #
# Lineale
# =========================================================================== #


class Ruler(QWidget):
    SIZE = 24

    def __init__(self, view: PlotView, horizontal: bool):
        super().__init__()
        self.view = view
        self.horizontal = horizontal
        self.marker: float | None = None
        if horizontal:
            self.setFixedHeight(self.SIZE)
        else:
            self.setFixedWidth(self.SIZE)
        view.view_changed.connect(self.update)
        view.mouse_moved.connect(self.set_marker)

    # horizontales Lineal zeigt Plotter-Y (Wagen), senkrechtes Plotter-X (Vorschub)
    def _coord(self, p: QPointF) -> float:
        return p.y() if self.horizontal else p.x()

    def set_marker(self, p: QPointF):
        self.marker = self._coord(p)
        self.update()

    def _to_px(self, v: float) -> float:
        if self.horizontal:
            return self.view.mapFromScene(QPointF(0, v)).x()
        return self.view.mapFromScene(QPointF(v, 0)).y()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(245, 245, 245))
        p.setPen(QColor(150, 150, 150))
        if self.horizontal:
            p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        else:
            p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())

        vp = self.view.viewport()
        vals = [self._coord(self.view.mapToScene(x, y)) for x, y in ((0, 0), (vp.width(), vp.height()))]
        lo, hi = min(vals), max(vals)

        ppm = self.view.px_per_mm()
        label_step = next((s for s in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000) if s * ppm >= 55), 1000)
        tick_step = label_step / (5 if label_step in (5, 50, 500) else 10 if label_step * ppm >= 100 else 5)
        if tick_step * ppm < 4:
            tick_step = label_step / 2

        font = QFont()
        font.setPointSize(7)
        p.setFont(font)
        p.setPen(QColor(70, 70, 70))
        n0, n1 = math.floor(lo / tick_step), math.ceil(hi / tick_step)
        for n in range(n0, n1 + 1):
            v = n * tick_step
            pos = self._to_px(v)
            is_label = abs(v / label_step - round(v / label_step)) < 1e-6
            length = self.SIZE - 4 if is_label else self.SIZE / 4
            if self.horizontal:
                p.drawLine(int(pos), self.SIZE - 1, int(pos), int(self.SIZE - 1 - length))
                if is_label:
                    p.drawText(int(pos) + 2, 10, f"{v:g}")
            else:
                p.drawLine(self.SIZE - 1, int(pos), int(self.SIZE - 1 - length), int(pos))
                if is_label:
                    p.save()
                    p.translate(10, int(pos) - 2)
                    p.rotate(-90)
                    p.drawText(0, 0, f"{v:g}")
                    p.restore()

        if self.marker is not None:
            pos = int(self._to_px(self.marker))
            p.setPen(QPen(QColor(220, 0, 0), 1))
            if self.horizontal:
                p.drawLine(pos, 0, pos, self.SIZE)
            else:
                p.drawLine(0, pos, self.SIZE, pos)
        p.end()


# =========================================================================== #
# Hauptfenster
# =========================================================================== #


def spin(
    lo: float, hi: float, val: float, decimals: int = 1, suffix: str = " mm", step: float = 1.0
) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    s.setSingleStep(step)
    s.setValue(val)
    s.setSuffix(suffix)
    s.setKeyboardTracking(False)
    return s


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1300, 820)
        self.setAcceptDrops(True)
        self.settings = QSettings("SchneidPlot", APP_NAME)
        self._updating = False

        self.scene = QGraphicsScene()
        self.view = PlotView(self.scene, self)
        self.scene.selectionChanged.connect(self.on_selection_changed)

        self._build_settings_panel()
        self._build_job_panel()
        self._build_central()
        self._build_actions()
        self.update_scene_rect()
        self.statusBar().showMessage("Dateien öffnen (Strg+O) oder hierher ziehen.")
        self.view.mouse_moved.connect(
            lambda p: self.statusBar().showMessage(f"X {p.x():7.1f} mm   Y {p.y():7.1f} mm")
        )

    # --- Aufbau ----------------------------------------------------------- #

    def _build_central(self):
        w = QWidget()
        g = QGridLayout(w)
        g.setSpacing(0)
        g.setContentsMargins(0, 0, 0, 0)
        corner = QLabel("mm")
        corner.setAlignment(Qt.AlignCenter)
        corner.setFixedSize(Ruler.SIZE, Ruler.SIZE)
        corner.setStyleSheet("background:#f5f5f5; color:#666; font-size:8pt;")
        g.addWidget(corner, 0, 0)
        g.addWidget(Ruler(self.view, True), 0, 1)
        g.addWidget(Ruler(self.view, False), 1, 0)
        g.addWidget(self.view, 1, 1)

        main = QWidget()
        h = QHBoxLayout(main)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.left_panel)
        h.addWidget(w, 1)
        h.addWidget(self.right_panel)
        self.setCentralWidget(main)

    def _build_job_panel(self):
        panel = QWidget()
        panel.setFixedWidth(250)
        v = QVBoxLayout(panel)

        box = QGroupBox("Motive")
        bv = QVBoxLayout(box)
        self.job_list = QListWidget()
        self.job_list.setSelectionMode(QListWidget.ExtendedSelection)
        self.job_list.itemSelectionChanged.connect(self.on_list_selection)
        bv.addWidget(self.job_list)
        row = QHBoxLayout()
        b_open = QPushButton("Öffnen …")
        b_open.clicked.connect(self.open_files)
        b_del = QPushButton("Entfernen")
        b_del.clicked.connect(self.remove_selected)
        row.addWidget(b_open)
        row.addWidget(b_del)
        bv.addLayout(row)
        v.addWidget(box, 1)

        box = QGroupBox("Auswahl")
        f = QFormLayout(box)
        self.in_x = spin(-2000, 5000, 0)
        self.in_y = spin(-2000, 5000, 0)
        self.in_w = spin(0.1, 5000, 10)
        self.in_h = spin(0.1, 5000, 10)
        self.in_scale = spin(1, 2000, 100, 1, " %", 5)
        self.in_keep = QCheckBox("Proportional")
        self.in_keep.setChecked(True)
        for s in (self.in_x, self.in_y):
            s.valueChanged.connect(self.on_position_input)
        self.in_w.valueChanged.connect(lambda: self.on_size_input("w"))
        self.in_h.valueChanged.connect(lambda: self.on_size_input("h"))
        self.in_scale.valueChanged.connect(lambda: self.on_size_input("s"))
        self.in_x.setToolTip("Abstand vom Ursprung in Vorschubrichtung (nach oben)")
        self.in_y.setToolTip("Abstand vom Ursprung quer (nach links)")
        f.addRow("X (↑):", self.in_x)
        f.addRow("Y (←):", self.in_y)
        f.addRow("Breite:", self.in_w)
        f.addRow("Höhe:", self.in_h)
        f.addRow("Skalierung:", self.in_scale)
        f.addRow("", self.in_keep)
        row = QHBoxLayout()
        for text, fn in (
            ("↻ 90°", self.rotate_selected),
            ("⇋ Spiegeln", self.mirror_selected),
            ("Duplizieren", self.duplicate_selected),
        ):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        f.addRow(row)
        self.sel_box = box
        box.setEnabled(False)
        v.addWidget(box)
        self.left_panel = panel

    def _build_settings_panel(self):
        s = self.settings
        panel = QWidget()
        panel.setFixedWidth(270)
        v = QVBoxLayout(panel)

        box = QGroupBox("Material")
        f = QFormLayout(box)
        self.mat_w = spin(10, 2000, float(s.value("mat_w", 1000)), 0)
        self.mat_h = spin(10, 2000, float(s.value("mat_h", 600)), 0)
        self.mat_w.setToolTip("Länge in Vorschubrichtung (X)")
        self.mat_h.setToolTip("Breite quer zum Vorschub (Y)")
        self.mat_w.valueChanged.connect(self.on_material_changed)
        self.mat_h.valueChanged.connect(self.on_material_changed)
        f.addRow("Länge (X ↑):", self.mat_w)
        f.addRow("Breite (Y ←):", self.mat_h)
        self.grid = spin(1, 100, float(s.value("grid", 10)), 0)
        self.grid.valueChanged.connect(lambda: self.view.viewport().update())
        self.snap = QCheckBox("Am Raster einrasten")
        self.snap.setChecked(s.value("snap", "false") == "true")
        f.addRow("Raster:", self.grid)
        f.addRow("", self.snap)
        v.addWidget(box)

        box = QGroupBox("Schneiden")
        f = QFormLayout(box)
        self.overcut = spin(0, 10, float(s.value("overcut", 1.0)), 1, " mm", 0.5)
        self.segment = spin(0.05, 5, float(s.value("segment", 0.5)), 2, " mm", 0.1)
        self.segment.setToolTip(
            "Max. Länge der Linienstücke, in die Kurven zerlegt werden (gilt beim Öffnen von SVG)"
        )
        self.inner_first = QCheckBox("Innen vor außen")
        self.inner_first.setChecked(s.value("inner_first", "true") == "true")
        self.weed = QCheckBox("Entgitterrahmen")
        self.weed.setChecked(s.value("weed", "false") == "true")
        self.weed_margin = spin(0, 100, float(s.value("weed_margin", 5)), 1)
        self.only_selected = QCheckBox("Nur Auswahl")
        for wdg in (self.weed, self.only_selected):
            wdg.toggled.connect(lambda: self.view.viewport().update())
        self.weed_margin.valueChanged.connect(lambda: self.view.viewport().update())
        f.addRow("Überschnitt:", self.overcut)
        f.addRow("Kurvensegment:", self.segment)
        f.addRow("", self.inner_first)
        f.addRow("", self.weed)
        f.addRow("Rahmenabstand:", self.weed_margin)
        f.addRow("", self.only_selected)
        v.addWidget(box)

        box = QGroupBox("Plotter")
        f = QFormLayout(box)
        self.printer = QComboBox()
        self.refresh_printers()
        self.step = QComboBox()
        self.step.addItems(["0.025", "0.01"])
        self.step.setCurrentText(str(s.value("step", "0.025")))
        self.step.setToolTip("Muss zur STEP SIZE im SET-UP-Menü des Plotters passen")
        f.addRow("Drucker:", self.printer)
        f.addRow("Schrittweite:", self.step)
        b = QPushButton("Drucker neu einlesen")
        b.clicked.connect(self.refresh_printers)
        f.addRow("", b)
        v.addWidget(box)

        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#444;")
        v.addWidget(self.info)

        v.addStretch(1)
        self.plot_btn = QPushButton("✂  Plotten")
        self.plot_btn.setMinimumHeight(44)
        self.plot_btn.setStyleSheet("font-size:13pt; font-weight:bold;")
        self.plot_btn.clicked.connect(self.plot)
        v.addWidget(self.plot_btn)
        b = QPushButton("HPGL speichern …")
        b.clicked.connect(lambda: self.plot(force_file=True))
        v.addWidget(b)

        scroll = QScrollArea()
        scroll.setWidget(panel)
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(290)
        scroll.setFrameShape(QScrollArea.NoFrame)
        self.right_panel = scroll

    def _build_actions(self):
        m = self.menuBar().addMenu("&Datei")
        for text, key, fn in (
            ("Öffnen …", QKeySequence.Open, self.open_files),
            ("Alles entfernen", None, self.clear_all),
            (None, None, None),
            ("Plotten", "Ctrl+P", self.plot),
            ("HPGL speichern …", "Ctrl+S", lambda: self.plot(force_file=True)),
            (None, None, None),
            ("Beenden", QKeySequence.Quit, self.close),
        ):
            if text is None:
                m.addSeparator()
                continue
            a = QAction(text, self)
            if key:
                a.setShortcut(key)
            a.triggered.connect(fn)
            m.addAction(a)

        m = self.menuBar().addMenu("&Bearbeiten")
        for text, key, fn in (
            ("Alles auswählen", QKeySequence.SelectAll, self.select_all),
            ("Duplizieren", "Ctrl+D", self.duplicate_selected),
            ("90° drehen", "Ctrl+R", self.rotate_selected),
            ("Spiegeln", "Ctrl+M", self.mirror_selected),
            ("Anordnen (nebeneinander)", "Ctrl+L", self.arrange),
        ):
            a = QAction(text, self)
            a.setShortcut(key)
            a.triggered.connect(fn)
            m.addAction(a)

        m = self.menuBar().addMenu("&Ansicht")
        for text, key, fn in (
            ("Material einpassen", "Ctrl+0", lambda: self.view.fit(self.material_rect())),
            ("Motive einpassen", "Ctrl+9", self.fit_jobs),
            ("Vergrößern", QKeySequence.ZoomIn, lambda: self.view.zoom(1.25)),
            ("Verkleinern", QKeySequence.ZoomOut, lambda: self.view.zoom(0.8)),
        ):
            a = QAction(text, self)
            a.setShortcut(key)
            a.triggered.connect(fn)
            m.addAction(a)

        m = self.menuBar().addMenu("&Hilfe")
        a = QAction(f"Über {APP_NAME}", self)
        a.triggered.connect(self.show_about)
        m.addAction(a)

    def show_about(self):
        QMessageBox.about(
            self,
            f"Über {APP_NAME}",
            f"<b>{APP_NAME} {__version__}</b><br>"
            "Schneideplotter-Software für den Mimaki CG-60SR (MGL-IIc / HP-GL).<br><br>"
            "BerufsschulCampus Schwalmstadt",
        )

    # --- Hilfen ----------------------------------------------------------- #

    def material_rect(self) -> QRectF:
        return QRectF(0, 0, self.mat_w.value(), self.mat_h.value())

    def weed_frame_rect(self) -> QRectF | None:
        if not self.weed.isChecked():
            return None
        jobs = self.selected_jobs() if self.only_selected.isChecked() else self.jobs()
        if not jobs:
            return None
        r = jobs[0].rect_mm()
        for j in jobs[1:]:
            r = r.united(j.rect_mm())
        m = self.weed_margin.value()
        r = r.adjusted(-m, -m, m, m)
        # Rahmen nicht unter den Plotter-Ursprung schieben
        return QRectF(QPointF(max(r.left(), 0.0), max(r.top(), 0.0)), r.bottomRight())

    def grid_step(self) -> float:
        return self.grid.value()

    def snap_enabled(self) -> bool:
        return self.snap.isChecked()

    def snap_step(self) -> float:
        return self.grid.value()

    def step_mm(self) -> float:
        return float(self.step.currentText())

    def jobs(self) -> list[JobItem]:
        return [i for i in self.scene.items(Qt.AscendingOrder) if isinstance(i, JobItem)]

    def selected_jobs(self) -> list[JobItem]:
        return [i for i in self.scene.selectedItems() if isinstance(i, JobItem)]

    def update_scene_rect(self):
        r = self.material_rect()
        for j in self.jobs():
            r = r.united(j.rect_mm())
        self.scene.setSceneRect(r.adjusted(-300, -300, 300, 300))

    def refresh_printers(self):
        current = self.printer.currentText() or self.settings.value("printer", "")
        self.printer.clear()
        names = plotcore.list_printers()
        self.printer.addItems(names + [SAVE_TO_FILE])
        mimaki = [n for n in names if "mimaki" in n.lower()]
        if current in names:
            self.printer.setCurrentText(current)
        elif mimaki:
            self.printer.setCurrentText(mimaki[0])
        else:
            self.printer.setCurrentText(SAVE_TO_FILE)

    # --- Dateien ---------------------------------------------------------- #

    def open_files(self):
        start = self.settings.value("last_dir", os.path.expanduser("~"))
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Dateien öffnen",
            start,
            "Schneidedateien (*.svg *.hpgl *.plt *.hgl);;SVG (*.svg);;HPGL (*.hpgl *.plt *.hgl)",
        )
        if files:
            self.settings.setValue("last_dir", os.path.dirname(files[0]))
            self.load_files(files)

    def load_files(self, files: list[str]):
        msgs = []
        for path in files:
            try:
                if path.lower().endswith(".svg"):
                    polylines, warnings = plotcore.load_svg(path, self.segment.value())
                else:
                    polylines, warnings = plotcore.load_hpgl(path, self.step_mm())
            except Exception as e:  # noqa: BLE001
                msgs.append(f"{os.path.basename(path)}: {e}")
                continue
            msgs += [f"{os.path.basename(path)}: {w}" for w in warnings]
            self.add_job(os.path.basename(path), polylines)
        if msgs:
            QMessageBox.warning(self, APP_NAME, "\n\n".join(msgs))
        self.fit_jobs()

    def add_job(self, name: str, polylines, place: bool = True) -> JobItem:
        item = JobItem(name, polylines, self)
        if place:
            # links neben die vorhandenen Motive legen (= +Y)
            top = max((j.rect_mm().bottom() for j in self.jobs()), default=-5.0)
            item.setPos(0, top + 5)
        self.scene.addItem(item)
        item.update_pen()
        li = QListWidgetItem(name)
        li.setData(Qt.UserRole, item)
        self.job_list.addItem(li)
        self.update_scene_rect()
        self.update_info()
        return item

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        files = [
            u.toLocalFile()
            for u in event.mimeData().urls()
            if u.toLocalFile().lower().endswith((".svg", ".hpgl", ".plt", ".hgl"))
        ]
        if files:
            self.load_files(files)

    # --- Bearbeiten ------------------------------------------------------- #

    def remove_selected(self):
        for item in self.selected_jobs():
            self._remove(item)
        self.update_info()

    def clear_all(self):
        for item in self.jobs():
            self._remove(item)
        self.update_info()

    def _remove(self, item: JobItem):
        for row in range(self.job_list.count()):
            if self.job_list.item(row).data(Qt.UserRole) is item:
                self.job_list.takeItem(row)
                break
        self.scene.removeItem(item)

    def select_all(self):
        for j in self.jobs():
            j.setSelected(True)

    def nudge(self, dx: float, dy: float):
        for j in self.selected_jobs():
            j.setPos(j.pos() + QPointF(dx, dy))

    def rotate_selected(self):
        for j in self.selected_jobs():
            # +270° in Plotterkoordinaten = 90° im Uhrzeigersinn auf dem Bildschirm
            j.rotation_deg = (j.rotation_deg + 270) % 360
            j.apply_transform()
        self.after_geometry_change()

    def mirror_selected(self):
        for j in self.selected_jobs():
            j.mirrored = not j.mirrored
            j.apply_transform()
        self.after_geometry_change()

    def duplicate_selected(self):
        new = []
        for j in self.selected_jobs():
            c = self.add_job(j.name, j.polylines, place=False)
            c.scale_x, c.scale_y, c.rotation_deg, c.mirrored = (
                j.scale_x,
                j.scale_y,
                j.rotation_deg,
                j.mirrored,
            )
            c.apply_transform()
            _, h = j.size_mm()
            c.setPos(j.pos() + QPointF(0, h + 5))  # links daneben
            new.append(c)
        if new:
            self.scene.clearSelection()
            for c in new:
                c.setSelected(True)

    def arrange(self):
        """Motive einfach zeilenweise auf das Material legen (kein echtes Nesting)."""
        gap = 5.0
        x = y = 0.0
        row_h = 0.0
        width = self.mat_h.value()  # quer zum Vorschub
        for j in sorted(self.jobs(), key=lambda j: -j.size_mm()[1]):
            w, h = j.size_mm()
            if y + h > width and y > 0:
                y = 0.0
                x += row_h + gap
                row_h = 0.0
            j.setPos(x, y)
            y += h + gap
            row_h = max(row_h, w)
        self.after_geometry_change()

    def after_geometry_change(self):
        for j in self.jobs():
            j.update_pen()
        self.update_scene_rect()
        self.update_panel()
        self.update_info()

    def fit_jobs(self):
        jobs = self.jobs()
        if not jobs:
            self.view.fit(self.material_rect())
            return
        r = jobs[0].rect_mm()
        for j in jobs[1:]:
            r = r.united(j.rect_mm())
        self.view.fit(r.united(QRectF(0, 0, 1, 1)))

    # --- Panel-Synchronisation ------------------------------------------- #

    def on_item_changed(self, item: JobItem):
        if not self._updating:
            self.update_panel()
            self.update_info()
            self.view.viewport().update()

    def on_selection_changed(self):
        if self._updating:
            return
        self._updating = True
        sel = set(self.selected_jobs())
        for row in range(self.job_list.count()):
            li = self.job_list.item(row)
            li.setSelected(li.data(Qt.UserRole) in sel)
        self._updating = False
        self.update_panel()

    def on_list_selection(self):
        if self._updating:
            return
        self._updating = True
        self.scene.clearSelection()
        for li in self.job_list.selectedItems():
            li.data(Qt.UserRole).setSelected(True)
        self._updating = False
        self.update_panel()

    def update_panel(self):
        sel = self.selected_jobs()
        self.sel_box.setEnabled(len(sel) == 1)
        if len(sel) != 1:
            return
        j = sel[0]
        w, h = j.size_mm()
        self._updating = True
        for widget, val in (
            (self.in_x, j.pos().x()),
            (self.in_y, j.pos().y()),
            (self.in_w, h),
            (self.in_h, w),
            (self.in_scale, j.scale_x * 100),
        ):
            widget.blockSignals(True)
            widget.setValue(val)
            widget.blockSignals(False)
        self._updating = False

    def on_position_input(self):
        sel = self.selected_jobs()
        if len(sel) == 1 and not self._updating:
            sel[0].setPos(self.in_x.value(), self.in_y.value())
            self.update_scene_rect()

    def on_size_input(self, which: str):
        sel = self.selected_jobs()
        if len(sel) != 1 or self._updating:
            return
        j = sel[0]
        w0, h0 = j.size_mm()
        # w0 = Ausdehnung in X (senkrecht, "Höhe"), h0 = in Y (waagerecht, "Breite")
        if which == "s":
            f = self.in_scale.value() / 100 / j.scale_x
            fx = fy = f
        elif which == "w":
            fy = self.in_w.value() / h0
            fx = fy if self.in_keep.isChecked() else 1.0
        else:
            fx = self.in_h.value() / w0
            fy = fx if self.in_keep.isChecked() else 1.0
        # bei 90°/270° liegen Breite/Höhe vertauscht zur Original-Geometrie
        if j.rotation_deg in (90, 270):
            fx, fy = fy, fx
        j.scale_x *= fx
        j.scale_y *= fy
        j.apply_transform()
        self.after_geometry_change()

    def on_material_changed(self):
        self.update_scene_rect()
        for j in self.jobs():
            j.update_pen()
        self.view.viewport().update()
        self.update_info()

    def update_info(self):
        jobs = self.jobs()
        if not jobs:
            self.info.setText("Keine Motive geladen.")
            return
        polys = [p for j in jobs for p in j.plot_polylines()]
        outside = sum(1 for j in jobs if j.is_outside())
        text = (
            f"{len(jobs)} Motiv(e), {len(polys)} Konturen<br>"
            f"Schnittlänge: {plotcore.cut_length_mm(polys) / 1000:.2f} m"
        )
        if outside:
            text += f"<br><span style='color:#c00'><b>{outside} Motiv(e) außerhalb des Materials!</b></span>"
        self.info.setText(text)

    # --- Plotten ---------------------------------------------------------- #

    def plot(self, force_file: bool = False):
        jobs = self.selected_jobs() if self.only_selected.isChecked() else self.jobs()
        if not jobs:
            QMessageBox.information(self, APP_NAME, "Nichts zu schneiden.")
            return

        polylines = [p for j in jobs for p in j.plot_polylines()]
        x0, y0, x1, y1 = plotcore.bbox(polylines)

        frame = self.weed_frame_rect()
        if frame is not None:
            x0, y0 = min(x0, frame.left()), min(y0, frame.top())
            x1, y1 = max(x1, frame.right()), max(y1, frame.bottom())
            fx0, fy0, fx1, fy1 = frame.left(), frame.top(), frame.right(), frame.bottom()
            polylines.append(([(fx0, fy0), (fx1, fy0), (fx1, fy1), (fx0, fy1), (fx0, fy0)], True))

        if x0 < -0.01 or y0 < -0.01:
            QMessageBox.warning(
                self,
                APP_NAME,
                "Teile liegen links oder unterhalb des Plotter-Ursprungs "
                "(negative Koordinaten). Bitte verschieben.",
            )
            return
        if any(j.is_outside() for j in jobs) or x1 > self.mat_w.value() or y1 > self.mat_h.value():
            if (
                QMessageBox.question(
                    self, APP_NAME, "Teile liegen außerhalb des Materials. Trotzdem fortfahren?"
                )
                != QMessageBox.Yes
            ):
                return

        hpgl = plotcore.to_hpgl(polylines, self.step_mm(), self.overcut.value(), self.inner_first.isChecked())
        data = hpgl.encode("ascii")
        summary = (
            f"Bereich: {x1 - x0:.1f} × {y1 - y0:.1f} mm "
            f"(ab X {x0:.1f} / Y {y0:.1f})\n"
            f"Konturen: {len(polylines)}, Schnittlänge {plotcore.cut_length_mm(polylines) / 1000:.2f} m"
        )

        printer = self.printer.currentText()
        if force_file or printer == SAVE_TO_FILE or not printer:
            path, _ = QFileDialog.getSaveFileName(
                self, "HPGL speichern", self.settings.value("last_dir", ""), "HPGL (*.hpgl *.plt)"
            )
            if path:
                with open(path, "wb") as f:
                    f.write(data)
                self.statusBar().showMessage(f"Gespeichert: {path} ({len(data)} Bytes)", 8000)
            return

        if (
            QMessageBox.question(
                self,
                APP_NAME,
                f"An „{printer}“ senden?\n\n{summary}\n\nPlotter im REMOTE-Modus? Ursprung gesetzt?",
            )
            != QMessageBox.Yes
        ):
            return
        try:
            n = plotcore.send_raw(printer, data)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, APP_NAME, f"Senden fehlgeschlagen:\n{e}")
            return
        self.statusBar().showMessage(f"{n} Bytes an „{printer}“ gesendet.", 8000)

    # --- Beenden ---------------------------------------------------------- #

    def closeEvent(self, event):
        s = self.settings
        s.setValue("mat_w", self.mat_w.value())
        s.setValue("mat_h", self.mat_h.value())
        s.setValue("grid", self.grid.value())
        s.setValue("snap", "true" if self.snap.isChecked() else "false")
        s.setValue("overcut", self.overcut.value())
        s.setValue("segment", self.segment.value())
        s.setValue("inner_first", "true" if self.inner_first.isChecked() else "false")
        s.setValue("weed", "true" if self.weed.isChecked() else "false")
        s.setValue("weed_margin", self.weed_margin.value())
        s.setValue("step", self.step.currentText())
        if self.printer.currentText() != SAVE_TO_FILE:
            s.setValue("printer", self.printer.currentText())
        super().closeEvent(event)


def main():
    if sys.platform == "win32":
        # eigenes Taskleisten-Symbol statt "python.exe"
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SchneidPlot.App")
        except Exception:  # noqa: BLE001
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    w = MainWindow()
    w.show()
    files = [a for a in sys.argv[1:] if os.path.isfile(a)]
    if files:
        w.load_files(files)
    else:
        w.view.fit(w.material_rect())
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
