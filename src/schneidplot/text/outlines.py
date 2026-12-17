"""Glyphen-Umrisse als Konturen in mm, Kurven in Linienstücke zerlegt."""

from __future__ import annotations

import math

from fontTools.pens.basePen import BasePen

from schneidplot.text.fonts import LoadedFont
from schneidplot.text.geometry import Contour

CURVE_TOLERANCE_MM = 0.02  # größte Abweichung der Linienstücke von der Kurve
ITALIC_SHEAR = math.tan(math.radians(12))
BOLD_OFFSET = 0.03  # künstlich fett: Offset je Seite, Anteil an der Versalhöhe


class _FlattenPen(BasePen):
    def __init__(self, glyph_set, scale: float, dx: float, dy: float, shear: float, segment_mm: float):
        super().__init__(glyph_set)
        self.contours: list[Contour] = []
        self._scale, self._dx, self._dy, self._shear = scale, dx, dy, shear
        self._segment = segment_mm
        self._current: Contour = []

    def _map(self, p) -> tuple[float, float]:
        y = p[1] * self._scale
        return p[0] * self._scale + y * self._shear + self._dx, y + self._dy

    def _moveTo(self, p):
        self._finish()
        self._current = [self._map(p)]

    def _lineTo(self, p):
        self._current.append(self._map(p))

    def _qCurveToOne(self, p1, p2):
        a, b, c = self._current[-1], self._map(p1), self._map(p2)
        bend = math.hypot(a[0] - 2 * b[0] + c[0], a[1] - 2 * b[1] + c[1])
        n = self._steps((a, b, c), bend / 4)
        for i in range(1, n):
            t = i / n
            u = 1 - t
            k0, k1, k2 = u * u, 2 * u * t, t * t
            self._current.append((k0 * a[0] + k1 * b[0] + k2 * c[0], k0 * a[1] + k1 * b[1] + k2 * c[1]))
        self._current.append(c)

    def _curveToOne(self, p1, p2, p3):
        a, b, c, d = self._current[-1], self._map(p1), self._map(p2), self._map(p3)
        bend = max(
            math.hypot(a[0] - 2 * b[0] + c[0], a[1] - 2 * b[1] + c[1]),
            math.hypot(b[0] - 2 * c[0] + d[0], b[1] - 2 * c[1] + d[1]),
        )
        n = self._steps((a, b, c, d), bend * 0.75)
        for i in range(1, n):
            t = i / n
            u = 1 - t
            k0, k1, k2, k3 = u**3, 3 * u * u * t, 3 * u * t * t, t**3
            self._current.append(
                (
                    k0 * a[0] + k1 * b[0] + k2 * c[0] + k3 * d[0],
                    k0 * a[1] + k1 * b[1] + k2 * c[1] + k3 * d[1],
                )
            )
        self._current.append(d)

    def _steps(self, polygon, deviation: float) -> int:
        """Teilungen nach Länge (Kontrollpolygon) und Abweichung (fällt mit 1/n²)."""
        length = sum(math.dist(p, q) for p, q in zip(polygon, polygon[1:], strict=False))
        return max(1, math.ceil(length / self._segment), math.ceil(math.sqrt(deviation / CURVE_TOLERANCE_MM)))

    def _closePath(self):
        self._finish()

    def _endPath(self):
        self._finish()

    def _finish(self):
        if len(self._current) > 1 and self._current[0] == self._current[-1]:
            self._current.pop()
        if len(self._current) >= 3:
            self.contours.append(self._current)
        self._current = []


def glyph_contours(
    font: LoadedFont,
    name: str,
    scale: float,
    dx: float = 0.0,
    dy: float = 0.0,
    *,
    shear: float = 0.0,
    segment_mm: float = 0.5,
) -> list[Contour]:
    """Umriss eines Glyphs, skaliert (mm je Schrifteinheit) und verschoben (mm)."""
    pen = _FlattenPen(font.glyph_set, scale, dx, dy, shear, segment_mm)
    font.glyph_set[name].draw(pen)
    return pen.contours
