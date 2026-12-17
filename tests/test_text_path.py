"""Tests für Text entlang einer Kontur aus einem Motiv."""

import json
import math

import pytest

from schneidplot import plotcore
from schneidplot.text import curves
from schneidplot.text.geometry import circle
from schneidplot.text.layout import layout_text
from schneidplot.text.spec import ArcArrangement, FontRef, PathArrangement, TextSpec

SANS = FontRef("Fira Sans", "Regular")
SQUARE = ((0, 0), (0, 100), (100, 100), (100, 0))  # im Uhrzeigersinn


@pytest.fixture
def layout(font_index):
    def run(text, arrangement, **kw):
        kw.setdefault("cap_height_mm", 10)
        return layout_text(TextSpec(text, SANS, arrangement=arrangement, **kw), font_index.find(SANS))

    return run


def centers(result, origin=(0, 0)):
    """Mitte jeder Kontur in Textkoordinaten relativ zu 'origin'."""
    ax, ay = result.anchor
    out = []
    for pts, _ in result.polylines:
        xs, ys = [ay - y for _, y in pts[:-1]], [x - ax for x, _ in pts[:-1]]
        out.append(((min(xs) + max(xs)) / 2 - origin[0], (min(ys) + max(ys)) / 2 - origin[1]))
    return sorted(out)


def svg_circle(tmp_path, radius, segment_mm):
    """Kreis wie beim Import, in Textkoordinaten um den Mittelpunkt."""
    f = tmp_path / "k.svg"
    f.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="200mm" height="200mm" viewBox="0 0 200 200">'
        f'<circle cx="100" cy="100" r="{radius}"/></svg>'
    )
    (((points, closed),), _) = plotcore.load_svg(str(f), segment_mm)
    assert closed
    points = [(radius - y, x - radius) for x, y in points]
    return tuple(curves.clockwise(points[:-1]))


# --- Vergleich mit Phase 2 -------------------------------------------------- #


@pytest.mark.parametrize("segment", [0.5, 2.0])
@pytest.mark.parametrize("offset", [0, 4])
@pytest.mark.parametrize("inside", [False, True])
def test_svg_circle_equals_arc(layout, tmp_path, segment, offset, inside):
    points = svg_circle(tmp_path, 50, segment)
    a = PathArrangement(
        points,
        True,
        side="right" if inside else "left",
        start_mm=curves.crossing(points, top=not inside),
        offset_mm=offset,
    )
    arc = ArcArrangement(
        side="inside" if inside else "outside", angle_deg=180 if inside else 0, offset_mm=offset
    )
    got, want = layout("Schule", a, align="center"), layout("Schule", arc)
    assert len(got.polylines) == len(want.polylines)
    for p, q in zip(centers(got), centers(want), strict=True):
        assert p == pytest.approx(q, abs=0.1)
    assert got.warnings == want.warnings


# --- Linienzug --------------------------------------------------------------- #


def test_smooth_direction_on_rounding():
    """Auf einem Vieleck aus kurzen Strecken dreht sich die Richtung stetig."""
    path = curves.SampledPath(curves.polyline_samples(circle(50), True), closed=True)
    angles = [math.atan2(*path.at(s / 20)[2:]) for s in range(200)]
    steps = [abs(b - a) for a, b in zip(angles, angles[1:], strict=False)]
    assert max(steps) < 0.005


def test_corners_stay_sharp():
    path = curves.SampledPath(curves.polyline_samples(SQUARE, True), closed=True)
    assert path.length == pytest.approx(400)
    assert path.at(99.9)[2:] == pytest.approx((0, 1))
    assert path.at(100.1)[2:] == pytest.approx((1, 0))


def test_long_edges_are_straight():
    """Ein flacher Knick wirkt nur in seiner Nähe, nicht über die ganze Strecke."""
    path = curves.SampledPath(curves.polyline_samples([(0, 0), (100, 0), (200, 20)], False))
    assert path.at(50)[2:] == pytest.approx((1, 0))
    assert path.at(100)[3] > 0.05


def test_closed_path_wraps():
    path = curves.SampledPath(curves.polyline_samples(SQUARE, True), closed=True)
    assert path.at(-10) == pytest.approx(path.at(390))
    assert path.at(410) == pytest.approx(path.at(10))


def test_from_guide_with_offset():
    path = curves.SampledPath(curves.polyline_samples(circle(50)[::-1], True), 10, closed=True)
    assert path.length == pytest.approx(2 * math.pi * 60, rel=1e-3)
    assert path.from_guide(math.pi * 50) == pytest.approx(math.pi * 60, rel=2e-3)


