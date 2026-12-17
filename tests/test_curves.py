"""Tests für Bézierkurven und Text entlang einer Kurve."""

import json
import math

import pytest

from schneidplot import plotcore
from schneidplot.text import curves
from schneidplot.text.geometry import CirclePath
from schneidplot.text.layout import layout_text
from schneidplot.text.spec import ArcArrangement, BezierArrangement, BezierNode, FontRef, TextSpec

SANS = FontRef("Fira Sans", "Regular")
K = 0.5522847498  # Kreisnäherung durch Bézierkurven

LINE = (BezierNode(0, 0), BezierNode(100, 0))
S_CURVE = (BezierNode(0, 0, 0, 0, 40, 60), BezierNode(150, 0, -40, -60, 0, 0))


def half_circle(r):
    """Oberer Halbkreis von links nach rechts um (0,0)."""
    return (
        BezierNode(-r, 0, 0, 0, 0, K * r),
        BezierNode(0, r, -K * r, 0, K * r, 0),
        BezierNode(r, 0, 0, K * r, 0, 0),
    )


def path(nodes, offset=0.0):
    return curves.SampledPath(curves.samples(nodes), offset)


@pytest.fixture
def layout(font_index):
    def run(text, nodes, *, side="left", start=0.0, offset=0.0, **kw):
        kw.setdefault("cap_height_mm", 10)
        a = BezierArrangement(nodes, side=side, start_mm=start, offset_mm=offset)
        return layout_text(TextSpec(text, SANS, arrangement=a, **kw), font_index.find(SANS))

    return run


def text_points(result):
    """Konturen zurück in Textkoordinaten (rechts, oben, ab Ausrichtungspunkt)."""
    ax, ay = result.anchor
    return [[(ay - y, x - ax) for x, y in pts[:-1]] for pts, _ in result.polylines]


