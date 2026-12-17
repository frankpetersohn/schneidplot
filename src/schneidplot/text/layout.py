"""
TextSpec -> Polylinien in mm.

Gerechnet wird in Textkoordinaten (x nach rechts, y nach oben, Ursprung = Grundlinie
der ersten Zeile am Ausrichtungspunkt, bei Kreistext der Mittelpunkt). Am Schluss wird wie bei load_svg in
Plotterachsen gedreht: Text oben -> Plotter +X, Text rechts -> Plotter -Y.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field

from schneidplot.plotcore import Polyline
from schneidplot.text import curves, geometry, outlines
from schneidplot.text.fonts import FontFace, LoadedFont, load_font
from schneidplot.text.geometry import Contour
from schneidplot.text.shaping import shape_line
from schneidplot.text.spec import (
    ArcArrangement,
    BezierArrangement,
    PathArrangement,
    StampArrangement,
    StraightArrangement,
    TextSpec,
)

MAX_OVERLAP = 0.1  # erlaubte Überlappung auf Kurven, Anteil am Quadrat der Versalhöhe
WEED_CLEARANCE_MM = 0.5  # Mindestabstand von Entgitter- und Leitlinien zu den Buchstaben

# Geladene Schriften werden geteilt und sind nicht threadsicher
_lock = threading.RLock()


@dataclass(frozen=True)
class Limits:
    """Unterhalb dieser Werte warnt die Software."""

    min_cap_height_mm: float = 5.0
    min_stroke_mm: float = 0.8


@dataclass
class TextLayout:
    polylines: list[Polyline] = field(default_factory=list)
    weed_lines: list[Polyline] = field(default_factory=list)
    frame: Polyline | None = None
    guides: list[Polyline] = field(default_factory=list)  # Leitlinien
    cut_guides: bool = False  # Leitlinien mitschneiden
    # Ausrichtungspunkt auf der 1. Grundlinie, bei Kreistext der Mittelpunkt
    anchor: tuple[float, float] = (0.0, 0.0)
    cap_height_mm: float = 0.0  # nach dem Einpassen
    gap_mm: float | None = None  # Stempel: kleinste Lücke zwischen oberem und unterem Text
    warnings: list[str] = field(default_factory=list)

    def letters_and_guides(self) -> list[Polyline]:
        return self.polylines + (self.guides if self.cut_guides else [])

    def weeding(self) -> list[Polyline]:
        return self.weed_lines + ([self.frame] if self.frame else [])

    def all_polylines(self) -> list[Polyline]:
        """Alles, was geschnitten wird."""
        return self.letters_and_guides() + self.weeding()


@dataclass
class _Block:
    contours: list[Contour]  # verschmolzen
    rows: list[list[list[Contour]]]  # Zeile -> Wort -> Konturen (unverschmolzen)
    missing: list[str]
    warnings: list[str] = field(default_factory=list)
    gap_mm: float | None = None


@dataclass
class _Glyph:
    """Glyph einer geraden Zeile mit Grundlinie y = 0."""

    word: int
    pivot: float  # Mitte des Vorschubs ohne Laufweite, darum dreht es sich auf einem Pfad
    contours: list[Contour]


def layout_text(
    spec: TextSpec,
    face: FontFace,
    segment_mm: float = 0.5,
    limits: Limits | None = None,
    *,
    kerning: bool = True,
) -> TextLayout:
    limits = limits or Limits()
    with _lock:
        font = load_font(face)
        cap = spec.cap_height_mm
        straight = isinstance(spec.arrangement, StraightArrangement)
        if straight:
            set_block = _set_straight
        elif isinstance(spec.arrangement, BezierArrangement | PathArrangement):
            set_block = _set_curve
        else:
            set_block = _set_round
        block = set_block(spec, _Setter(spec, font, cap, segment_mm, kerning))
        if straight and spec.fit_width_mm and block.contours:
            # Alles skaliert mit der Versalhöhe. Die zweite Runde gleicht nur noch aus,
            # dass Kurven je nach Größe anders zerlegt werden.
            for _ in range(2):
                x0, _, x1, _ = geometry.bounds(block.contours)
                cap *= spec.fit_width_mm / (x1 - x0)
                block = set_block(spec, _Setter(spec, font, cap, segment_mm, kerning))

    guide: list[Contour] = []
    guide_closed = True
    if isinstance(spec.arrangement, BezierArrangement):
        guide_closed = False
        guide = [curves.flatten(spec.arrangement.nodes, segment_mm)]
    elif isinstance(spec.arrangement, PathArrangement):
        guide_closed = spec.arrangement.closed
        guide = [list(spec.arrangement.points)]
    elif not straight:
        guide = [geometry.circle(spec.arrangement.radius_mm, segment_mm)]
    warnings = list(block.warnings)
    if block.missing:
        chars = " ".join(f"„{c}“" for c in block.missing)
        warnings.append(f"Nicht in der Schrift enthalten, wird nicht geschnitten: {chars}")
    if not block.contours:
        if not guide:
            return TextLayout(cap_height_mm=cap, warnings=warnings)
        plotter, closed = _to_plotter(geometry.bounds(guide))
        return TextLayout(
            guides=[closed(c) if guide_closed else ([plotter(p) for p in c], False) for c in guide],
            anchor=plotter((0.0, 0.0)),
            cap_height_mm=cap,
            warnings=warnings,
        )
    if cap < limits.min_cap_height_mm:
        warnings.append(
            f"Versalhöhe {_num(cap)} mm ist kleiner als {_num(limits.min_cap_height_mm)} mm, "
            "das lässt sich schlecht entgittern."
        )
    if geometry.has_thin_strokes(block.contours, limits.min_stroke_mm):
        warnings.append(
            f"Striche dünner als {_num(limits.min_stroke_mm)} mm, sie können beim Entgittern reißen."
        )

    cut_guides = bool(guide) and spec.cut_guide
    if cut_guides:
        c = WEED_CLEARANCE_MM
        # auch der Kreis ist hier ein offener Linienzug, der am Anfangspunkt endet
        areas = [geometry.line_area(g + g[:1] if guide_closed else g, c) for g in guide]
        if any(geometry.area_hits(block.contours, a) for a in areas):
            warnings.append(
                f"Die Leitlinie wird mitgeschnitten und kommt den Buchstaben näher als {_num(c)} mm. "
                "Bitte den Abstand zur Leitlinie vergrößern."
            )

    box = geometry.bounds(block.contours + (guide if cut_guides else []))
    frame = None
    if spec.weed_frame:
        m = spec.weed_frame_margin_mm
        box = (box[0] - m, box[1] - m, box[2] + m, box[3] + m)
        x0, y0, x1, y1 = box
        frame = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    lines, skipped = _weed_lines(spec, block, box)
    if skipped:
        warnings.append(f"{skipped} Entgitterlinie(n) weggelassen, zu wenig Platz zwischen den Buchstaben.")

    plotter, closed = _to_plotter(box)
    return TextLayout(
        polylines=[closed(c) for c in block.contours],
        weed_lines=[([plotter(p) for p in line], False) for line in lines],
        frame=closed(frame) if frame else None,
        guides=[closed(c) if guide_closed else ([plotter(p) for p in c], False) for c in guide],
        cut_guides=cut_guides,
        anchor=plotter((0.0, 0.0)),
        cap_height_mm=cap,
        gap_mm=block.gap_mm,
        warnings=warnings,
    )


def _to_plotter(box):
    """Drehung in Plotterachsen, so dass die linke untere Ecke von 'box' auf (0,0) liegt."""
    _, y0, x1, _ = box

    def plotter(p: tuple[float, float]) -> tuple[float, float]:
        return round(p[1] - y0, 4), round(x1 - p[0], 4)

    def closed(c: Contour) -> Polyline:
        pts = [plotter(p) for p in c]
        return pts + pts[:1], True

    return plotter, closed


def _num(v: float) -> str:
    return f"{v:.1f}".replace(".", ",")


class _Setter:
    """Setzt einzelne Zeilen bei einer bestimmten Versalhöhe."""

    def __init__(self, spec: TextSpec, font: LoadedFont, cap: float, segment_mm: float, kerning: bool):
        self.font, self.cap, self.segment_mm, self.kerning = font, cap, segment_mm, kerning
        # Künstlich fett macht das H oben und unten dicker. Das wird vorher abgezogen.
        self.bold = outlines.BOLD_OFFSET * cap if spec.synthetic_bold else 0.0
        self.scale = (cap - 2 * self.bold) / font.cap_height_units
        self.pitch = cap / font.cap_height_units * font.line_height_units * spec.line_spacing_pct / 100
        self.shear = outlines.ITALIC_SHEAR if spec.synthetic_italic else 0.0
        self.tracking = spec.tracking_pct / 100 * cap / self.scale
        self.missing: list[str] = []
        self._shapes: dict[str, list[Contour]] = {}  # jeden Buchstaben nur einmal zerlegen

    def line(self, text: str) -> list[_Glyph]:
        """Eine Zeile, noch ohne künstlich fett (siehe embolden)."""
        shaped, absent = shape_line(self.font, text, kerning=self.kerning, tracking_units=self.tracking)
        self.missing += [c for c in absent if c not in self.missing]
        glyphs = []
        extra = 0.0  # zusätzlicher Vorschub durch künstlich fett
        pivot = 0.0
        for g in shaped:
            if g.name not in self._shapes:
                self._shapes[g.name] = outlines.glyph_contours(
                    self.font, g.name, self.scale, shear=self.shear, segment_mm=self.segment_mm
                )
            dx, dy = g.x * self.scale + extra, g.y * self.scale + self.bold
            if g.advance:  # Akzente ohne eigenen Vorschub drehen sich mit dem Grundzeichen
                # ohne Laufweite, sonst läge der Drehpunkt neben dem Buchstaben
                pivot = dx + (g.advance - self.tracking) * self.scale / 2
                extra += 2 * self.bold
            contours = [[(x + dx, y + dy) for x, y in c] for c in self._shapes[g.name]]
            if contours:
                glyphs.append(_Glyph(len(text[: g.cluster + 1].split()), pivot, contours))
        return glyphs

    def margins(self, text: str) -> tuple[float, float]:
        """Breite der Leerzeichen am Anfang und am Ende der Zeile in mm."""
        begin, end = len(text) - len(text.lstrip()), len(text.rstrip())
        shaped, _ = shape_line(self.font, text, kerning=self.kerning, tracking_units=self.tracking)
        spaces = [(g.cluster, g.advance * self.scale + 2 * self.bold) for g in shaped if g.advance]
        return sum(w for c, w in spaces if c < begin), sum(w for c, w in spaces if c >= end)

    def indent(self, text: str, align: str) -> float:
        """So weit rücken Leerzeichen am Zeilenrand die sichtbaren Buchstaben nach rechts."""
        before, after = self.margins(text)
        return {"left": before, "center": (before - after) / 2, "right": -after}[align]

    def words(self, glyphs: list[_Glyph]) -> list[list[Contour]]:
        """Konturen je Wort, bei künstlich fett schon verstärkt."""
        words: dict[int, list[Contour]] = {}
        for g in glyphs:
            words.setdefault(g.word, []).extend(g.contours)
        row = [words[k] for k in sorted(words)]
        if self.bold:
            row = [geometry.offset(geometry.union(w), self.bold) for w in row]
        return row


def _bend_line(setter: _Setter, glyphs: list[_Glyph], shift: float, path) -> tuple[list[Contour], bool]:
    """
    Setzt eine Zeile auf den Pfad. Gibt (Konturen, überlappt) zurück. Beim Biegen ändert sich
    kein Buchstabe. Wachsen getrennte Teile zusammen oder geht viel Fläche verloren
    (Schreibschrift), liegen Buchstaben übereinander.
    """
    area, parts = geometry.measure(geometry.union([c for w in setter.words(glyphs) for c in w]))
    for g in glyphs:
        g.contours = geometry.bend(g.contours, g.pivot, g.pivot + shift, path)
    contours = [c for w in setter.words(glyphs) for c in w]
    bent_area, bent_parts = geometry.measure(geometry.union(contours))
    return contours, bent_parts < parts or area - bent_area > MAX_OVERLAP * setter.cap**2


def _overlap_warning(text: str) -> str:
    return (
        f"Bei „{text.strip()}“ berühren sich Buchstaben, die Leitlinie ist dort zu eng. "
        "Text verschieben, kleiner setzen oder die Laufweite erhöhen."
    )


def _split_lines(text: str) -> list[str]:
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ").split("\n")


def _set_straight(spec: TextSpec, setter: _Setter) -> _Block:
    rows: list[list[list[Contour]]] = []
    for number, text in enumerate(_split_lines(spec.text)):
        row = setter.words(setter.line(text))
        ink = geometry.bounds([c for w in row for c in w])
        if ink is None:
            rows.append([])
            continue
        # Ausrichtung an der sichtbaren Kante, Leerzeichen am Rand rücken ein
        dx = {"left": -ink[0], "center": -(ink[0] + ink[2]) / 2, "right": -ink[2]}[spec.align]
        dx += setter.indent(text, spec.align)
        dy = -number * setter.pitch
        rows.append([[[(x + dx, y + dy) for x, y in c] for c in w] for w in row])
    return _Block(geometry.union([c for row in rows for w in row for c in w]), rows, setter.missing)


def _set_round(spec: TextSpec, setter: _Setter) -> _Block:
    """Bogen und Stempel. Jede Zeile sitzt mit ihrer sichtbaren Mitte auf der Textmitte,
    Leerzeichen am Rand verschieben sie."""
    a = spec.arrangement
    cap, pitch = setter.cap, setter.pitch
    lines: list[tuple[str, geometry.CirclePath, int]] = []  # Text, Grundlinie, Ringband
    if isinstance(a, ArcArrangement):
        inside = a.side == "inside"
        for i, text in enumerate(_split_lines(spec.text)):
            radius = (
                a.radius_mm - a.offset_mm + i * pitch if inside else a.radius_mm + a.offset_mm - i * pitch
            )
            lines.append((text, geometry.CirclePath(radius, a.angle_deg, inside), i))
    else:
        base = a.radius_mm + a.offset_mm
        for i, text in enumerate(_split_lines(spec.text)):
            lines.append((text, geometry.CirclePath(base - i * pitch), i))
        # Der untere Text füllt dieselben Bänder: Seine Grundlinie liegt am Außenrand,
        # seine letzte Zeile ganz außen.
        bottom = _split_lines(a.bottom_text)
        for i, text in enumerate(bottom):
            band = len(bottom) - 1 - i
            lines.append((text, geometry.CirclePath(base + cap - band * pitch, 180, inside=True), band))

    contours: list[Contour] = []
    warnings: list[str] = []
    # je Ringband: halber Winkel des Texts und seine Verschiebung in Leserichtung
    spans: dict[bool, dict[int, tuple[float, float]]] = {False: {}, True: {}}
    for text, path, band in lines:
        glyphs = setter.line(text)
        ink = geometry.bounds([c for g in glyphs for c in g.contours])
        if ink is None:
            continue
        # innen zeigen die Buchstaben zum Mittelpunkt und brauchen dort Platz
        if path.radius <= (cap if path.inside else 0):
            warnings.append(f"Der Radius ist zu klein für „{text.strip()}“, die Zeile entfällt.")
            continue
        width = ink[2] - ink[0] + 2 * setter.bold
        if width > path.length:
            warnings.append(
                f"„{text.strip()}“ ist länger als der Kreis ({_num(width)} von {_num(path.length)} mm)."
            )
        indent = setter.indent(text, "center")
        spans[path.inside][band] = width / 2 / path.radius, indent / path.radius
        middle = (ink[0] + ink[2]) / 2
        bent, overlap = _bend_line(setter, glyphs, indent - middle, path)
        contours += bent
        if overlap and width <= path.length:
            warnings.append(_overlap_warning(text))

    gap = None
    if isinstance(a, StampArrangement):
        top, bottom = spans[False], spans[True]
        gaps = []
        for b in top.keys() & bottom.keys():
            (half_top, shift_top), (half_bottom, shift_bottom) = top[b], bottom[b]
            # Nach rechts gerückte Texte nähern sich rechts an, links entfernen sie sich.
            angle = math.pi - half_top - half_bottom - abs(shift_top + shift_bottom)
            gaps.append(angle * (base - b * pitch + cap / 2))
        if gaps:
            gap = min(gaps)
            if gap <= 0:
                warnings.append("Oberer und unterer Text überlappen sich.")
            elif gap < a.min_gap_mm:
                warnings.append(
                    f"Zwischen oberem und unterem Text sind nur {_num(gap)} mm Platz "
                    f"(gewünscht: {_num(a.min_gap_mm)} mm)."
                )
    return _Block(geometry.union(contours), [], setter.missing, warnings, gap)


def _set_curve(spec: TextSpec, setter: _Setter) -> _Block:
    """Text entlang einer Kurve oder Kontur. Weitere Zeilen laufen parallel darunter."""
    a = spec.arrangement
    if isinstance(a, PathArrangement):
        closed, name = a.closed, "der Pfad"
        path = curves.polyline_samples(a.points, closed)
    else:
        closed, name = False, "die Kurve"
        path = curves.samples(a.nodes)
    if a.side == "right":
        path = curves.reverse(path)
    contours: list[Contour] = []
    warnings: list[str] = []
    if not path:
        return _Block([], [], [], [f"{name[0].upper()}{name[1:]} hat keine Länge."])
    for i, text in enumerate(_split_lines(spec.text)):
        glyphs = setter.line(text)
        ink = geometry.bounds([c for g in glyphs for c in g.contours])
        if ink is None:
            continue
        line = curves.SampledPath(path, a.offset_mm - i * setter.pitch, closed)
        width = ink[2] - ink[0] + 2 * setter.bold
        free = line.length - width
        if closed:  # der Text beginnt, sitzt mittig oder endet am Startpunkt
            begin = line.from_guide(-a.start_mm if a.side == "right" else a.start_mm)
            start = begin - {"left": 0.0, "center": width / 2, "right": width}[spec.align]
        else:
            start = a.start_mm + {"left": 0.0, "center": free / 2, "right": free}[spec.align]
        start += setter.indent(text, spec.align)
        if free < -0.01:
            warnings.append(
                f"„{text.strip()}“ ist länger als {name} ({_num(width)} von {_num(line.length)} mm)."
            )
        elif not closed and (start < -0.01 or start > free + 0.01):
            warnings.append(f"„{text.strip()}“ ragt über das Ende der Leitlinie hinaus.")
        middle = (ink[0] + ink[2]) / 2
        bent, overlap = _bend_line(setter, glyphs, start + width / 2 - middle, line)
        contours += bent
        if overlap and free >= -0.01:
            warnings.append(_overlap_warning(text))
    return _Block(geometry.union(contours), [], setter.missing, warnings)


def _weed_lines(spec: TextSpec, block: _Block, box) -> tuple[list[Contour], int]:
    """Waagerechte Linien zwischen Zeilen, senkrechte zwischen Wörtern."""
    if not block.rows or not (spec.weed_lines_rows or spec.weed_lines_words):
        return [], 0  # Entgitterlinien gibt es nur bei geradem Text
    left, bottom, right, top = box
    rows = [r for r in block.rows if r]
    extents = [geometry.bounds([c for w in row for c in w]) for row in rows]
    # Trennhöhen zwischen den Zeilen, außen der Rand des Felds
    between = [(a[1] + b[3]) / 2 for a, b in zip(extents, extents[1:], strict=False)]
    edges = [top, *between, bottom]

    candidates: list[Contour] = []
    if spec.weed_lines_rows:
        candidates += [[(left, y), (right, y)] for y in between]
    if spec.weed_lines_words:
        for i, row in enumerate(rows):
            spans = [geometry.bounds(w) for w in row]
            for a, b in zip(spans, spans[1:], strict=False):
                x = (a[2] + b[0]) / 2
                candidates.append([(x, edges[i]), (x, edges[i + 1])])

    c = WEED_CLEARANCE_MM
    lines = []
    for p, q in candidates:
        x0, x1 = sorted((p[0], q[0]))
        y0, y1 = sorted((p[1], q[1]))
        if not geometry.rect_hits(block.contours, x0 - c, y0 - c, x1 + c, y1 + c):
            lines.append([p, q])
    return lines, len(candidates) - len(lines)
