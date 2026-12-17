"""Schriftauswahl: Liste mit Vorschau, Suche, Favoriten und zuletzt verwendeten Schriften."""

from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRectF, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QListView,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
)

from schneidplot import plotcore
from schneidplot.text.fonts import FontFace, FontIndex
from schneidplot.text.layout import Limits, layout_text
from schneidplot.text.spec import TextSpec

SAMPLE = "Raum 123 Äg"
MAX_RECENT = 8
ROW_HEIGHT = 56
STAR_WIDTH = 34
CAP_PX = 19  # Versalhöhe der Vorschau


# --- Einstellungen -------------------------------------------------------- #


def read_list(settings: QSettings, key: str) -> list[str]:
    """QSettings liefert eine Liste mit einem Eintrag als einfachen String zurück."""
    v = settings.value(key, [])
    if not v:
        return []
    return [v] if isinstance(v, str) else [str(x) for x in v]


def remember_recent(settings: QSettings, family: str) -> None:
    recent = [family, *(f for f in read_list(settings, "font_recent") if f != family)]
    settings.setValue("font_recent", recent[:MAX_RECENT])


# --- Modell --------------------------------------------------------------- #


def regular_face(faces: list[FontFace]) -> FontFace:
    return min(faces, key=lambda f: (f.italic, abs(f.weight - 400), f.style != "Regular"))


class FontModel(QAbstractListModel):
    """Familien: Favoriten zuerst, dann zuletzt verwendete, dann alphabetisch."""

    def __init__(self, index: FontIndex, settings: QSettings):
        super().__init__()
        self.settings = settings
        self.families = index.families()
        self.favorites = set(read_list(settings, "font_favorites"))
        self.recent = [f for f in read_list(settings, "font_recent") if f in self.families]
        self.search = ""
        self.rows: list[str] = []
        self._rebuild()

    def _rebuild(self) -> None:
        def rank(family: str):
            if family in self.favorites:
                return 0, 0, family.casefold()
            if family in self.recent:
                return 1, self.recent.index(family), ""
            return 2, 0, family.casefold()

        words = self.search.casefold().split()
        hits = [f for f in self.families if all(w in f.casefold() for w in words)]
        self.beginResetModel()
        self.rows = sorted(hits, key=rank)
        self.endResetModel()

    def set_search(self, text: str) -> None:
        self.search = text
        self._rebuild()

    def toggle_favorite(self, family: str) -> None:
        self.favorites ^= {family}
        self.settings.setValue("font_favorites", sorted(self.favorites))
        self._rebuild()

    def rowCount(self, parent=None) -> int:
        return len(self.rows)

    def data(self, index: QModelIndex, role=Qt.DisplayRole):
        if index.isValid() and role == Qt.DisplayRole:
            return self.rows[index.row()]
        return None


# --- Vorschau ------------------------------------------------------------- #


