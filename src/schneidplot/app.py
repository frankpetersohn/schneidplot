"""
SchneidPlot – Schneideplotter-Software für den Mimaki CG-60SR

- SVG- und HPGL-Dateien öffnen (auch mehrere, auch per Drag & Drop)
- Darstellung auf dem Material mit Raster und Linealen (mm)
- Verschieben (Maus, Pfeiltasten, Zahlenfelder), Skalieren, Drehen, Spiegeln, Duplizieren
- Text setzen: alle installierten Schriften, Versalhöhe in mm, bleibt bearbeitbar
- Projekte speichern und laden (.schneidplot)
- Entgitterrahmen, Überschnitt, Schneidreihenfolge (innen vor außen)
- Plotten per RAW-Druck an den Windows-Drucker oder als HPGL-Datei speichern

Start:  schneidplot [dateien ...]   bzw.   python -m schneidplot [dateien ...]
"""

from __future__ import annotations

import gc
import math
import os
import sys
import threading
from dataclasses import replace

from PySide6.QtCore import QLibraryInfo, QPointF, QRectF, QSettings, Qt, QTimer, QTranslator, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QFont, QKeySequence, QPainter, QPen, QTransform
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from schneidplot import __version__, plotcore
from schneidplot.gui import errors
from schneidplot.gui.curve_editor import CurveDrawing, CurveEditor, StartHandle
from schneidplot.gui.font_dialog import read_list
from schneidplot.gui.items import COL_WEED, JobItem, PlotItem, to_path
from schneidplot.gui.send_watch import SendWatch
from schneidplot.gui.text_item import TextItem
from schneidplot.gui.text_panel import TextPanel
from schneidplot.gui.text_settings import TextSettingsDialog, read_limits
from schneidplot.gui.widgets import spin
from schneidplot.project import (
    SUFFIX,
    Cutting,
    ImportElement,
    Material,
    Project,
    ProjectError,
    TextElement,
    Transform,
    load_project,
    save_project,
)
from schneidplot.text import curves
from schneidplot.text import fonts as text_fonts
from schneidplot.text.layout import Limits
from schneidplot.text.spec import BezierArrangement, FontRef, PathArrangement, TextSpec

APP_NAME = "SchneidPlot"
SAVE_TO_FILE = "– Als HPGL-Datei speichern –"
PROJECT_FILTER = f"SchneidPlot-Projekt (*{SUFFIX})"
MAX_RECENT_PROJECTS = 8

