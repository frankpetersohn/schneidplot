"""
Freie Kurven als Grundlinie: kubische Bézier-Ketten und Linienzüge aus Motiven.

Alle Funktionen sind ohne Qt. Knoten sind unveränderlich, Bearbeitungen liefern eine
neue Knotenliste. Koordinaten in mm im Textsystem (x nach rechts, y nach oben).
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import replace

from schneidplot.text.geometry import Contour
from schneidplot.text.spec import BezierNode

Nodes = tuple[BezierNode, ...]
Sample = tuple[float, float, float, float]  # Punkt und Laufrichtung (Einheitsvektor)

SAMPLE_MM = 0.2  # Abstand der Stützstellen für Bogenlänge und Tangente
CORNER_DEG = 30.0  # ab diesem Knick ist ein Punkt eines Linienzugs eine Ecke, sonst Teil einer Rundung
BLEND_MM = 1.0  # so weit vor einem Punkt beginnt auf langen Strecken die Drehung


# --------------------------------------------------------------------------- #
# Auswerten
# --------------------------------------------------------------------------- #


def controls(a: BezierNode, b: BezierNode):
    """Die vier Kontrollpunkte des Kurvenstücks zwischen zwei Knoten."""
    return (a.x, a.y), (a.x + a.out_dx, a.y + a.out_dy), (b.x + b.in_dx, b.y + b.in_dy), (b.x, b.y)


def point(c, t: float) -> tuple[float, float]:
    u = 1 - t
    k = (u**3, 3 * u * u * t, 3 * u * t * t, t**3)
    return sum(w * p[0] for w, p in zip(k, c, strict=True)), sum(w * p[1] for w, p in zip(k, c, strict=True))


def _direction(c, t: float) -> tuple[float, float] | None:
    """Tangente als Einheitsvektor. Ohne Anfasser ist die Ableitung am Knoten 0."""
    for v in (t, min(max(t, 1e-3), 1 - 1e-3)):
        u = 1 - v
        k = (3 * u * u, 6 * u * v, 3 * v * v)
        dx = sum(w * (q[0] - p[0]) for w, p, q in zip(k, c, c[1:], strict=False))
        dy = sum(w * (q[1] - p[1]) for w, p, q in zip(k, c, c[1:], strict=False))
        length = math.hypot(dx, dy)
        if length > 1e-6:
            return dx / length, dy / length
    return None


def _polygon_length(c) -> float:
    return sum(math.dist(p, q) for p, q in zip(c, c[1:], strict=False))


def samples(nodes: Sequence[BezierNode]) -> list[Sample]:
    """Dichte Stützstellen. An Ecken steht der Punkt zweimal, mit beiden Richtungen."""
    out: list[Sample] = []
    for a, b in zip(nodes, nodes[1:], strict=False):
        c = controls(a, b)
        n = max(16, math.ceil(_polygon_length(c) / SAMPLE_MM))
        for i in range(n + 1):
            d = _direction(c, i / n)
            if d is None:
                continue  # Knoten liegen aufeinander
            s = (*point(c, i / n), *d)
            if not out or s != out[-1]:
                out.append(s)
    return out


def polyline_samples(points: Sequence[tuple[float, float]], closed: bool) -> list[Sample]:
    """
    Stützstellen eines Linienzugs. Importierte Rundungen bestehen aus kurzen Strecken, dort
    wird die Richtung gemittelt, damit die Buchstaben nicht springen. Echte Ecken bleiben.
    """
    pts = [p for i, p in enumerate(points) if i == 0 or math.dist(p, points[i - 1]) > 1e-4]
    if closed and len(pts) > 1 and math.dist(pts[0], pts[-1]) <= 1e-4:
        pts.pop()
    if len(pts) < 2:
        return []
    ends = pts[1:] + pts[:1] if closed else pts[1:]
    edges = []
    for p, q in zip(pts, ends, strict=False):
        length = math.dist(p, q)
        edges.append((length, (q[0] - p[0]) / length, (q[1] - p[1]) / length))

    def vertex(p, before, after) -> list[Sample]:
        """Eine Stützstelle mit mittlerer Richtung, an Ecken zwei."""
        (_, ax, ay), (_, bx, by) = before, after
        if ax * bx + ay * by < math.cos(math.radians(CORNER_DEG)):
            return [(*p, ax, ay), (*p, bx, by)]
        n = math.hypot(ax + bx, ay + by)
        return [(*p, (ax + bx) / n, (ay + by) / n)]

    out = vertex(pts[0], edges[-1], edges[0])[-1:] if closed else [(*pts[0], *edges[0][1:])]
    for i, (p, q, edge) in enumerate(zip(pts, ends, edges, strict=False)):
        length, dx, dy = edge
        blend = min(BLEND_MM, length / 2)
        for s in sorted({blend, length - blend}):
            out.append((p[0] + s * dx, p[1] + s * dy, dx, dy))
        if i + 1 < len(edges) or closed:
            out += vertex(q, edge, edges[(i + 1) % len(edges)])
        else:
            out.append((*q, dx, dy))
    return out


def nearest_on_polyline(
    points: Sequence[tuple[float, float]], closed: bool, x: float, y: float
) -> tuple[float, float]:
    """Nächste Stelle eines Linienzugs: (Bogenlänge, Abstand)."""
    best, best_d, s = 0.0, math.inf, 0.0
    ends = [*points[1:], points[0]] if closed else points[1:]
    for (px, py), (qx, qy) in zip(points, ends, strict=False):
        dx, dy = qx - px, qy - py
        length = math.hypot(dx, dy)
        t = 0.0
        if length > 0:
            t = min(1.0, max(0.0, ((x - px) * dx + (y - py) * dy) / length**2))
        d = math.hypot(px + t * dx - x, py + t * dy - y)
        if d < best_d:
            best, best_d = s + t * length, d
        s += length
    return best, best_d


def clockwise(points: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """Geschlossenen Linienzug im Uhrzeigersinn durchlaufen, dann liegt außen links."""
    area = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(points, [*points[1:], points[0]], strict=True))
    return [points[0], *reversed(points[1:])] if area > 0 else list(points)


def crossing(points: Sequence[tuple[float, float]], top: bool) -> float:
    """Bogenlänge der obersten (untersten) Stelle über der Mitte eines geschlossenen Linienzugs."""
    xs = [p[0] for p in points]
    cx = (min(xs) + max(xs)) / 2
    best, s = None, 0.0
    for p, q in zip(points, [*points[1:], points[0]], strict=True):
        length = math.dist(p, q)
        if p[0] != q[0] and min(p[0], q[0]) <= cx <= max(p[0], q[0]):
            t = (cx - p[0]) / (q[0] - p[0])
            y = p[1] + t * (q[1] - p[1])
            if best is None or (y > best[0]) == top and y != best[0]:
                best = y, s + t * length
        s += length
    return best[1] if best else 0.0


def flatten(nodes: Sequence[BezierNode], segment_mm: float = 0.5, tolerance_mm: float = 0.02) -> Contour:
    """Offener Linienzug zum Zeichnen und Schneiden."""
    out: Contour = [(nodes[0].x, nodes[0].y)]
    for a, b in zip(nodes, nodes[1:], strict=False):
        c = controls(a, b)
        bend = max(
            math.hypot(c[i][0] - 2 * c[i + 1][0] + c[i + 2][0], c[i][1] - 2 * c[i + 1][1] + c[i + 2][1])
            for i in (0, 1)
        )
        n = max(
            1, math.ceil(_polygon_length(c) / segment_mm), math.ceil(math.sqrt(0.75 * bend / tolerance_mm))
        )
        out += [point(c, i / n) for i in range(1, n + 1)]
    return out


def reverse(path: list[Sample]) -> list[Sample]:
    return [(x, y, -dx, -dy) for x, y, dx, dy in reversed(path)]


class SampledPath:
    """
    Grundlinie im Abstand 'offset' zur Leitlinie. Die Bogenlänge wird auf der Grundlinie
    selbst gemessen, damit die Buchstabenabstände auch in Krümmungen stimmen.
    Geschlossene Pfade laufen über den Anfang hinweg weiter.
    """

    def __init__(self, path: list[Sample], offset: float = 0.0, closed: bool = False):
        self.closed = closed
        self._guide = [0.0]  # Bogenlänge auf der Leitlinie
        for p, q in zip(path, path[1:], strict=False):
            self._guide.append(self._guide[-1] + math.dist(p[:2], q[:2]))
        self._samples = [(x - dy * offset, y + dx * offset, dx, dy) for x, y, dx, dy in path]
        self._s = [0.0]
        for p, q in zip(self._samples, self._samples[1:], strict=False):
            self._s.append(self._s[-1] + math.dist(p[:2], q[:2]))

    @property
    def length(self) -> float:
        return self._s[-1]

    def from_guide(self, g: float) -> float:
        """Bogenlänge auf der Grundlinie zur Bogenlänge 'g' auf der Leitlinie."""
        total = self._guide[-1]
        g = g % total if self.closed else min(max(g, 0.0), total)
        i = min(bisect_right(self._guide, g), len(self._guide) - 1) - 1
        step = self._guide[i + 1] - self._guide[i]
        t = (g - self._guide[i]) / step if step else 0.0
        return self._s[i] + t * (self._s[i + 1] - self._s[i])

    def at(self, s: float) -> Sample:
        """Punkt und Richtung. Vor dem Anfang und nach dem Ende geht es gerade weiter."""
        if self.closed and self.length:
            s %= self.length
        first, last = self._samples[0], self._samples[-1]
        if s <= 0:
            return first[0] + s * first[2], first[1] + s * first[3], first[2], first[3]
        if s >= self.length:
            rest = s - self.length
            return last[0] + rest * last[2], last[1] + rest * last[3], last[2], last[3]
        i = bisect_right(self._s, s) - 1
        p, q = self._samples[i], self._samples[i + 1]
        t = (s - self._s[i]) / (self._s[i + 1] - self._s[i])
        x, y, dx, dy = (a + (b - a) * t for a, b in zip(p, q, strict=True))
        length = math.hypot(dx, dy)
        if length < 1e-6:  # Kehrtwende
            return x, y, p[2], p[3]
        return x, y, dx / length, dy / length


def nearest(nodes: Sequence[BezierNode], x: float, y: float) -> tuple[int, float, float]:
    """Nächste Stelle der Kurve: (Kurvenstück, t, Abstand)."""
    best = (0, 0.0, math.inf)
    for i, (a, b) in enumerate(zip(nodes, nodes[1:], strict=False)):
        c = controls(a, b)
        n = 64
        t = min((k / n for k in range(n + 1)), key=lambda v: math.dist(point(c, v), (x, y)))
        step = 1 / n
        while step > 1e-5:  # um die beste Stelle herum verfeinern
            step /= 2
            t = min((max(0.0, t - step), t, min(1.0, t + step)), key=lambda v: math.dist(point(c, v), (x, y)))
        d = math.dist(point(c, t), (x, y))
        if d < best[2]:
            best = (i, t, d)
    return best


# --------------------------------------------------------------------------- #
# Bearbeiten
# --------------------------------------------------------------------------- #


def default_curve(width: float) -> Nodes:
    """Flacher Bogen als Ausgangspunkt, beginnt am Ausrichtungspunkt."""
    return (
        BezierNode(0, 0, 0, 0, width * 0.3, width * 0.15),
        BezierNode(width, 0, -width * 0.3, width * 0.15, 0, 0),
    )


def _set(nodes: Nodes, i: int, node: BezierNode) -> Nodes:
    return (*nodes[:i], node, *nodes[i + 1 :])


def move_node(nodes: Nodes, i: int, x: float, y: float) -> Nodes:
    """Knoten samt Anfassern verschieben."""
    return _set(nodes, i, replace(nodes[i], x=x, y=y))


def move_handle(
    nodes: Nodes, i: int, outgoing: bool, x: float, y: float, break_corner: bool = False
) -> Nodes:
    """
    Anfasser auf (x, y) ziehen. Der gegenüberliegende dreht sich mit und behält seine
    Länge, außer der Knoten ist eine Ecke oder wird mit 'break_corner' dazu gemacht.
    """
    n = nodes[i]
    dx, dy = x - n.x, y - n.y
    corner = n.corner or break_corner
    ox, oy = (n.in_dx, n.in_dy) if outgoing else (n.out_dx, n.out_dy)
    length, other = math.hypot(dx, dy), math.hypot(ox, oy)
    if not corner and length > 1e-6:
        ox, oy = -dx / length * other, -dy / length * other
    if outgoing:
        return _set(nodes, i, BezierNode(n.x, n.y, ox, oy, dx, dy, corner))
    return _set(nodes, i, BezierNode(n.x, n.y, dx, dy, ox, oy, corner))


def pull_handles(nodes: Nodes, i: int, x: float, y: float) -> Nodes:
    """Beide Anfasser symmetrisch aus dem Knoten ziehen, er wird dadurch glatt."""
    n = nodes[i]
    dx, dy = x - n.x, y - n.y
    return _set(nodes, i, BezierNode(n.x, n.y, -dx, -dy, dx, dy))


def insert_node(nodes: Nodes, segment: int, t: float) -> Nodes:
    """Knoten einfügen, ohne die Form der Kurve zu ändern (de Casteljau)."""
    a, b = nodes[segment], nodes[segment + 1]
    p0, p1, p2, p3 = controls(a, b)

    def mix(p, q):
        return p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t

    q0, q1, q2 = mix(p0, p1), mix(p1, p2), mix(p2, p3)
    r0, r1 = mix(q0, q1), mix(q1, q2)
    m = mix(r0, r1)
    return (
        *nodes[:segment],
        replace(a, out_dx=q0[0] - p0[0], out_dy=q0[1] - p0[1]),
        BezierNode(*m, r0[0] - m[0], r0[1] - m[1], r1[0] - m[0], r1[1] - m[1]),
        replace(b, in_dx=q2[0] - p3[0], in_dy=q2[1] - p3[1]),
        *nodes[segment + 2 :],
    )


def delete_node(nodes: Nodes, i: int) -> Nodes:
    """Knoten entfernen. Zwei Knoten bleiben immer übrig."""
    return nodes if len(nodes) <= 2 else (*nodes[:i], *nodes[i + 1 :])