def render_preview(face: FontFace, ratio: float = 1.0) -> QPixmap:
    """Vorschau aus dem eigenen Textkern, also genau die Konturen, die geschnitten würden."""
    path = QPainterPath()
    width = 1.0
    top = baseline = CAP_PX
    try:
        layout = layout_text(TextSpec(SAMPLE, face.ref(), cap_height_mm=CAP_PX), face, 2.0, Limits(0, 0))
    except Exception:  # noqa: BLE001  (defekte Schrift: leere Vorschau)
        layout = None
    if layout and layout.polylines:
        _, _, top, width = plotcore.bbox(layout.polylines)
        baseline = layout.anchor[0]
        for pts, _ in layout.polylines:
            # Plotterachsen -> Bildschirm: rechts = -Y, unten = -X
            path.moveTo(width - pts[0][1], top - pts[0][0])
            for x, y in pts[1:]:
                path.lineTo(width - y, top - x)
    width, height = min(width, 600.0), ROW_HEIGHT - 18
    pixmap = QPixmap(max(1, round((width + 2) * ratio)), round(height * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(1, height - 10 - (top - baseline))  # gemeinsame Grundlinie
    path.setFillRule(Qt.OddEvenFill)
    p.fillPath(path, QColor(25, 25, 25))
    p.end()
    return pixmap


class FontDelegate(QStyledItemDelegate):
    """Zeichnet nur sichtbare Zeilen. Fehlende Vorschaubilder entstehen nach und nach."""

    _cache: dict[tuple[FontFace, float], QPixmap] = {}

    def __init__(self, model: FontModel, view: QListView):
        super().__init__(view)
        self.model, self.view = model, view
        self._wanted: list[tuple[FontFace, float]] = []
        self._timer = QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._render_one)

    def sizeHint(self, option, index) -> QSize:
        return QSize(200, ROW_HEIGHT)

    def star_rect(self, rect) -> QRectF:
        return QRectF(rect.right() - STAR_WIDTH, rect.top(), STAR_WIDTH, rect.height())

    def paint(self, painter, option, index):
        family = index.data()
        painter.save()
        if option.state & QStyle.State_Selected:
            painter.fillRect(option.rect, QColor(205, 225, 250))
        elif option.state & QStyle.State_MouseOver:
            painter.fillRect(option.rect, QColor(240, 244, 250))
        r = option.rect
        font = painter.font()
        font.setPointSize(8)
        painter.setFont(font)
        painter.setPen(QColor(95, 95, 95))
        label = family
        if family in self.model.recent and family not in self.model.favorites:
            label += "   · zuletzt verwendet"
        painter.drawText(r.left() + 8, r.top() + 14, label)

        ratio = self.view.devicePixelRatioF()
        key = (regular_face(self.model.families[family]), ratio)
        pixmap = self._cache.get(key)
        if pixmap is None:
            if key not in self._wanted:
                self._wanted.append(key)
                self._timer.start()
        else:
            painter.setClipRect(QRectF(r.left(), r.top(), r.width() - STAR_WIDTH, r.height()))
            painter.drawPixmap(r.left() + 8, r.top() + 17, pixmap)
            painter.setClipping(False)

        favorite = family in self.model.favorites
        font.setPointSize(15)
        painter.setFont(font)
        painter.setPen(QColor(225, 160, 0) if favorite else QColor(185, 185, 185))
        painter.drawText(self.star_rect(r), Qt.AlignCenter, "★" if favorite else "☆")
        painter.restore()

    def _render_one(self) -> None:
        if not self._wanted:
            self._timer.stop()
            return
        key = self._wanted.pop()  # zuletzt angefragt = gerade sichtbar
        self._cache[key] = render_preview(*key)
        self.view.viewport().update()


# --- Dialog --------------------------------------------------------------- #


class _FontView(QListView):
    def mousePressEvent(self, event):
        index = self.indexAt(event.position().toPoint())
        if index.isValid():
            star = self.itemDelegate().star_rect(self.visualRect(index))
            if star.contains(event.position()):
                family = index.data()
                scroll = self.verticalScrollBar().value()
                self.model().toggle_favorite(family)
                self.verticalScrollBar().setValue(scroll)
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        index = self.indexAt(event.position().toPoint())
        if index.isValid() and self.itemDelegate().star_rect(self.visualRect(index)).contains(
            event.position()
        ):
            self.mousePressEvent(event)  # schneller zweiter Klick auf den Stern
            return
        super().mouseDoubleClickEvent(event)


class FontDialog(QDialog):
    def __init__(self, index: FontIndex, settings: QSettings, current: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Schrift auswählen")
        self.resize(560, 640)
        v = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Schrift suchen …")
        self.search.setClearButtonEnabled(True)
        v.addWidget(self.search)
        self.model = FontModel(index, settings)
        self.view = _FontView()
        self.view.setModel(self.model)
        self.view.setUniformItemSizes(True)
        self.view.setMouseTracking(True)
        self.view.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.view.setItemDelegate(FontDelegate(self.model, self.view))
        v.addWidget(self.view, 1)
        v.addWidget(QLabel("Stern anklicken = Favorit. Favoriten stehen immer oben."))
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Übernehmen")
        self.buttons.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)

        self.search.textChanged.connect(self._on_search)
        self.view.doubleClicked.connect(self.accept)
        self.model.modelReset.connect(self._reselect)
        self._current = current
        self.view.selectionModel().currentChanged.connect(self._on_current)
        self._reselect()
        self.search.setFocus()

    def family(self) -> str:
        return self._current if self._current in self.model.rows else ""

    def _on_current(self, index: QModelIndex, _previous=None) -> None:
        if index.isValid():
            self._current = index.data()

    def _on_search(self, text: str) -> None:
        self.model.set_search(text)
        if self.model.rows and self._current not in self.model.rows:
            self.view.setCurrentIndex(self.model.index(0))

    def _reselect(self) -> None:
        if self._current in self.model.rows:
            index = self.model.index(self.model.rows.index(self._current))
            self.view.setCurrentIndex(index)
            self.view.scrollTo(index)
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(bool(self.model.rows))

    def accept(self) -> None:
        if self.family():
            remember_recent(self.model.settings, self.family())
            super().accept()