def center(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return sum(xs) / len(xs), sum(ys) / len(ys)


# --- Auswertung ------------------------------------------------------------ #


def test_arc_length():
    assert path(LINE).length == pytest.approx(100)
    assert path(half_circle(50)).length == pytest.approx(math.pi * 50, rel=3e-4)
    # auf der parallelen Grundlinie gemessen
    assert path(half_circle(50), 10).length == pytest.approx(math.pi * 60, rel=1e-3)
    assert path(half_circle(50), -10).length == pytest.approx(math.pi * 40, rel=1e-3)


def test_position_and_tangent():
    p = path(half_circle(50))
    circle = CirclePath(50)
    for s in (0, 20, 78, 120, p.length):
        assert p.at(s) == pytest.approx(circle.at(s - p.length / 2), abs=0.05)


def test_continues_straight_beyond_the_ends():
    p = path(LINE)
    assert p.at(-5) == pytest.approx((-5, 0, 1, 0))
    assert p.at(107) == pytest.approx((107, 0, 1, 0))


def test_reverse():
    p = curves.SampledPath(curves.reverse(curves.samples(LINE)))
    assert p.at(10) == pytest.approx((90, 0, -1, 0))


def test_flatten_stays_on_curve():
    points = curves.flatten(half_circle(50), segment_mm=100)
    for a, b in zip(points, points[1:], strict=False):
        assert math.hypot((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) == pytest.approx(50, abs=0.035)


def test_corner_turns_between_segments():
    corner = (BezierNode(0, 0), BezierNode(50, 0), BezierNode(50, -50))
    p = path(corner)
    assert p.length == pytest.approx(100)
    assert p.at(25)[2:] == pytest.approx((1, 0))
    assert p.at(75)[2:] == pytest.approx((0, -1))


def test_coincident_nodes():
    assert curves.samples((BezierNode(1, 1), BezierNode(1, 1))) == []


# --- Bearbeiten ------------------------------------------------------------ #


@pytest.mark.parametrize("t", [0.1, 0.5, 0.83])
def test_insert_keeps_shape(t):
    nodes = half_circle(50)
    more = curves.insert_node(nodes, 1, t)
    assert len(more) == 4
    a, b = path(nodes), path(more)
    assert b.length == pytest.approx(a.length, abs=1e-3)
    for s in range(0, 157, 13):
        assert b.at(s) == pytest.approx(a.at(s), abs=1e-3)


def test_delete_changes_shape():
    nodes = half_circle(50)
    less = curves.delete_node(nodes, 1)
    assert less == (nodes[0], nodes[2])
    assert path(less).length < path(nodes).length - 5
    assert curves.delete_node(less, 0) == less  # zwei Knoten bleiben


def test_nearest():
    nodes = half_circle(50)
    segment, t, distance = curves.nearest(nodes, 60 * math.sin(0.5), 60 * math.cos(0.5))
    assert segment == 1
    assert distance == pytest.approx(10, abs=0.05)
    x, y = curves.point(curves.controls(nodes[1], nodes[2]), t)
    assert math.atan2(x, y) == pytest.approx(0.5, abs=1e-3)


def test_handles_smooth_and_corner():
    nodes = (BezierNode(0, 0), BezierNode(50, 0, -10, 0, 20, 0), BezierNode(100, 0))
    smooth = curves.move_handle(nodes, 1, True, 50, 30)[1]
    assert (smooth.out_dx, smooth.out_dy) == (0, 30)
    assert (smooth.in_dx, smooth.in_dy) == pytest.approx((0, -10))  # dreht mit, Länge bleibt
    corner = curves.move_handle(nodes, 1, True, 50, 30, break_corner=True)
    assert corner[1].corner and (corner[1].in_dx, corner[1].in_dy) == (-10, 0)
    again = curves.move_handle(corner, 1, False, 45, 5)[1]  # bleibt auch ohne Alt eine Ecke
    assert (again.out_dx, again.out_dy) == (0, 30)
    pulled = curves.pull_handles(corner, 1, 57, 0)[1]
    assert not pulled.corner and (pulled.in_dx, pulled.out_dx) == (-7, 7)


# --- Text auf der Kurve ---------------------------------------------------- #


def test_straight_line_equals_straight_text(layout, font_index):
    curve = layout("Raum 1.07", LINE)
    straight = layout_text(TextSpec("Raum 1.07", SANS, cap_height_mm=10), font_index.find(SANS))
    assert curve.anchor == pytest.approx(straight.anchor, abs=0.01)
    assert plotcore.bbox(curve.polylines) == pytest.approx(plotcore.bbox(straight.polylines), abs=0.01)


def test_half_circle_equals_arc(layout, font_index):
    """Dieselbe Geometrie wie „Bogen“ aus Phase 2."""
    for offset in (0, 4):
        curve = layout("Schule", half_circle(50), align="center", offset=offset)
        arc = layout_text(
            TextSpec("Schule", SANS, cap_height_mm=10, arrangement=ArcArrangement(offset_mm=offset)),
            font_index.find(SANS),
        )
        for a, b in zip(sorted(text_points(curve)), sorted(text_points(arc)), strict=True):
            assert center(a) == pytest.approx(center(b), abs=0.1)


def test_glyphs_follow_tangent(layout):
    """Jedes I (Rechteck) steht senkrecht auf der Kurve, seine Mitte auf halber Versalhöhe."""
    r = layout("IIIIIIII", S_CURVE, tracking_pct=100)
    p = path(S_CURVE)
    letters = text_points(r)
    assert len(letters) == 8
    for pts in letters:
        long_side = max(zip(pts, pts[1:] + pts[:1], strict=True), key=lambda e: math.dist(*e))
        (x0, y0), (x1, y1) = long_side
        up = ((x1 - x0) / 10, (y1 - y0) / 10)
        cx, cy = center(pts)
        # passende Stelle der Kurve: Fußpunkt = Mitte minus halbe Höhe in Richtung „oben“
        s = min(
            (i * 0.1 for i in range(int(p.length * 10))),
            key=lambda v: abs(math.hypot(p.at(v)[0] - p.at(v)[3] * 5 - cx, p.at(v)[1] + p.at(v)[2] * 5 - cy)),
        )
        x, y, dx, dy = p.at(s)
        assert (x - dy * 5, y + dx * 5) == pytest.approx((cx, cy), abs=0.1)
        assert abs(up[0] * dx + up[1] * dy) < 0.01  # rechtwinklig zur Tangente


def test_start_offset_and_align(layout):
    def left(r):
        return min(p[0] for c in text_points(r) for p in c)

    def right(r):
        return max(p[0] for c in text_points(r) for p in c)

    assert left(layout("HH", LINE)) == pytest.approx(0, abs=0.01)
    assert left(layout("HH", LINE, start=12)) == pytest.approx(12, abs=0.01)
    assert right(layout("HH", LINE, align="right", start=-5)) == pytest.approx(95, abs=0.01)
    r = layout("HH", LINE, align="center")
    assert left(r) + right(r) == pytest.approx(100, abs=0.02)


def test_side(layout):
    def ys(r):
        return [p[1] for c in text_points(r) for p in c]

    above, below = layout("H", LINE), layout("H", LINE, side="right", offset=2)
    assert (min(ys(above)), max(ys(above))) == pytest.approx((0, 10), abs=0.05)
    assert (min(ys(below)), max(ys(below))) == pytest.approx((-12, -2), abs=0.05)


def test_second_line_runs_below(layout):
    r = layout("H\nH", LINE)
    ys = [p[1] for c in text_points(r) for p in c]
    assert max(ys) == pytest.approx(10, abs=0.05) and min(ys) < -5


def test_length_warnings(layout):
    assert layout("HH", LINE).warnings == []
    assert any("länger als die Kurve" in w for w in layout("H" * 20, LINE).warnings)
    assert any("ragt" in w for w in layout("HH", LINE, start=95).warnings)
    assert any("keine Länge" in w for w in layout("H", (BezierNode(0, 0), BezierNode(0, 0))).warnings)


def test_guide(layout):
    plain = layout("HH", S_CURVE, offset=3)
    ((points, closed),) = plain.guides
    assert not closed and len(points) > 100
    assert plain.guides[0] not in plain.all_polylines()
    cut = layout("HH", S_CURVE, offset=3, cut_guide=True)
    assert cut.guides[0] in cut.all_polylines() and cut.warnings == []
    assert plotcore.bbox(cut.all_polylines())[:2] == pytest.approx((0, 0), abs=1e-6)
    assert any("Leitlinie" in w for w in layout("HH", S_CURVE, cut_guide=True).warnings)


def test_empty_text_keeps_guide(layout):
    r = layout("", S_CURVE)
    assert r.all_polylines() == [] and len(r.guides) == 1


# --- Speichern ------------------------------------------------------------- #


def test_roundtrip():
    a = BezierArrangement(curves.move_handle(S_CURVE, 1, True, 160, 20, True), side="right", start_mm=4)
    spec = TextSpec("A", SANS, arrangement=a)
    assert TextSpec.from_dict(json.loads(json.dumps(spec.to_dict()))) == spec


@pytest.mark.parametrize(
    "bad", [{"nodes": []}, {"nodes": [{"x": 0, "y": 0}]}, {"side": "oben"}, {"start_mm": float("nan")}]
)
def test_invalid(bad):
    good = TextSpec("A", SANS, arrangement=BezierArrangement(LINE)).to_dict()
    with pytest.raises(ValueError):
        TextSpec.from_dict({**good, "arrangement": {**good["arrangement"], **bad}})