def test_nearest_and_crossing():
    assert curves.nearest_on_polyline(SQUARE, True, 50, 110) == pytest.approx((150, 10))
    assert curves.nearest_on_polyline(SQUARE, True, 50, -3) == pytest.approx((350, 3))
    assert curves.nearest_on_polyline(SQUARE, False, 50, -3)[1] > 40  # offen: untere Seite fehlt
    assert curves.crossing(SQUARE, top=True) == pytest.approx(150)
    assert curves.crossing(SQUARE, top=False) == pytest.approx(350)


def test_clockwise():
    assert curves.clockwise(SQUARE) == list(SQUARE)
    turned = curves.clockwise([SQUARE[0], *reversed(SQUARE[1:])])
    assert turned == list(SQUARE)


def test_degenerate_points():
    assert curves.polyline_samples([(1, 1), (1, 1)], False) == []
    assert len(curves.polyline_samples([(0, 0), (0, 0), (5, 0), (5, 0)], False)) == 4


# --- Text -------------------------------------------------------------------- #


@pytest.mark.parametrize(("start", "expected"), [(150, (50, 105)), (250, (105, 50)), (50, (-5, 50))])
def test_start_point(layout, start, expected):
    """Der Text sitzt mittig über dem Startpunkt, außen auf jeder Seite des Quadrats."""
    (c,) = centers(layout("I", PathArrangement(SQUARE, True, start_mm=start), align="center"))
    assert c == pytest.approx(expected, abs=0.1)


def test_start_point_same_place_inside_and_with_offset(layout):
    for offset in (0, 6):
        a = PathArrangement(SQUARE, True, "path", "right", 150, offset)
        (c,) = centers(layout("I", a, align="center"))
        assert c == pytest.approx((50, 95 - offset), abs=0.1)


def test_text_runs_across_the_seam(layout):
    points = tuple(circle(50)[::-1])
    here = layout("Schule", PathArrangement(points, True, start_mm=0), align="center")
    assert not any("ragt" in w or "länger" in w for w in here.warnings)
    assert len(centers(here)) == len(centers(layout("Schule", ArcArrangement())))


def test_length_warning(layout):
    small = tuple(circle(10)[::-1])
    r = layout("Viel zu langer Text", PathArrangement(small, True))
    assert any("länger als der Pfad" in w for w in r.warnings)
    r = layout("HH", PathArrangement(((0, 0), (50, 0)), start_mm=45))
    assert any("ragt" in w for w in r.warnings)


def test_guide(layout):
    plain = layout("I", PathArrangement(SQUARE, True, start_mm=150, offset_mm=2))
    ((points, closed),) = plain.guides
    assert closed and points[0] == points[-1] and len(points) == 5
    assert len(plain.all_polylines()) == 1
    cut = layout("I", PathArrangement(SQUARE, True, start_mm=150, offset_mm=2), cut_guide=True)
    assert len(cut.all_polylines()) == 2 and cut.warnings == []
    opened = layout("I", PathArrangement(SQUARE, offset_mm=2), cut_guide=True)
    assert [c for _, c in opened.all_polylines()] == [True, False]


@pytest.mark.parametrize("family", ["Fira Sans", "Pacifico"])
def test_overlap_warning(font_index, family):
    """In einer Kerbe liegen Buchstaben übereinander, auf sanften Bögen nicht."""
    font = FontRef(family)

    def warns(arrangement, text="Text folgt"):
        spec = TextSpec(text, font, cap_height_mm=8, align="center", arrangement=arrangement)
        return any("berühren" in w for w in layout_text(spec, font_index.find(font)).warnings)

    assert warns(PathArrangement(((0, 50), (40, 0), (80, 50))))
    assert not warns(PathArrangement(((0, 0), (40, 50), (80, 0))))  # Spitze nach oben: Platz genug
    assert not warns(ArcArrangement(side="inside", angle_deg=180), "Hallo")
    assert not warns(ArcArrangement())


# --- Speichern ---------------------------------------------------------------- #


def test_roundtrip():
    for closed in (True, False):
        spec = TextSpec("A", SANS, arrangement=PathArrangement(SQUARE, closed, side="right", start_mm=4))
        assert TextSpec.from_dict(json.loads(json.dumps(spec.to_dict()))) == spec


@pytest.mark.parametrize(
    "bad",
    [{"points": []}, {"points": [[0, 0], [1, 1]]}, {"points": [[0], [1], [2]]}, {"side": "x"}],
)
def test_invalid(bad):
    good = TextSpec("A", SANS, arrangement=PathArrangement(SQUARE, True)).to_dict()
    with pytest.raises(ValueError):
        TextSpec.from_dict({**good, "arrangement": {**good["arrangement"], **bad}})
