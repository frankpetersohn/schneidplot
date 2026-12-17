"""Leerzeichen am Zeilenrand rücken den Text ein."""

import pytest

from schneidplot import plotcore
from schneidplot.text.layout import layout_text
from schneidplot.text.spec import (
    ArcArrangement,
    BezierArrangement,
    BezierNode,
    FontRef,
    PathArrangement,
    StampArrangement,
    TextSpec,
)

SANS = FontRef("Fira Sans", "Regular")
LINE = BezierArrangement((BezierNode(0, 0), BezierNode(100, 0)))
SQUARE = ((0, 0), (0, 100), (100, 100), (100, 0))  # im Uhrzeigersinn


@pytest.fixture
def layout(font_index):
    def run(text, **kw):
        kw.setdefault("cap_height_mm", 10)
        return layout_text(TextSpec(text, SANS, **kw), font_index.find(SANS))

    return run


def edges(result):
    """Linke und rechte Kante der Buchstaben, gemessen ab dem Ausrichtungspunkt."""
    _, y0, _, y1 = plotcore.bbox(result.polylines)
    return result.anchor[1] - y1, result.anchor[1] - y0


def space(layout, **kw):
    """Breite eines Leerzeichens, zwischen zwei Buchstaben gemessen."""
    widths = [b - a for a, b in (edges(layout(t, **kw)) for t in ("H H", "HH"))]
    return widths[0] - widths[1]


SHIFTS = [
    ("  H", "left", 2),
    ("  H", "center", 1),
    ("  H", "right", 0),
    ("H  ", "left", 0),
    ("H  ", "center", -1),
    ("H  ", "right", -2),
    (" H ", "center", 0),
    ("\tH", "left", 4),
    ("\u00a0H", "left", 1),
]


@pytest.mark.parametrize("extra", [{}, {"tracking_pct": 20}, {"synthetic_bold": True}])
@pytest.mark.parametrize("arrangement", [None, LINE])
@pytest.mark.parametrize(("text", "align", "spaces"), SHIFTS)
def test_indent(layout, text, align, spaces, arrangement, extra):
    kw = {"align": align, **extra, **({"arrangement": arrangement} if arrangement else {})}
    width = space(layout, **extra)
    assert width > 1
    plain, moved = edges(layout("H", **kw)), edges(layout(text, **kw))
    assert moved[0] - plain[0] == pytest.approx(spaces * width, abs=0.02)
    assert moved[1] - plain[1] == pytest.approx(spaces * width, abs=0.02)


def test_indent_of_single_line(layout):
    left = edges(layout("H\n  H"))[0]
    assert left == pytest.approx(edges(layout("H"))[0], abs=0.01)
    assert edges(layout("H\n  H"))[1] - edges(layout("H\nH"))[1] == pytest.approx(2 * space(layout), abs=0.02)


def test_fit_width_counts_visible_letters(layout):
    left, right = edges(layout("  HH ", fit_width_mm=80))
    assert right - left == pytest.approx(80, abs=0.05)
    assert left > 1


def test_arc_and_stamp(layout):
    """Auf dem Kreis verschiebt sich die Textmitte um die halbe Breite der Leerzeichen."""
    width = space(layout)
    arc = layout("    I", arrangement=ArcArrangement(radius_mm=500))
    assert sum(edges(arc)) / 2 == pytest.approx(2 * width, abs=0.1)
    inside = layout("    I", arrangement=ArcArrangement(radius_mm=500, angle_deg=180, side="inside"))
    assert sum(edges(inside)) / 2 == pytest.approx(2 * width, abs=0.1)  # auch unten nach rechts
    stamp = layout("", arrangement=StampArrangement(radius_mm=500, bottom_text="I    "))
    assert sum(edges(stamp)) / 2 == pytest.approx(-2 * width, abs=0.1)


def test_stamp_gap_is_the_smaller_side(layout):
    def gap(top, bottom):
        return layout(top, arrangement=StampArrangement(radius_mm=50, bottom_text=bottom)).gap_mm

    plain, width = gap("H", "H"), space(layout)
    # Gemessen in Bandmitte (55 mm), die Grundlinien liegen oben bei 50 und unten bei 60 mm.
    top, bottom = width * 55 / 50, width * 55 / 60
    assert plain - gap("  H", "H") == pytest.approx(top, abs=0.02)
    assert plain - gap("H", "H  ") == pytest.approx(bottom, abs=0.02)
    assert plain - gap("  H", "  H") == pytest.approx(top + bottom, abs=0.02)  # beide nach rechts
    assert plain - gap("  H", "H  ") == pytest.approx(top - bottom, abs=0.02)  # gegenläufig


def test_closed_path(layout):
    a = PathArrangement(SQUARE, True, start_mm=150)
    plain, moved = (edges(layout(t, arrangement=a, align="left")) for t in ("I", "  I"))
    assert moved[0] - plain[0] == pytest.approx(2 * space(layout), abs=0.05)


def test_overhang_warning_counts_spaces(layout):
    assert layout("H", arrangement=LINE).warnings == []
    assert any("ragt" in w for w in layout(" " * 45 + "H", arrangement=LINE).warnings)