COL_MATERIAL = QColor(255, 255, 255)
COL_BG = QColor(225, 228, 232)
COL_GRID_MINOR = QColor(0, 0, 0, 22)
COL_GRID_MAJOR = QColor(0, 0, 0, 55)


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
        self.text_tool = False
        self.drawing: CurveDrawing | None = None  # Kurve, die gerade gezeichnet wird
        self.highlight: plotcore.Polyline | None = None  # Kontur, für die das Kontextmenü offen ist
        # Sicht von vorn auf den Plotter (wie FineCut):
        # Ursprung unten rechts, X (Vorschub) nach oben, Y (Wagen) nach links
        self.setTransform(QTransform(0, -3, -3, 0, 0, 0))  # 3 px/mm
        self.horizontalScrollBar().valueChanged.connect(self.view_changed)
        self.verticalScrollBar().valueChanged.connect(self.view_changed)

    def start_drawing(self, item: TextItem) -> None:
        self.drawing = CurveDrawing(item)
        self.viewport().setCursor(Qt.CrossCursor)
        self.setFocus()  # damit Enter und Esc hier ankommen
        self.viewport().update()

    def finish_drawing(self) -> None:
        drawing, self.drawing = self.drawing, None
        self.viewport().unsetCursor()
        self.viewport().update()
        if drawing is not None:
            self.window.finish_curve_drawing(drawing)

    def set_text_tool(self, on: bool) -> None:
        if on and self.drawing is not None:
            self.finish_drawing()
        self.text_tool = on
        if on:
            self.viewport().setCursor(Qt.CrossCursor)
        else:
            self.viewport().unsetCursor()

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
            pen = QPen(COL_WEED, 1.2, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(frame)
        if self.drawing is not None:
            self.drawing.paint(painter)
        if self.highlight is not None:
            pen = QPen(QColor(230, 0, 120), 4)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(to_path([self.highlight]))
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
        if self.drawing is not None:
            if event.button() == Qt.LeftButton:
                self.drawing.press(self._drawing_pos(event))
                self.viewport().update()
            return
        if event.button() == Qt.LeftButton and self.text_tool:
            self.window.create_text(self.mapToScene(event.position().toPoint()))
            return
        super().mousePressEvent(event)

    def contextMenuEvent(self, event):
        if self.drawing is not None or self.text_tool:
            return
        job = next((i for i in self.items(event.pos()) if isinstance(i, JobItem)), None)
        if job is None:
            return
        menu, self.highlight = self.window.job_menu(job, self.mapToScene(event.pos()))
        self.viewport().update()
        try:
            menu.exec(event.globalPos())
        finally:
            self.highlight = None
            self.viewport().update()

    def mouseDoubleClickEvent(self, event):
        if self.drawing is None:
            super().mouseDoubleClickEvent(event)

    def _drawing_pos(self, event) -> QPointF:
        return self.window.snap_point(self.mapToScene(event.position().toPoint()))

    def mouseMoveEvent(self, event):
        if self._pan_start is not None:
            d = event.position() - self._pan_start
            self._pan_start = event.position()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - d.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - d.y()))
        self.mouse_moved.emit(self.mapToScene(event.position().toPoint()))
        if self.drawing is not None:
            self.drawing.move(self._drawing_pos(event), 1 / self.px_per_mm())
            self.viewport().update()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MiddleButton:
            self._pan_start = None
            self.unsetCursor()
            return
        if self.drawing is not None:
            self.drawing.release()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.view_changed.emit()

    def keyPressEvent(self, event):
        if self.drawing is not None:
            if event.key() in (Qt.Key_Escape, Qt.Key_Return, Qt.Key_Enter):
                self.finish_drawing()
            return
        # Bildschirmrichtung -> Plotterachsen (links = +Y, oben = +X)
        moves = {Qt.Key_Left: (0, 1), Qt.Key_Right: (0, -1), Qt.Key_Up: (1, 0), Qt.Key_Down: (-1, 0)}
        if event.key() in moves:
            f = 10 if event.modifiers() & Qt.ShiftModifier else 1
            dx, dy = moves[event.key()]
            self.window.nudge(dx * f, dy * f)
            return
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            editor = self.window.curve_editor
            if editor is None or not editor.delete_selected():
                self.window.remove_selected()
            return
        # Nur hier und nicht als Tastenkürzel, sonst fehlt das T beim Tippen
        if event.key() == Qt.Key_T and event.modifiers() in (Qt.NoModifier, Qt.ShiftModifier):
            self.window.text_action.trigger()
            return
        if event.key() == Qt.Key_Escape:
            self.window.select_action.trigger()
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


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.resize(1340, 860)
        self.setAcceptDrops(True)
        self.settings = QSettings("SchneidPlot", APP_NAME)
        self._updating = False

        self.curve_editor: CurveEditor | StartHandle | None = None
        self.send_watch: SendWatch | None = None
        self._font_thread: threading.Thread | None = None
        self._font_timer = QTimer(self)
        self._font_timer.setInterval(50)
        self._font_timer.timeout.connect(self._check_font_scan)
        self._start_font_scan()
        self.scene = QGraphicsScene()
        self.view = PlotView(self.scene, self)
        self.scene.selectionChanged.connect(self.on_selection_changed)

        self._build_settings_panel()
        self._build_job_panel()
        self._build_central()
        self._build_actions()
        self.update_scene_rect()
        self.project_path = ""
        self._saved = self.project()
        self.update_title()
        self.statusBar().showMessage("Text setzen (T), Motiv einfügen (Strg+I) oder Dateien hierher ziehen.")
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
        panel.setFixedWidth(290)
        v = QVBoxLayout(panel)

        box = QGroupBox("Motive")
        bv = QVBoxLayout(box)
        self.job_list = QListWidget()
        self.job_list.setSelectionMode(QListWidget.ExtendedSelection)
        self.job_list.itemSelectionChanged.connect(self.on_list_selection)
        bv.addWidget(self.job_list)
        row = QHBoxLayout()
        b_open = QPushButton("Einfügen …")
        b_open.clicked.connect(self.open_files)
        b_del = QPushButton("Entfernen")
        b_del.clicked.connect(self.remove_selected)
        row.addWidget(b_open)
        row.addWidget(b_del)
        bv.addLayout(row)
        v.addWidget(box, 1)
        box.setMinimumHeight(130)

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

        # ersetzt den Bereich „Auswahl“, wenn ein Textfeld ausgewählt ist
        self.text_panel = TextPanel(self)
        self.text_scroll = QScrollArea()
        self.text_scroll.setWidget(self.text_panel)
        self.text_scroll.setWidgetResizable(True)
        self.text_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.text_scroll.setFrameShape(QScrollArea.NoFrame)
        self.text_scroll.hide()
        v.addWidget(self.text_scroll, 4)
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
            "Max. Länge der Linienstücke, in die Kurven zerlegt werden (gilt für Texte und beim Einfügen von SVG)"
        )
        self.speed = QSpinBox()
        self.speed.setRange(0, 60)
        self.speed.setSuffix(" cm/s")
        self.speed.setSpecialValueText("vom Gerät")
        self.speed.setValue(int(s.value("speed", 0)))
        self.speed.setToolTip(
            "„vom Gerät“ = Einstellung CUT1 bis CUT3 am Plotter. Sonst sendet SchneidPlot die Geschwindigkeit (VS).\n"
            "Der Plotter kennt 1–10 cm/s in 1er-Schritten und 10–60 cm/s in 5er-Schritten."
        )
        self.speed.valueChanged.connect(self.update_title)
        self.inner_first = QCheckBox("Innen vor außen")
        self.inner_first.setChecked(s.value("inner_first", "true") == "true")
        self.weed = QCheckBox("Entgitterrahmen")
        self.weed.setChecked(s.value("weed", "false") == "true")
        self.weed_margin = spin(0, 100, float(s.value("weed_margin", 5)), 1)
        self.only_selected = QCheckBox("Nur Auswahl")
        for wdg in (self.weed, self.only_selected):
            wdg.toggled.connect(lambda: self.view.viewport().update())
        self.weed_margin.valueChanged.connect(lambda: self.view.viewport().update())
        self.segment.valueChanged.connect(self.refresh_texts)
        for wdg in (self.overcut, self.segment, self.weed_margin):
            wdg.valueChanged.connect(self.update_title)
        for wdg in (self.inner_first, self.weed):
            wdg.toggled.connect(self.update_title)
        f.addRow("Überschnitt:", self.overcut)
        f.addRow("Kurvensegment:", self.segment)
        f.addRow("Geschwindigkeit:", self.speed)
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
            ("Neues Projekt", QKeySequence.New, self.new_project),
            ("Projekt öffnen …", QKeySequence.Open, self.open_project),
            ("Zuletzt geöffnet", "recent", None),
            ("Projekt speichern", QKeySequence.Save, self.save),
            ("Projekt speichern unter …", "Ctrl+Shift+S", self.save_as),
            (None, None, None),
            ("Motiv einfügen …", "Ctrl+I", self.open_files),
            ("Alles entfernen", None, self.clear_all),
            (None, None, None),
            ("Plotten", "Ctrl+P", self.plot),
            ("HPGL speichern …", "Ctrl+E", lambda: self.plot(force_file=True)),
            (None, None, None),
            ("Einstellungen für Texte …", None, self.edit_text_settings),
            (None, None, None),
            ("Beenden", QKeySequence.Quit, self.close),
        ):
            if text is None:
                m.addSeparator()
                continue
            if key == "recent":
                self.recent_menu = m.addMenu(text)
                self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
                continue
            a = QAction(text, self)
            if key:
                a.setShortcut(key)
            a.triggered.connect(lambda _checked=False, fn=fn: fn())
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

        bar = QToolBar("Werkzeuge")
        bar.setObjectName("tools")
        bar.setMovable(False)
        group = QActionGroup(self)
        self.select_action = QAction("⬚ Auswählen", self, checkable=True, checked=True)
        self.select_action.setToolTip("Auswählen und verschieben (Esc)")
        self.text_action = QAction("T  Text", self, checkable=True)
        self.text_action.setToolTip("Textwerkzeug (T): auf die Fläche klicken, dann links tippen")
        self.text_action.toggled.connect(self.view.set_text_tool)
        for a in (self.select_action, self.text_action):
            group.addAction(a)
            bar.addAction(a)
        self.addToolBar(bar)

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
        jobs = [j for j in jobs if j.polylines]  # leere Textfelder zählen nicht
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

    def snap_point(self, p: QPointF) -> QPointF:
        """Nächster Rasterpunkt, falls das Einrasten an ist."""
        if not self.snap_enabled():
            return p
        g = self.snap_step()
        return QPointF(round(p.x() / g) * g, round(p.y() / g) * g)

    def step_mm(self) -> float:
        return float(self.step.currentText())

    def jobs(self) -> list[PlotItem]:
        return [i for i in self.scene.items(Qt.AscendingOrder) if isinstance(i, PlotItem)]

    def selected_jobs(self) -> list[PlotItem]:
        return [i for i in self.scene.selectedItems() if isinstance(i, PlotItem)]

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

    # --- Text ------------------------------------------------------------- #

    def _start_font_scan(self) -> None:
        """
        Schriften im Hintergrund einlesen, damit das Fenster sofort da ist.

        Solange pausiert Pythons Garbage Collector. Er läuft in dem Thread, der ihn gerade
        auslöst, und würde sonst Qt-Objekte im falschen Thread zerstören (Absturz).
        Einschalten darf ihn nur der Hauptthread, wenn das Einlesen beendet ist.
        """
        dirs = text_fonts.system_font_dirs()
        if own := str(self.settings.value("font_dir", "") or ""):
            dirs.append(own)
        self._fonts = text_fonts.FontIndex(dirs)
        self._font_thread = threading.Thread(target=self._fonts.scan, daemon=True)
        gc.disable()
        self._font_thread.start()
        self._font_timer.start()

    def _check_font_scan(self) -> None:
        if self._font_thread is None or not self._font_thread.is_alive():
            self._finish_font_scan()

    def _finish_font_scan(self) -> None:
        """Wartet auf das Ende des Einlesens und schaltet den Garbage Collector wieder ein."""
        self._font_timer.stop()
        if self._font_thread is not None:
            self._font_thread.join()
            self._font_thread = None
            gc.enable()

    def fonts(self) -> text_fonts.FontIndex:
        """Der Schriftindex. Wartet, falls er noch aufgebaut wird."""
        if self._font_thread is not None:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            self._finish_font_scan()
            QApplication.restoreOverrideCursor()
        return self._fonts

    def flush_edits(self) -> None:
        """Eingaben übernehmen, die noch auf die Entprellung warten."""
        if self.curve_editor is not None:
            self.curve_editor.flush()
        self.text_panel.flush()

    def _update_curve_editor(self, item: TextItem | None) -> None:
        """Anfasser oder Startpunkt zeigen, solange genau ein Text auf einer Kurve gewählt ist."""
        wanted = None
        if item is not None:
            a = item.spec.arrangement
            if isinstance(a, BezierArrangement):
                wanted = CurveEditor
            elif isinstance(a, PathArrangement) and a.closed:
                wanted = StartHandle
        editor = self.curve_editor
        if editor is not None and (type(editor) is not wanted or editor.item is not item):
            self.curve_editor = None
            editor.flush()
            self.scene.removeItem(editor)
            editor = None
        if wanted and editor is None:
            self.curve_editor = wanted(item, self)
            self.scene.addItem(self.curve_editor)
        elif wanted:
            editor.sync()

    def start_curve_drawing(self, item: TextItem) -> None:
        self.flush_edits()
        self.view.start_drawing(item)

    def finish_curve_drawing(self, drawing: CurveDrawing) -> None:
        item, result = drawing.item, drawing.result()
        if result is None or item.scene() is None:
            return  # weniger als zwei Knoten: alte Kurve behalten
        start, nodes = result
        item.set_spec(replace(item.spec, arrangement=replace(item.spec.arrangement, nodes=nodes)))
        item.place_anchor(start)
        self.on_text_changed(item)

    def text_limits(self) -> Limits:
        return read_limits(self.settings)

    def text_items(self) -> list[TextItem]:
        return [j for j in self.jobs() if isinstance(j, TextItem)]

    def _new_text_font(self) -> FontRef | None:
        """Zuletzt verwendete Schrift oder ein Ersatz."""
        s = self.settings
        ref = FontRef(str(s.value("text_family", "Arial")), str(s.value("text_style", "Regular")))
        face = self.fonts().find(ref) or self.fonts().substitute(ref)
        if face is None:
            QMessageBox.warning(self, APP_NAME, "Es wurden keine Schriften gefunden.")
            return None
        return face.ref()

    def create_text(self, pos: QPointF) -> TextItem | None:
        """Neues Textfeld, 'pos' wird der Anfang der Grundlinie."""
        self.select_action.trigger()
        self.flush_edits()
        font = self._new_text_font()
        if font is None:
            return None
        return self._add_text(TextSpec("Text", font), self.snap_point(pos))

    def _add_text(self, spec: TextSpec, anchor: QPointF) -> TextItem:
        item = TextItem(spec, self)
        item.place_anchor(anchor)
        self.add_item(item)
        self.edit_text(item)
        self.text_panel.text.selectAll()
        return item

    def job_menu(self, job: JobItem, pos: QPointF) -> tuple[QMenu, plotcore.Polyline]:
        """Kontextmenü eines Motivs und die Kontur, die 'pos' am nächsten liegt."""
        contours = job.plot_polylines()
        index = min(
            range(len(contours)),
            key=lambda i: curves.nearest_on_polyline(contours[i][0], False, pos.x(), pos.y())[1],
        )
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        name = "Als Textpfad verwenden"
        if len(contours) > 1:
            name = "Markierte Kontur als Textpfad verwenden"
        menu.addAction(name).triggered.connect(lambda: self.use_as_text_path(job, index))
        return menu, contours[index]

    def use_as_text_path(self, job: JobItem, index: int) -> TextItem | None:
        """Eine Kontur des Motivs wird zur Leitlinie eines neuen Textfelds. Der Rest bleibt liegen."""
        self.flush_edits()
        contour, closed = job.plot_polylines()[index]
        if closed and math.dist(contour[0], contour[-1]) < 1e-6:
            contour = contour[:-1]
        closed = closed and len(contour) > 2
        if len(contour) < 2 or plotcore.cut_length_mm([(contour, False)]) < 1:
            QMessageBox.information(self, APP_NAME, "Diese Kontur ist zu kurz für einen Text.")
            return None
        font = self._new_text_font()
        if font is None:
            return None

        # offene Pfade von links nach rechts, geschlossene im Uhrzeigersinn (Bildschirm: rechts = -Y)
        points = [(-y, x) for x, y in contour]
        if closed:
            points = curves.clockwise(points)
        elif points[0][0] > points[-1][0]:
            points.reverse()
        ox, oy = points[0]
        points = tuple((round(x - ox, 4), round(y - oy, 4)) for x, y in points)
        start = round(curves.crossing(points, top=True), 1) if closed else 0.0
        spec = TextSpec(
            "Text",
            font,
            align="center" if closed else "left",
            arrangement=PathArrangement(points, closed, start_mm=start),
        )

        rest = [p for i, p in enumerate(job.polylines) if i != index]
        if rest:
            before = job.mapToScene(QPointF(*rest[0][0][0]))
            job.set_geometry(plotcore.normalize(rest))
            job.place(job.pos() + before - job.mapToScene(QPointF(*job.polylines[0][0][0])))
        else:
            self._remove(job)
        item = self._add_text(spec, QPointF(oy, -ox))
        self.statusBar().showMessage(
            "Die Kontur ist jetzt Leitlinie. Geschnitten wird sie nur mit „Leitlinie mitschneiden“.", 12000
        )
        return item

    def edit_text(self, item: TextItem) -> None:
        self.scene.clearSelection()
        item.setSelected(True)
        self.update_panel()
        self.text_panel.text.setFocus()

    def on_text_changed(self, item: TextItem) -> None:
        for row in range(self.job_list.count()):
            li = self.job_list.item(row)
            if li.data(Qt.UserRole) is item:
                li.setText(item.name)
        self.settings.setValue("text_family", item.spec.font.family)
        self.settings.setValue("text_style", item.spec.font.style)
        self.after_geometry_change()

    def refresh_texts(self) -> None:
        for t in self.text_items():
            t.refresh_in_place()
        self.after_geometry_change()

    def edit_text_settings(self) -> None:
        old = self.settings.value("font_dir", "")
        if TextSettingsDialog(self.settings, self).exec():
            if self.settings.value("font_dir", "") != old:
                self.fonts()  # laufendes Einlesen abwarten, beide nutzen denselben Cache
                self._start_font_scan()
            self.refresh_texts()

    # --- Projekt ---------------------------------------------------------- #

    def project(self) -> Project:
        """Aktueller Stand, zum Speichern und zum Erkennen von Änderungen."""
        items = []
        for j in self.jobs():
            t = Transform(j.pos().x(), j.pos().y(), j.scale_x, j.scale_y, j.rotation_deg, j.mirrored)
            if isinstance(j, TextItem):
                items.append(TextElement(j.spec, t))
            else:
                items.append(ImportElement(j.name, j.polylines, t))
        return Project(
            Material(self.mat_w.value(), self.mat_h.value()),
            Cutting(
                self.overcut.value(),
                self.segment.value(),
                self.inner_first.isChecked(),
                self.weed.isChecked(),
                self.weed_margin.value(),
                self.speed.value(),
            ),
            items,
        )

    def is_dirty(self) -> bool:
        current = self.project()
        if not self.project_path and not current.items:
            return False  # leere Fläche ohne Datei
        return current != self._saved

    def update_title(self) -> None:
        if not hasattr(self, "_saved"):
            return  # Fenster wird noch aufgebaut
        dirty = self.is_dirty()
        name = os.path.basename(self.project_path)
        if dirty and not name:
            name = "Unbenannt"
        title = f"{APP_NAME} {__version__}"
        self.setWindowTitle(f"{'*' if dirty else ''}{name} – {title}" if name else title)

    def confirm_discard(self) -> bool:
        """Bei ungespeicherten Änderungen nachfragen. False = abbrechen."""
        self.flush_edits()
        if not self.is_dirty():
            return True
        answer = QMessageBox.question(
            self,
            APP_NAME,
            "Das Projekt hat ungespeicherte Änderungen. Speichern?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Save,
        )
        if answer == QMessageBox.Save:
            return self.save()
        return answer == QMessageBox.Discard

    def new_project(self) -> None:
        if self.confirm_discard():
            self.clear_all()
            self._set_saved("")

    def _set_saved(self, path: str) -> None:
        self.project_path = path
        self._saved = self.project()
        if path:
            path = os.path.abspath(path)
            recent = [path, *(p for p in read_list(self.settings, "recent_projects") if p != path)]
            self.settings.setValue("recent_projects", recent[:MAX_RECENT_PROJECTS])
            self.settings.setValue("last_dir", os.path.dirname(path))
        self.update_title()

    def _fill_recent_menu(self) -> None:
        self.recent_menu.clear()
        for path in read_list(self.settings, "recent_projects"):
            a = self.recent_menu.addAction(os.path.basename(path).replace("&", "&&"))
            a.setToolTip(path)
            a.triggered.connect(lambda _checked=False, path=path: self.open_project(path))
        if self.recent_menu.isEmpty():
            self.recent_menu.addAction("(keine)").setEnabled(False)

    def open_project(self, path: str = "") -> None:
        if not self.confirm_discard():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self,
                "Projekt öffnen",
                self.settings.value("last_dir", os.path.expanduser("~")),
                PROJECT_FILTER,
            )
            if not path:
                return
        try:
            project = load_project(path)
        except ProjectError as e:
            QMessageBox.critical(self, APP_NAME, f"{os.path.basename(path)}: {e}")
            return
        self._show_project(project)
        self._set_saved(path)
        self.fit_jobs()
        missing = sorted(
            {f"{t.spec.font.family} {t.spec.font.style}" for t in self.text_items() if t.font_missing}
        )
        if missing:
            QMessageBox.warning(
                self,
                APP_NAME,
                "Diese Schriften fehlen auf dem PC. Die Textfelder bleiben erhalten und zeigen "
                "eine Ersatzschrift:\n\n" + "\n".join(missing),
            )

    def _show_project(self, project: Project) -> None:
        self.clear_all()
        m, c = project.material, project.cutting
        self.mat_w.setValue(m.length_x_mm)
        self.mat_h.setValue(m.width_y_mm)
        self.overcut.setValue(c.overcut_mm)
        self.segment.setValue(c.segment_mm)
        self.inner_first.setChecked(c.inner_first)
        self.weed.setChecked(c.weed_frame)
        self.weed_margin.setValue(c.weed_margin_mm)
        self.speed.setValue(c.speed_cm_s)
        for e in project.items:
            t = e.transform
            if isinstance(e, TextElement):
                item = TextItem(e.spec, self)  # Textfelder haben immer die Skalierung 1
            else:
                item = JobItem(e.name, e.polylines, self)
                item.scale_x, item.scale_y = t.scale_x, t.scale_y
            item.rotation_deg, item.mirrored = t.rotation_deg, t.mirrored
            item.apply_transform()
            item.place(QPointF(t.x, t.y))
            self.add_item(item)

    def save(self) -> bool:
        return self._save_to(self.project_path) if self.project_path else self.save_as()

    def save_as(self) -> bool:
        start = self.project_path or os.path.join(
            str(self.settings.value("last_dir", "")), f"Projekt{SUFFIX}"
        )
        path, _ = QFileDialog.getSaveFileName(self, "Projekt speichern", start, PROJECT_FILTER)
        if not path:
            return False
        if not path.lower().endswith(SUFFIX):
            path += SUFFIX
            if os.path.exists(path) and (
                QMessageBox.question(self, APP_NAME, f"{os.path.basename(path)} gibt es schon. Ersetzen?")
                != QMessageBox.Yes
            ):
                return False
        return self._save_to(path)

    def _save_to(self, path: str) -> bool:
        self.flush_edits()
        try:
            save_project(self.project(), path)
        except OSError as e:
            QMessageBox.critical(self, APP_NAME, f"Speichern fehlgeschlagen:\n{e}")
            return False
        self._set_saved(path)
        self.statusBar().showMessage(f"Gespeichert: {path}", 8000)
        return True

    # --- Dateien ---------------------------------------------------------- #

    def open_files(self):
        start = self.settings.value("last_dir", os.path.expanduser("~"))
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Motiv einfügen",
            start,
            "Schneidedateien (*.svg *.hpgl *.plt *.hgl);;SVG (*.svg);;HPGL (*.hpgl *.plt *.hgl)",
        )
        if files:
            self.settings.setValue("last_dir", os.path.dirname(files[0]))
            self.load_files(files)

    def open_paths(self, files: list[str]) -> None:
        """Projekt öffnen und/oder Motive einfügen (Drag & Drop, Befehlszeile)."""
        projects = [f for f in files if f.lower().endswith(SUFFIX)]
        others = [f for f in files if f not in projects]
        if projects:
            self.open_project(projects[0])
        if others:
            self.load_files(others)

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
        return self.add_item(JobItem(name, polylines, self), place)

    def add_item(self, item: PlotItem, place: bool = False) -> PlotItem:
        if place:
            # links neben die vorhandenen Motive legen (= +Y)
            top = max((j.rect_mm().bottom() for j in self.jobs()), default=-5.0)
            item.setPos(0, top + 5)
        self.scene.addItem(item)
        item.update_pen()
        li = QListWidgetItem(item.name)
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
            if u.toLocalFile().lower().endswith((".svg", ".hpgl", ".plt", ".hgl", SUFFIX))
        ]
        if files:
            self.open_paths(files)

    # --- Bearbeiten ------------------------------------------------------- #

    def remove_selected(self):
        for item in self.selected_jobs():
            self._remove(item)
        self.update_info()

    def clear_all(self):
        for item in self.jobs():
            self._remove(item)
        self.update_info()

    def _remove(self, item: PlotItem):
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
        self.flush_edits()
        new = []
        for j in self.selected_jobs():
            c = self.add_item(j.clone())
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

    def on_item_changed(self, item: PlotItem):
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
        text = sel[0] if len(sel) == 1 and isinstance(sel[0], TextItem) else None
        self.text_panel.set_item(text)
        self._update_curve_editor(text)
        self.text_scroll.setVisible(text is not None)
        self.sel_box.setVisible(text is None)
        self.sel_box.setEnabled(len(sel) == 1)
        if len(sel) != 1 or text is not None:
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
        self.update_title()
        jobs = self.jobs()
        if not jobs:
            self.info.setText("Keine Motive geladen.")
            return
        count = sum(len(j.polylines) for j in jobs)
        length = sum(j.cut_length_mm() for j in jobs)
        outside = sum(1 for j in jobs if j.is_outside())
        text = f"{len(jobs)} Motiv(e), {count} Konturen<br>Schnittlänge: {length / 1000:.2f} m"
        if outside:
            text += f"<br><span style='color:#c00'><b>{outside} Motiv(e) außerhalb des Materials!</b></span>"
        self.info.setText(text)

    # --- Plotten ---------------------------------------------------------- #

    def plot(self, force_file: bool = False):
        self.flush_edits()
        jobs = self.selected_jobs() if self.only_selected.isChecked() else self.jobs()
        jobs = [j for j in jobs if j.polylines]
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

        if not self._confirm_texts([j for j in jobs if isinstance(j, TextItem)]):
            return

        speed = self.speed.value()
        hpgl = plotcore.to_hpgl(
            polylines, self.step_mm(), self.overcut.value(), self.inner_first.isChecked(), speed
        )
        data = hpgl.encode("ascii")
        summary = (
            f"Bereich: {x1 - x0:.1f} × {y1 - y0:.1f} mm "
            f"(ab X {x0:.1f} / Y {y0:.1f})\n"
            f"Konturen: {len(polylines)}, Schnittlänge {plotcore.cut_length_mm(polylines) / 1000:.2f} m\n"
            f"Geschwindigkeit: {f'{speed} cm/s' if speed else 'vom Gerät'}"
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

        question = f"An „{printer}“ senden?\n\n{summary}\n\nPlotter im REMOTE-Modus? Ursprung gesetzt?"
        warnings = self._queue_warnings(printer)
        if warnings:
            question = "ACHTUNG:\n" + "\n".join(f"• {w}" for w in warnings) + "\n\n" + question
        if QMessageBox.question(self, APP_NAME, question) != QMessageBox.Yes:
            return
        try:
            sent = plotcore.send_raw(printer, data)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, APP_NAME, f"Senden fehlgeschlagen:\n{e}")
            return
        self.statusBar().showMessage(
            f"{sent.written} Bytes an „{printer}“ gesendet (Auftrag Nr. {sent.job_id})."
        )
        self._watch_job(printer, sent.job_id)

    def _queue_warnings(self, printer: str) -> list[str]:
        """Hinweise zur Warteschlange vor dem Senden. Lässt sie sich nicht abfragen, keine."""
        try:
            state = plotcore.queue_state(printer)
        except Exception:  # noqa: BLE001
            return []
        return state.warnings() if state is not None else []

    def _watch_job(self, printer: str, job_id: int) -> None:
        """Gesendeten Auftrag beobachten, ein älterer Wächter hört auf."""
        if self.send_watch is not None:
            self.send_watch.stop()
            self.send_watch.deleteLater()
        self.send_watch = SendWatch(printer, job_id, self)
        self.send_watch.message.connect(lambda text: self.statusBar().showMessage(text))
        self.send_watch.failed.connect(lambda text: QMessageBox.warning(self, APP_NAME, text))
        self.send_watch.start()

    def _confirm_texts(self, texts: list[TextItem]) -> bool:
        """Nachfragen, bevor Spiegelschrift oder eine Ersatzschrift geschnitten wird."""
        for affected, question in (
            ([t for t in texts if t.mirrored], "Diese Texte werden in SPIEGELSCHRIFT geschnitten:"),
            (
                [t for t in texts if t.font_missing],
                "Bei diesen Texten fehlt die Schrift, geschnitten wird die Ersatzschrift:",
            ),
        ):
            if affected:
                names = "\n".join(f"„{t.name}“" for t in affected)
                if (
                    QMessageBox.question(self, APP_NAME, f"{question}\n\n{names}\n\nFortfahren?")
                    != QMessageBox.Yes
                ):
                    return False
        return True

    # --- Beenden ---------------------------------------------------------- #

    def closeEvent(self, event):
        if not self.confirm_discard():
            event.ignore()
            return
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
        s.setValue("speed", self.speed.value())
        s.setValue("step", self.step.currentText())
        if self.printer.currentText() != SAVE_TO_FILE:
            s.setValue("printer", self.printer.currentText())
        self.scene.selectionChanged.disconnect(self.on_selection_changed)
        super().closeEvent(event)


def main():
    if sys.platform == "win32":
        # eigenes Taskleisten-Symbol statt "python.exe"
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SchneidPlot.App")
        except Exception:  # noqa: BLE001
            pass
    errors.install()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    translator = QTranslator(app)  # deutsche Knöpfe in den Standarddialogen
    if translator.load("qtbase_de", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(translator)
    w = MainWindow()
    w.show()
    files = [a for a in sys.argv[1:] if os.path.isfile(a)]
    if files:
        w.open_paths(files)
    else:
        w.view.fit(w.material_rect())
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
