"""
Geometrie mit pyclipper: verschmelzen, Kontur-Offset, Prüfungen.

Konturen sind Listen von (x, y) in mm ohne wiederholten Anfangspunkt.
Gerechnet wird ganzzahlig mit 1000 Einheiten pro mm.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pyclipper

Contour = list[tuple[float, float]]

UNITS_PER_MM = 1000
MIN_AREA_MM2 = 0.02  # kleinere Reste vom Verschmelzen fallen weg


def _to_int(contours: list[Contour]) -> list[list[tuple[int, int]]]:
    paths = []
    for c in contours:
        path = [(round(x * UNITS_PER_MM), round(y * UNITS_PER_MM)) for x, y in c]
        if len(path) >= 3 and pyclipper.Area(path) != 0:
            paths.append(path)
    return paths


def _to_mm(paths, min_area: float = 0.0) -> list[Contour]:
    limit = min_area * UNITS_PER_MM**2
    return [
        [(x / UNITS_PER_MM, y / UNITS_PER_MM) for x, y in p] for p in paths if abs(pyclipper.Area(p)) > limit
    ]


def bounds(contours: list[Contour]) -> tuple[float, float, float, float] | None:
    points = [p for c in contours for p in c]
    if not points:
        return None
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _clipper(contours: list[Contour]) -> pyclipper.Pyclipper | None:
    paths = _to_int(contours)
    if not paths:
        return None
    pc = pyclipper.Pyclipper()
    pc.StrictlySimple = True
    pc.AddPaths(paths, pyclipper.PT_SUBJECT, True)
    return pc


def union(contours: list[Contour]) -> list[Contour]:
    """Verschmilzt überlappende Konturen (NonZero). Löcher bleiben erhalten."""
    pc = _clipper(contours)
    if pc is None:
        return []
    result = pc.Execute(pyclipper.CT_UNION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)
    return _to_mm(result, MIN_AREA_MM2)


def components(contours: list[Contour]) -> list[list[Contour]]:
    """Zerlegt in zusammenhängende Teile, jeweils Außenkontur plus Löcher."""
    pc = _clipper(contours)
    if pc is None:
        return []
    tree = pc.Execute2(pyclipper.CT_UNION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)
    result = []

    def visit(node):
        for child in node.Childs:
            if not child.IsHole:
                result.append(_to_mm([child.Contour, *(hole.Contour for hole in child.Childs)]))
            visit(child)

    visit(tree)
    return result


def offset(contours: list[Contour], delta_mm: float) -> list[Contour]:
    """Vergrößert (+) oder verkleinert (-) die Flächen mit runden Ecken."""
    paths = _to_int(contours)
    if not paths:
        return []
    po = pyclipper.PyclipperOffset(2.0, 0.005 * UNITS_PER_MM)
    po.AddPaths(paths, pyclipper.JT_ROUND, pyclipper.ET_CLOSEDPOLYGON)
    return _to_mm(po.Execute(delta_mm * UNITS_PER_MM))


def line_area(points: Contour, half_width_mm: float) -> list[Contour]:
    """Fläche um einen offenen Linienzug herum."""
    po = pyclipper.PyclipperOffset(2.0, 0.005 * UNITS_PER_MM)
    path = [(round(x * UNITS_PER_MM), round(y * UNITS_PER_MM)) for x, y in points]
    po.AddPath(path, pyclipper.JT_ROUND, pyclipper.ET_OPENROUND)
    return _to_mm(po.Execute(half_width_mm * UNITS_PER_MM))


def has_thin_strokes(contours: list[Contour], min_stroke_mm: float) -> bool:
    """
    Prüft per negativem Offset um die halbe Mindeststärke, ob ein Teil verschwindet,
    zerfällt (Haarlinie in der Mitte) oder deutlich kürzer wird (Haarlinie am Ende).
    """
    half = min_stroke_mm / 2
    if half <= 0:
        return False
    # Für die Prüfung reicht eine gröbere Kontur, das spart bei rauen Schriften viel Zeit
    coarse = pyclipper.CleanPolygons(_to_int(contours), 0.05 * min_stroke_mm * UNITS_PER_MM)
    for part in components(_to_mm(coarse)):
        inner = offset(part, -half)
        if len(components(inner)) != 1:
            return True
        a, b = bounds(part), bounds(offset(inner, half))
        # Spitze Ecken werden beim Offset immer etwas gekürzt, daher die Toleranz
        if b is None or any(abs(p - q) > 3 * min_stroke_mm for p, q in zip(a, b, strict=True)):
            return True
    return False


def measure(contours: list[Contour]) -> tuple[float, int]:
    """Fläche (Löcher abgezogen) und Anzahl der getrennten Teile verschmolzener Konturen."""
    areas = [
        sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(c, c[1:] + c[:1], strict=True)) / 2 for c in contours
    ]
    total = sum(areas)  # Löcher laufen andersherum als Außenkonturen
    return abs(total), sum(1 for a in areas if a * total > 0)


def rect_hits(contours: list[Contour], x0: float, y0: float, x1: float, y1: float) -> bool:
    """Liegt ein Teil der gefüllten Konturen in diesem Rechteck?"""
    return area_hits(contours, [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]])


def area_hits(contours: list[Contour], area: list[Contour]) -> bool:
    """Überschneiden sich die gefüllten Konturen mit der Fläche 'area'?"""
    pc = _clipper(contours)
    clip = _to_int(area)
    if pc is None or not clip:
        return False
    pc.AddPaths(clip, pyclipper.PT_CLIP, True)
    return bool(pc.Execute(pyclipper.CT_INTERSECTION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO))


# --------------------------------------------------------------------------- #
# Pfade für Text
# --------------------------------------------------------------------------- #


def circle(radius: float, segment_mm: float = 0.5, tolerance_mm: float = 0.02) -> Contour:
    """Kreis um (0,0), gegen den Uhrzeigersinn, in Linienstücke zerlegt."""
    by_length = 2 * math.pi * radius / segment_mm
    by_deviation = math.pi / math.acos(max(0.0, 1 - tolerance_mm / radius))
    n = max(12, math.ceil(by_length), math.ceil(by_deviation))
    return [
        (radius * math.cos(2 * math.pi * i / n), radius * math.sin(2 * math.pi * i / n)) for i in range(n)
    ]


@dataclass(frozen=True)
class CirclePath:
    """
    Grundlinie auf einem Kreis um (0,0). Außen läuft der Text im Uhrzeigersinn, innen
    dagegen. 's' ist die Bogenlänge ab der Textmitte, 'angle_deg' deren Lage (0 = oben,
    im Uhrzeigersinn).
    """

    radius: float
    angle_deg: float = 0.0
    inside: bool = False

    @property
    def length(self) -> float:
        return 2 * math.pi * self.radius

    def at(self, s: float) -> tuple[float, float, float, float]:
        """Punkt und Laufrichtung (x, y, dx, dy) bei der Bogenlänge s."""
        a = math.radians(self.angle_deg) + (-s if self.inside else s) / self.radius
        sin, cos = math.sin(a), math.cos(a)
        direction = (-cos, sin) if self.inside else (cos, -sin)
        return self.radius * sin, self.radius * cos, *direction


def bend(contours: list[Contour], pivot: float, s: float, path) -> list[Contour]:
    """
    Setzt ein Glyph auf den Pfad (CirclePath oder SampledPath): Der Punkt 'pivot' auf der Grundlinie (y = 0) kommt an die
    Bogenlänge s, das Glyph dreht sich als Ganzes in die Tangente.
    """
    px, py, dx, dy = path.at(s)
    return [
        [(px + (x - pivot) * dx - y * dy, py + (x - pivot) * dy + y * dx) for x, y in c] for c in contours
    ]
