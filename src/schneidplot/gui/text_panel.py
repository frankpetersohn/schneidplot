"""Seitenpanel zum Bearbeiten eines Textfelds mit Live-Vorschau."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
)

from schneidplot.gui.font_dialog import FontDialog
from schneidplot.gui.widgets import spin
from schneidplot.text import curves
from schneidplot.text.spec import (
    ArcArrangement,
    Arrangement,
    BezierArrangement,
    FontRef,
    PathArrangement,
    StampArrangement,
    StraightArrangement,
)

if TYPE_CHECKING:
    from schneidplot.app import MainWindow
    from schneidplot.gui.text_item import TextItem

DEBOUNCE_MS = 150
ARRANGEMENT_LABELS = (
    ("Gerade", "straight"),
    ("Bogen", "arc"),
    ("Stempel", "stamp"),
    ("Kurve", "bezier"),
    ("Pfad aus Motiv", "path"),
)
SIDE_LABELS = (("Außen (oben lesbar)", "outside"), ("Innen (unten lesbar)", "inside"))
CURVE_SIDE_LABELS = (("Über der Kurve", "left"), ("Andere Seite", "right"))
CLOSED_SIDE_LABELS = ("Außen", "Innen")  # gleiche Reihenfolge
CURVE_HELP = (
    "Knoten und Anfasser ziehen. Doppelklick auf die Kurve fügt einen Knoten ein, Entf löscht ihn. "
    "Alt+Ziehen am Anfasser macht eine Ecke, Alt+Ziehen am Knoten rundet ihn wieder."
)
PATH_HELP = "Die Leitlinie stammt aus einem Motiv."
CLOSED_PATH_HELP = PATH_HELP + " Den blauen Punkt ziehen, um den Startpunkt zu verschieben."
ALIGN_LABELS = (("Links", "left"), ("Zentriert", "center"), ("Rechts", "right"))


class TextPanel(QGroupBox):
    def __init__(self, window: MainWindow):
        super().__init__("Text")
        self.window_ = window
        self.item: TextItem | None = None
        self._loading = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DEBOUNCE_MS)
        self._timer.timeout.connect(self.apply)

        f = QFormLayout(self)
        f.setRowWrapPolicy(QFormLayout.DontWrapRows)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Text eingeben …")
        self.text.setFixedHeight(76)
        self.text.setTabChangesFocus(True)
        f.addRow(self.text)
        self.hints = QLabel()
        self.hints.setWordWrap(True)
        self.hints.setStyleSheet("color:#b00000;")
        f.addRow(self.hints)

        self.font_btn = QPushButton()
        self.font_btn.setToolTip("Schrift auswählen")
        self.font_btn.clicked.connect(self.choose_font)
        self.style = QComboBox()
        self.bold = QCheckBox("Fett (künstlich)")
        self.italic = QCheckBox("Kursiv (künstlich)")
        for c in (self.bold, self.italic):
            c.setToolTip("Die Schrift hat keinen solchen Schnitt, er wird nachgebildet.")
        f.addRow("Schrift:", self.font_btn)
        f.addRow("Schnitt:", self.style)
        f.addRow("", self.bold)
        f.addRow("", self.italic)

        self.cap = spin(0.5, 1500, 30)
        self.cap.setToolTip("Höhe eines Großbuchstabens, gemessen am „H“")
        self.fit = QCheckBox("Auf Breite einpassen")
        self.fit_width = spin(1, 5000, 200)
        self.fit_width.setToolTip("Breite der breitesten Zeile. Die Versalhöhe ergibt sich daraus.")
        self.cap_result = QLabel()
        f.addRow("Versalhöhe:", self.cap)
        f.addRow("", self.fit)
        f.addRow("Breite:", self.fit_width)
        f.addRow("Ergibt:", self.cap_result)
        self._form = f

        self.arrangement = QComboBox()
        for label, value in ARRANGEMENT_LABELS:
            self.arrangement.addItem(label, value)
        self.arrangement.setItemData(
            self.arrangement.findData("path"),
            "Rechtsklick auf ein Motiv › Als Textpfad verwenden",
            Qt.ToolTipRole,
        )
        self.bottom_text = QPlainTextEdit()
        self.bottom_text.setPlaceholderText("Unterer Text …")
        self.bottom_text.setFixedHeight(52)
        self.bottom_text.setTabChangesFocus(True)
        self.radius = spin(1, 2500, 50)
        self.radius.setToolTip("Radius der Leitlinie")
        self.side = QComboBox()
        for label, value in SIDE_LABELS:
            self.side.addItem(label, value)
        self.angle = spin(-360, 360, 0, 1, " °", 5)
        self.angle.setToolTip("Lage der Textmitte auf dem Kreis: 0° = oben, 90° = rechts, 180° = unten")
        self.offset = spin(-500, 500, 0, 1, " mm", 0.5)
        self.offset.setToolTip("Abstand zwischen Leitlinie und Text")
        self.min_gap = spin(0, 500, 5)
        self.min_gap.setToolTip("Warnen, wenn oberer und unterer Text sich näher kommen")
        self.gap_result = QLabel()
        self.cut_guide = QCheckBox("Leitlinie mitschneiden")
        self.curve_side = QComboBox()
        for label, value in CURVE_SIDE_LABELS:
            self.curve_side.addItem(label, value)
        self.curve_side.setToolTip("Auf der anderen Seite läuft der Text in Gegenrichtung")
        self.start = spin(-20000, 20000, 0)
        self.start.setToolTip("Verschiebt den Text entlang der Leitlinie")
        self.draw_btn = QPushButton("Kurve neu zeichnen")
        self.draw_btn.clicked.connect(self._draw_curve)
        self.curve_help = QLabel(CURVE_HELP)
        self.curve_help.setWordWrap(True)
        self.curve_help.setStyleSheet("color:#666;")
        # Kurve und Pfad merken, falls man die Anordnung nur kurz wechselt
        self._remembered: dict[str, BezierArrangement | PathArrangement] = {}
        f.addRow("Anordnung:", self.arrangement)
        f.addRow(self.draw_btn)
        f.addRow(self.curve_help)
        f.addRow("Seite:", self.curve_side)
        f.addRow("Startversatz:", self.start)
        f.addRow("Unten:", self.bottom_text)
        f.addRow("Radius:", self.radius)
        f.addRow("Seite:", self.side)
        f.addRow("Textmitte:", self.angle)
        f.addRow("Linienabstand:", self.offset)
        f.addRow("Mindestlücke:", self.min_gap)
        f.addRow("Lücke:", self.gap_result)
        f.addRow("", self.cut_guide)

        self.align = QComboBox()
        for label, value in ALIGN_LABELS:
            self.align.addItem(label, value)
        self.line_spacing = spin(10, 500, 100, 0, " %", 5)
        self.line_spacing.setToolTip("100 % = normaler Zeilenabstand der Schrift")
        self.tracking = spin(-50, 300, 0, 1, " %", 1)
        self.tracking.setToolTip("Zusätzlicher Abstand zwischen den Buchstaben in % der Versalhöhe")
        f.addRow("Ausrichtung:", self.align)
        f.addRow("Zeilenabstand:", self.line_spacing)
        f.addRow("Laufweite:", self.tracking)

        self.frame = QCheckBox("Entgitterrahmen")
        self.frame_margin = spin(0, 100, 5)
        self.rows = QCheckBox("Entgitterlinien zwischen Zeilen")
        self.words = QCheckBox("Entgitterlinien zwischen Wörtern")
        self.mirror = QCheckBox("Spiegelschrift (Glas-Innenseite)")
        f.addRow(self.frame)
        f.addRow("Rahmenabstand:", self.frame_margin)
        f.addRow(self.rows)
        f.addRow(self.words)
        f.addRow(self.mirror)

        self.pos_x = spin(-2000, 5000, 0)
        self.pos_y = spin(-2000, 5000, 0)
        self.pos_x.setToolTip("Abstand vom Ursprung in Vorschubrichtung (nach oben)")
        self.pos_y.setToolTip("Abstand vom Ursprung quer (nach links)")
        f.addRow("X (↑):", self.pos_x)
        f.addRow("Y (←):", self.pos_y)
        buttons = QHBoxLayout()
        for label, fn in (
            ("↻ 90°", window.rotate_selected),
            ("Duplizieren", window.duplicate_selected),
        ):
            b = QPushButton(label)
            b.clicked.connect(fn)
            buttons.addWidget(b)
        f.addRow(buttons)

        info = QLabel("Überlappende Buchstaben werden immer zu einer Kontur verschmolzen.")
        info.setWordWrap(True)
        info.setStyleSheet("color:#666;")
        f.addRow(info)

        self.side.currentIndexChanged.connect(self._side_changed)
        self.text.textChanged.connect(self._changed)
        self.bottom_text.textChanged.connect(self._changed)
        self.arrangement.currentIndexChanged.connect(self._kind_changed)
        self.cut_guide.toggled.connect(self._changed)
        self.curve_side.currentIndexChanged.connect(self._curve_side_changed)
        for s in (self.radius, self.angle, self.offset, self.min_gap, self.start):
            s.valueChanged.connect(self._changed)
        self.style.currentIndexChanged.connect(self._changed)
        self.align.currentIndexChanged.connect(self._changed)
        for c in (self.bold, self.italic, self.fit, self.frame, self.rows, self.words):
            c.toggled.connect(self._changed)
        for s in (self.cap, self.fit_width, self.line_spacing, self.tracking, self.frame_margin):
            s.valueChanged.connect(self._changed)
        self.mirror.toggled.connect(self._mirror_changed)
        self.pos_x.valueChanged.connect(self._position_changed)
        self.pos_y.valueChanged.connect(self._position_changed)

    # --- Element -> Panel ------------------------------------------------- #

    def set_item(self, item: TextItem | None) -> None:
        if item is not self.item:
            self.flush()
            # Werte des vorigen Felds nicht übernehmen, wenn man die Anordnung wechselt
            for a in (ArcArrangement(), StampArrangement(), BezierArrangement(curves.default_curve(1))):
                self._load_arrangement(a)
            self._remembered = {}
        self.item = item
        if item is not None:
            self.load()

    def _load_arrangement(self, a: Arrangement) -> None:
        if isinstance(a, StraightArrangement):
            return  # die übrigen Werte stehen lassen, falls man zurückwechselt
        loading, self._loading = self._loading, True
        self.offset.setValue(a.offset_mm)
        if isinstance(a, BezierArrangement | PathArrangement):
            self._remembered[a.type] = a
            self.curve_side.setCurrentIndex(self.curve_side.findData(a.side))
            self.start.setValue(a.start_mm)
            self._loading = loading
            return
        self.radius.setValue(a.radius_mm)
        if isinstance(a, ArcArrangement):
            self.side.setCurrentIndex(self.side.findData(a.side))
            self.angle.setValue(a.angle_deg)
        else:
            if self.bottom_text.toPlainText() != a.bottom_text:
                self.bottom_text.setPlainText(a.bottom_text)
            self.min_gap.setValue(a.min_gap_mm)
        self._loading = loading

    def _arrangement(self) -> Arrangement:
        kind = self.arrangement.currentData()
        if kind == "arc":
            return ArcArrangement(
                radius_mm=self.radius.value(),
                side=self.side.currentData(),
                angle_deg=self.angle.value(),
                offset_mm=self.offset.value(),
            )
        if kind == "stamp":
            return StampArrangement(
                radius_mm=self.radius.value(),
                offset_mm=self.offset.value(),
                bottom_text=self.bottom_text.toPlainText(),
                min_gap_mm=self.min_gap.value(),
            )
        if kind in ("bezier", "path"):
            current = self.item.spec.arrangement
            return replace(
                current if current.type == kind else self._remembered[kind],
                side=self.curve_side.currentData(),
                start_mm=self.start.value(),
                offset_mm=self.offset.value(),
            )
        return StraightArrangement()

    def _kind_changed(self) -> None:
        if self._loading or self.item is None:
            return
        kind = self.arrangement.currentData()
        if kind == "bezier" and kind not in self._remembered:
            width = round(max(50.0, 1.1 * self.item.size_mm()[1]))
            self._remembered[kind] = BezierArrangement(curves.default_curve(width))
        if kind in self._remembered:
            self._load_arrangement(self._remembered[kind])
        self._changed()

    def _curve_side_changed(self) -> None:
        """Auf geschlossenen Pfaden ist Text außen meist oben, innen unten lesbar."""
        if self._loading or self.item is None:
            return
        a = self.item.spec.arrangement
        if isinstance(a, PathArrangement) and a.closed:
            inside = self.curve_side.currentData() == "right"
            if abs(self.start.value() - curves.crossing(a.points, top=inside)) < 0.1:
                self.start.setValue(curves.crossing(a.points, top=not inside))
        self._changed()

    def _draw_curve(self) -> None:
        if self.item is not None:
            self.window_.start_curve_drawing(self.item)

    def _side_changed(self) -> None:
        """Außen steht Text meist oben, innen unten. Eigene Winkel bleiben stehen."""
        if self._loading:
            return
        usual, new = (0, 180) if self.side.currentData() == "inside" else (180, 0)
        if self.angle.value() == usual:
            self.angle.setValue(new)
        self._changed()

    def load(self) -> None:
        """Alle Felder aus dem Element füllen."""
        if self.item is None or self._timer.isActive():
            return  # laufende Eingabe nicht überschreiben
        spec = self.item.spec
        self._loading = True
        if self.text.toPlainText() != spec.text:
            self.text.setPlainText(spec.text)
        self.font_btn.setText(spec.font.family.replace("&", "&&"))
        faces = self.window_.fonts().families().get(spec.font.family, [])
        styles = [f.style for f in faces]
        if spec.font.style not in styles:
            styles.insert(0, spec.font.style)
        if [self.style.itemText(i) for i in range(self.style.count())] != styles:
            self.style.clear()
            self.style.addItems(styles)
        self.style.setCurrentText(spec.font.style)
        # künstliche Schnitte nur anbieten, wenn es keinen echten gibt
        form = self._form
        form.setRowVisible(self.bold, spec.synthetic_bold or not any(f.bold for f in faces))
        form.setRowVisible(self.italic, spec.synthetic_italic or not any(f.italic for f in faces))
        self.bold.setChecked(spec.synthetic_bold)
        self.italic.setChecked(spec.synthetic_italic)
        self.cap.setValue(spec.cap_height_mm)
        self.fit.setChecked(spec.fit_width_mm is not None)
        if spec.fit_width_mm is not None:
            self.fit_width.setValue(spec.fit_width_mm)
        self.arrangement.setCurrentIndex(self.arrangement.findData(spec.arrangement.type))
        self._load_arrangement(spec.arrangement)
        self.cut_guide.setChecked(spec.cut_guide)
        self.align.setCurrentIndex(self.align.findData(spec.align))
        self.line_spacing.setValue(spec.line_spacing_pct)
        self.tracking.setValue(spec.tracking_pct)
        self.frame.setChecked(spec.weed_frame)
        self.frame_margin.setValue(spec.weed_frame_margin_mm)
        self.rows.setChecked(spec.weed_lines_rows)
        self.words.setChecked(spec.weed_lines_words)
        self._loading = False
        self.update_result()

    def update_result(self) -> None:
        """Nur Lage und Ergebnis auffrischen (z. B. beim Verschieben)."""
        item = self.item
        if item is None:
            return
        self._loading = True
        pos = item.anchor_scene() if item.is_round() else item.pos()
        self.pos_x.setValue(pos.x())
        self.pos_y.setValue(pos.y())
        self.mirror.setChecked(item.mirrored)
        self._loading = False
        kind = item.spec.arrangement.type
        straight = kind == "straight"
        show = self._form.setRowVisible
        curve = kind in ("bezier", "path")
        closed = kind == "path" and item.spec.arrangement.closed
        path_index = self.arrangement.findData("path")
        self.arrangement.model().item(path_index).setEnabled("path" in self._remembered)
        for i, (label, _) in enumerate(CURVE_SIDE_LABELS):
            self.curve_side.setItemText(i, CLOSED_SIDE_LABELS[i] if closed else label)
        self.curve_help.setText(CURVE_HELP if kind == "bezier" else CLOSED_PATH_HELP if closed else PATH_HELP)
        self._form.labelForField(self.start).setText("Startpunkt:" if closed else "Startversatz:")
        for w in (self.fit, self.rows, self.words):
            show(w, straight)
        show(self.align, straight or curve)
        show(self.radius, item.is_round())
        for w in (self.offset, self.cut_guide):
            show(w, not straight)
        show(self.draw_btn, kind == "bezier")
        for w in (self.curve_help, self.curve_side, self.start):
            show(w, curve)
        for w in (self.side, self.angle):
            show(w, kind == "arc")
        for w in (self.bottom_text, self.min_gap):
            show(w, kind == "stamp")
        show(self.gap_result, item.layout.gap_mm is not None)
        if item.layout.gap_mm is not None:
            self.gap_result.setText(f"{item.layout.gap_mm:.1f} mm".replace(".", ","))
        self._form.labelForField(self.pos_x).setText("Mitte X (↑):" if item.is_round() else "X (↑):")
        self._form.labelForField(self.pos_y).setText("Mitte Y (←):" if item.is_round() else "Y (←):")
        fitted = straight and self.fit.isChecked()
        self._form.setRowVisible(self.cap, not fitted)
        self._form.setRowVisible(self.fit_width, fitted)
        self._form.setRowVisible(self.cap_result, fitted)
        self._form.setRowVisible(self.frame_margin, self.frame.isChecked())
        cap = f"{item.layout.cap_height_mm:.1f}".replace(".", ",")
        self.cap_result.setText(f"Versalhöhe {cap} mm")
        self.hints.setText("\n".join(f"⚠ {w}" for w in item.layout.warnings))
        self.hints.setVisible(bool(item.layout.warnings))

    # --- Panel -> Element ------------------------------------------------- #

    def _changed(self) -> None:
        if not self._loading and self.item is not None:
            self._timer.start()

    def flush(self) -> None:
        """Wartende Eingabe sofort übernehmen."""
        if self._timer.isActive():
            self.apply()

    def apply(self) -> None:
        self._timer.stop()
        item = self.item
        if item is None or item.scene() is None:
            return
        spec = item.spec
        font = spec.font
        if self.style.currentText() != font.style:
            font = self._font_ref(font.family, self.style.currentText())
        item.set_spec(
            replace(
                spec,
                text=self.text.toPlainText(),
                font=font,
                synthetic_bold=self.bold.isChecked(),
                synthetic_italic=self.italic.isChecked(),
                cap_height_mm=self.cap.value(),
                fit_width_mm=self.fit_width.value() if self.fit.isChecked() else None,
                align=self.align.currentData(),
                arrangement=self._arrangement(),
                cut_guide=self.cut_guide.isChecked(),
                line_spacing_pct=self.line_spacing.value(),
                tracking_pct=self.tracking.value(),
                weed_frame=self.frame.isChecked(),
                weed_frame_margin_mm=self.frame_margin.value(),
                weed_lines_rows=self.rows.isChecked(),
                weed_lines_words=self.words.isChecked(),
            )
        )
        self.window_.on_text_changed(item)

    def _font_ref(self, family: str, style: str) -> FontRef:
        for face in self.window_.fonts().families().get(family, []):
            if face.style == style:
                return face.ref()
        return FontRef(family, style)

    def choose_font(self) -> None:
        self.flush()
        item = self.item
        if item is None:
            return
        dialog = FontDialog(self.window_.fonts(), self.window_.settings, item.spec.font.family, self)
        if dialog.exec() and dialog.family():
            self.set_family(dialog.family())

    def set_family(self, family: str) -> None:
        """Familie wechseln, dabei möglichst den bisherigen Schnitt behalten."""
        faces = self.window_.fonts().families().get(family, [])
        if not faces or self.item is None:
            return
        spec = self.item.spec
        old = self.window_.fonts().find(spec.font)
        weight, italic = (old.weight, old.italic) if old else (400, False)
        face = min(faces, key=lambda f: (f.italic != italic, abs(f.weight - weight), f.style != "Regular"))
        self.item.set_spec(
            replace(
                spec,
                font=face.ref(),
                synthetic_bold=spec.synthetic_bold and not any(f.bold for f in faces),
                synthetic_italic=spec.synthetic_italic and not any(f.italic for f in faces),
            )
        )
        self.window_.on_text_changed(self.item)
        self.load()

    def _mirror_changed(self) -> None:
        if not self._loading and self.item is not None and self.item.mirrored != self.mirror.isChecked():
            self.flush()
            self.window_.mirror_selected()

    def _position_changed(self) -> None:
        if not self._loading and self.item is not None:
            self.flush()
            target = QPointF(self.pos_x.value(), self.pos_y.value())
            if self.item.is_round():
                self.item.place_anchor(target)
            else:
                self.item.setPos(target)
            self.window_.update_scene_rect()
