"""
TextSpec -> Polylinien in mm.

Gerechnet wird in Textkoordinaten (x nach rechts, y nach oben, Ursprung = Grundlinie
der ersten Zeile am Ausrichtungspunkt). Am Schluss wird wie bei load_svg in
Plotterachsen gedreht: Text oben -> Plotter +X, Text rechts -> Plotter -Y.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from schneidplot.plotcore import Polyline
from schneidplot.text import geometry, outlines
from schneidplot.text.fonts import FontFace, LoadedFont, load_font
from schneidplot.text.geometry import Contour
from schneidplot.text.shaping import shape_line
from schneidplot.text.spec import TextSpec

WEED_CLEARANCE_MM = 0.5  # Mindestabstand der Entgitterlinien zu den Buchstaben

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
    guides: list[Polyline] = field(default_factory=list)  # Leitlinien, ab Phase 2
    anchor: tuple[float, float] = (0.0, 0.0)  # Ausrichtungspunkt auf der 1. Grundlinie
    cap_height_mm: float = 0.0  # nach dem Einpassen
    warnings: list[str] = field(default_factory=list)

    def all_polylines(self) -> list[Polyline]:
        return self.polylines + self.weed_lines + ([self.frame] if self.frame else [])


@dataclass
class _Block:
    contours: list[Contour]  # verschmolzen
    rows: list[list[list[Contour]]]  # Zeile -> Wort -> Konturen (unverschmolzen)
    missing: list[str]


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
        block = _set_block(spec, font, cap, segment_mm, kerning)
        if spec.fit_width_mm and block.contours:
            # Alles skaliert mit der Versalhöhe. Die zweite Runde gleicht nur noch aus,
            # dass Kurven je nach Größe anders zerlegt werden.
            for _ in range(2):
                x0, _, x1, _ = geometry.bounds(block.contours)
                cap *= spec.fit_width_mm / (x1 - x0)
                block = _set_block(spec, font, cap, segment_mm, kerning)

    warnings = []
    if block.missing:
        chars = " ".join(f"„{c}“" for c in block.missing)
        warnings.append(f"Nicht in der Schrift enthalten, wird nicht geschnitten: {chars}")
    if not block.contours:
        return TextLayout(cap_height_mm=cap, warnings=warnings)
    if cap < limits.min_cap_height_mm:
        warnings.append(
            f"Versalhöhe {_num(cap)} mm ist kleiner als {_num(limits.min_cap_height_mm)} mm, "
            "das lässt sich schlecht entgittern."
        )
    if geometry.has_thin_strokes(block.contours, limits.min_stroke_mm):
        warnings.append(
            f"Striche dünner als {_num(limits.min_stroke_mm)} mm, sie können beim Entgittern reißen."
        )

    box = geometry.bounds(block.contours)
    frame = None
    if spec.weed_frame:
        m = spec.weed_frame_margin_mm
        box = (box[0] - m, box[1] - m, box[2] + m, box[3] + m)
        x0, y0, x1, y1 = box
        frame = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    lines, skipped = _weed_lines(spec, block, box)
    if skipped:
        warnings.append(f"{skipped} Entgitterlinie(n) weggelassen, zu wenig Platz zwischen den Buchstaben.")

    # in Plotterachsen drehen, linke untere Ecke = (0,0)
    _, y0, x1, _ = box

    def plotter(p: tuple[float, float]) -> tuple[float, float]:
        return round(p[1] - y0, 4), round(x1 - p[0], 4)

    def closed(c: Contour) -> Polyline:
        pts = [plotter(p) for p in c]
        return pts + pts[:1], True

    return TextLayout(
        polylines=[closed(c) for c in block.contours],
        weed_lines=[([plotter(p) for p in line], False) for line in lines],
        frame=closed(frame) if frame else None,
        anchor=plotter((0.0, 0.0)),
        cap_height_mm=cap,
        warnings=warnings,
    )


def _num(v: float) -> str:
    return f"{v:.1f}".replace(".", ",")


def _set_block(spec: TextSpec, font: LoadedFont, cap: float, segment_mm: float, kerning: bool) -> _Block:
    """Setzt alle Zeilen bei der Versalhöhe 'cap'."""
    # Künstlich fett macht das H oben und unten dicker. Das wird vorher abgezogen.
    bold = outlines.BOLD_OFFSET * cap if spec.synthetic_bold else 0.0
    scale = (cap - 2 * bold) / font.cap_height_units
    pitch = cap / font.cap_height_units * font.line_height_units * spec.line_spacing_pct / 100
    shear = outlines.ITALIC_SHEAR if spec.synthetic_italic else 0.0
    tracking = spec.tracking_pct / 100 * cap / scale

    rows: list[list[list[Contour]]] = []
    missing: list[str] = []
    shapes: dict[str, list[Contour]] = {}  # jeden Buchstaben nur einmal zerlegen
    text = spec.text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
    for number, line in enumerate(text.split("\n")):
        glyphs, absent = shape_line(font, line, kerning=kerning, tracking_units=tracking)
        missing += [c for c in absent if c not in missing]
        baseline = bold - number * pitch
        words: dict[int, list[Contour]] = {}
        extra = 0.0  # zusätzlicher Vorschub durch künstlich fett
        for g in glyphs:
            if g.name not in shapes:
                shapes[g.name] = outlines.glyph_contours(
                    font, g.name, scale, shear=shear, segment_mm=segment_mm
                )
            dx, dy = g.x * scale + extra, baseline + g.y * scale
            contours = [[(x + dx, y + dy) for x, y in c] for c in shapes[g.name]]
            if g.advance:
                extra += 2 * bold
            if contours:
                word = len(line[: g.cluster + 1].split())
                words.setdefault(word, []).extend(contours)
        row = [words[k] for k in sorted(words)]
        if bold:
            row = [geometry.offset(geometry.union(w), bold) for w in row]
        ink = geometry.bounds([c for w in row for c in w])
        if ink is None:
            rows.append([])
            continue
        # Ausrichtung an der sichtbaren Kante
        shift = {"left": -ink[0], "center": -(ink[0] + ink[2]) / 2, "right": -ink[2]}[spec.align]
        rows.append([[[(x + shift, y) for x, y in c] for c in w] for w in row])

    return _Block(geometry.union([c for row in rows for w in row for c in w]), rows, missing)


def _weed_lines(spec: TextSpec, block: _Block, box) -> tuple[list[Contour], int]:
    """Waagerechte Linien zwischen Zeilen, senkrechte zwischen Wörtern."""
    if not (spec.weed_lines_rows or spec.weed_lines_words):
        return [], 0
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
