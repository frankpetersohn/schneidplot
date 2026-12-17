"""Tests für Umrisse, Satz und Geometrie des Textkerns."""

import json
import subprocess
import sys
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import pytest

from schneidplot import plotcore
from schneidplot.text import geometry
from schneidplot.text.layout import Limits, layout_text
from schneidplot.text.spec import FontRef, TextSpec

EXAMPLES = Path(__file__).parent.parent / "examples"
SANS = FontRef("Fira Sans", "Regular")
SCRIPT = FontRef("Pacifico", "Regular")


@pytest.fixture
def layout(font_index):
    def run(text, font=SANS, kerning=True, limits=None, segment_mm=0.5, **kw):
        face = font_index.find(font)
        assert face is not None
        return layout_text(TextSpec(text, font, **kw), face, segment_mm, limits, kerning=kerning)

    return run


def width(result):
    """Breite auf dem Bildschirm = Ausdehnung in Plotter-Y."""
    _, y0, _, y1 = plotcore.bbox(result.polylines)
    return y1 - y0


def height(result):
    x0, _, x1, _ = plotcore.bbox(result.polylines)
    return x1 - x0


def segments(polylines):
    return [(a, b) for pts, _ in polylines for a, b in zip(pts, pts[1:], strict=False)]


def crosses(s, t):
    """Echter Schnitt zweier Strecken (Berührung zählt nicht)."""

    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    (a, b), (c, d) = s, t
    return side(a, b, c) * side(a, b, d) < -1e-9 and side(c, d, a) * side(c, d, b) < -1e-9


# --- Umrisse -------------------------------------------------------------- #


@pytest.mark.parametrize("font", [SANS, FontRef("Fira Sans", "Bold"), SCRIPT])
@pytest.mark.parametrize("synthetic", [False, True])
def test_cap_height(layout, font, synthetic):
    r = layout("H", font, cap_height_mm=50, synthetic_bold=synthetic)
    assert height(r) == pytest.approx(50, abs=0.05)
    assert r.cap_height_mm == 50


@pytest.mark.parametrize(("text", "count"), [("H", 1), ("O", 2), ("B", 3), ("Ä", 4), ("i", 2)])
def test_contour_count(layout, text, count):
    r = layout(text)
    assert len(r.polylines) == count
    for pts, closed in r.polylines:
        assert closed
        assert pts[0] == pts[-1]  # wie bei load_svg


def test_curve_deviation(layout):
    """Auch mit langen Segmenten bleibt ein kleines O rund."""
    coarse = layout("O", cap_height_mm=10, segment_mm=5)
    fine = layout("O", cap_height_mm=10, segment_mm=0.01)
    assert width(coarse) == pytest.approx(width(fine), abs=0.04)
    assert plotcore.cut_length_mm(coarse.polylines) == pytest.approx(
        plotcore.cut_length_mm(fine.polylines), rel=0.005
    )


def test_segment_length_is_upper_bound(layout):
    r = layout("O", cap_height_mm=100, segment_mm=0.5)
    longest = max(plotcore.cut_length_mm([([a, b], False)]) for a, b in segments(r.polylines))
    assert longest < 0.8


def test_synthetic_bold_is_wider(layout):
    assert width(layout("I", synthetic_bold=True)) > width(layout("I")) + 1


def test_synthetic_italic_moves_top_right(layout):
    r = layout("I", synthetic_italic=True)
    pts = [p for poly, _ in r.polylines for p in poly]
    top, bottom = max(p[0] for p in pts), min(p[0] for p in pts)
    top_y = min(p[1] for p in pts if p[0] > top - 0.01)
    bottom_y = min(p[1] for p in pts if p[0] < bottom + 0.01)
    assert top_y < bottom_y - 5  # rechts = kleineres Plotter-Y


# --- Satz ----------------------------------------------------------------- #


def test_kerning(layout):
    assert width(layout("AV")) < width(layout("AV", kerning=False)) - 0.2


def test_tracking(layout):
    plain, spaced = layout("HHH"), layout("HHH", tracking_pct=10)
    assert width(spaced) - width(plain) == pytest.approx(2 * 3, abs=0.02)  # 2 Lücken à 10 % von 30 mm


@pytest.mark.parametrize(
    "extra", [{}, {"synthetic_bold": True}, {"tracking_pct": 15}, {"synthetic_italic": True}]
)
def test_fit_width(layout, extra):
    r = layout("Schule\nCampus Schwalmstadt", fit_width_mm=200, **extra)
    assert width(r) == pytest.approx(200, abs=0.05)
    h = layout("H", cap_height_mm=r.cap_height_mm)
    assert height(h) == pytest.approx(r.cap_height_mm, abs=0.05)


def test_line_spacing(layout, font_index):
    from schneidplot.text.fonts import load_font

    font = load_font(font_index.find(SANS))
    pitch = 30 * font.line_height_units / font.cap_height_units
    for pct in (100, 150):
        r = layout("H\nH", line_spacing_pct=pct)
        assert height(r) == pytest.approx(pitch * pct / 100 + 30, abs=0.05)


@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_alignment(layout, align):
    r = layout("HHHH\nH", align=align)
    boxes = [plotcore.bbox([p]) for p in r.polylines]
    middle = (max(b[2] for b in boxes)) / 2
    rows = [[b for b in boxes if b[0] > middle], [b for b in boxes if b[0] < middle]]
    left = [max(b[3] for b in row) for row in rows]  # links = großes Plotter-Y
    right = [min(b[1] for b in row) for row in rows]
    if align == "left":
        assert left[0] == pytest.approx(left[1], abs=0.01)
        assert r.anchor[1] == pytest.approx(left[0], abs=0.01)
    elif align == "right":
        assert right[0] == pytest.approx(right[1], abs=0.01)
        assert r.anchor[1] == pytest.approx(right[0], abs=0.01)
    else:
        assert left[0] + right[0] == pytest.approx(left[1] + right[1], abs=0.01)
        assert r.anchor[1] == pytest.approx((left[0] + right[0]) / 2, abs=0.01)


def test_anchor_is_on_first_baseline(layout):
    r = layout("H\ng")
    top = plotcore.bbox(r.polylines)[2]
    assert top - r.anchor[0] == pytest.approx(30, abs=0.05)


def test_orientation_matches_svg(layout):
    """Das F steht in Plotterachsen genauso wie das F aus der Testdatei."""

    def stem_and_top(polylines):
        """(Balken auf der großen Y-Seite?, mehr Breite oben als unten?)"""
        x0, y0, x1, y1 = plotcore.bbox(polylines)
        pts = [p for poly, _ in polylines for p in poly]
        at_bottom = [p[1] for p in pts if p[0] < x0 + 0.01]
        at_top = [p[1] for p in pts if p[0] > x1 - 0.01]
        return min(at_bottom) > (y0 + y1) / 2, max(at_top) - min(at_top) > max(at_bottom) - min(at_bottom)

    svg, _ = plotcore.load_svg(str(EXAMPLES / "test_F.svg"))
    assert stem_and_top(layout("F").polylines) == stem_and_top(svg) == (True, True)


def test_normalized(layout):
    for kw in ({}, {"weed_frame": True}):
        x0, y0, _, _ = plotcore.bbox(layout("Öl\njg", **kw).all_polylines())
        assert (x0, y0) == pytest.approx((0, 0), abs=1e-6)


def test_missing_glyph(layout):
    r = layout("A漢")
    assert len(r.polylines) == len(layout("A").polylines)
    assert any("漢" in w for w in r.warnings)


@pytest.mark.parametrize("text", ["", "   ", "\n\n"])
def test_empty_text(layout, text):
    r = layout(text, fit_width_mm=100, weed_frame=True, weed_lines_rows=True)
    assert r.all_polylines() == []
    assert r.warnings == []


# --- Verschmelzen --------------------------------------------------------- #


@pytest.mark.parametrize("extra", [{}, {"synthetic_bold": True}])
def test_script_has_no_crossings(layout, extra):
    merged = layout("Willkommen", SCRIPT, segment_mm=2, **extra)
    raw = sum(len(layout(c, SCRIPT).polylines) for c in "Willkommen")
    assert len(merged.polylines) < raw  # verbundene Buchstaben
    segs = segments(merged.polylines)
    boxes = [(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])) for a, b in segs]
    for i, j in combinations(range(len(segs)), 2):
        p, q = boxes[i], boxes[j]
        if p[0] <= q[2] and q[0] <= p[2] and p[1] <= q[3] and q[1] <= p[3]:
            assert not crosses(segs[i], segs[j])


def test_union_keeps_holes_and_drops_slivers():
    def square(x, y, s):
        return [(x, y), (x + s, y), (x + s, y + s), (x, y + s)]

    ring = [square(0, 0, 10), square(3, 3, 4)[::-1]]
    merged = geometry.union([*ring, square(9, 0, 10), square(50, 50, 0.05)])
    assert len(merged) == 2
    assert geometry.bounds(merged) == (0, 0, 19, 10)


# --- Folienhilfen --------------------------------------------------------- #


def test_weed_frame(layout):
    r = layout("H", weed_frame=True, weed_frame_margin_mm=5)
    inner, outer = plotcore.bbox(r.polylines), plotcore.bbox([r.frame])
    assert [inner[0] - outer[0], inner[1] - outer[1]] == pytest.approx([5, 5], abs=0.01)
    assert [outer[2] - inner[2], outer[3] - inner[3]] == pytest.approx([5, 5], abs=0.01)


@pytest.mark.parametrize("font", [SANS, SCRIPT])
def test_weed_lines_do_not_touch_letters(layout, font):
    r = layout(
        "Raum 1.07 Büro\nFrau Jäger", font, line_spacing_pct=160, weed_lines_rows=True, weed_lines_words=True
    )
    assert len(r.weed_lines) == 4  # 1 zwischen den Zeilen, 2 + 1 zwischen den Wörtern
    letters = segments(r.polylines)
    for line in segments(r.weed_lines):
        assert not any(crosses(line, s) for s in letters)


def test_weed_line_skipped_when_too_tight(layout):
    r = layout("gjg\nÄÖÜ", line_spacing_pct=70, weed_lines_rows=True)
    assert r.weed_lines == []
    assert any("weggelassen" in w for w in r.warnings)


def test_size_warnings(layout):
    assert layout("Raum").warnings == []
    assert any("Versalhöhe" in w for w in layout("H", cap_height_mm=4, limits=Limits(5, 0)).warnings)
    assert any("dünner" in w for w in layout("H", cap_height_mm=5).warnings)
    assert layout("H", cap_height_mm=4, limits=Limits(0, 0)).warnings == []


def test_thin_stroke_cases():
    def rect(x0, y0, x1, y1):
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

    thick = rect(0, 0, 5, 20)
    assert not geometry.has_thin_strokes([thick], 0.8)
    assert geometry.has_thin_strokes([rect(0, 0, 0.5, 20)], 0.8)  # verschwindet
    bridge = geometry.union([thick, rect(4, 10, 11, 10.4), rect(10, 0, 15, 20)])
    assert geometry.has_thin_strokes(bridge, 0.8)  # zerfällt
    tail = geometry.union([thick, rect(4, 10, 11, 10.4)])
    assert geometry.has_thin_strokes(tail, 0.8)  # wird kürzer


# --- TextSpec ------------------------------------------------------------- #


def test_spec_roundtrip():
    spec = TextSpec("Ä\nB", SANS, synthetic_bold=True, fit_width_mm=120, align="center", weed_frame=True)
    assert TextSpec.from_dict(json.loads(json.dumps(spec.to_dict()))) == spec


def test_spec_rejects_bad_values():
    good = TextSpec("A", SANS).to_dict()
    assert TextSpec.from_dict({**good, "kommt_spaeter": 1}) == TextSpec("A", SANS)
    for bad in ({"align": "x"}, {"cap_height_mm": 0}, {"arrangement": {"type": "x"}}, {"fit_width_mm": -1}):
        with pytest.raises(ValueError):
            TextSpec.from_dict({**good, **bad})
    with pytest.raises(ValueError):
        replace(TextSpec("A", SANS), cap_height_mm=-1)


# --- Architektur ---------------------------------------------------------- #


def test_core_does_not_need_qt_or_numpy(font_index):
    face = font_index.find(SANS)
    code = (
        "import sys\n"
        "from schneidplot.text.fonts import read_faces\n"
        "from schneidplot.text.layout import layout_text\n"
        "from schneidplot.text.spec import TextSpec\n"
        f"face = read_faces({face.path!r})[0]\n"
        "assert layout_text(TextSpec('A', face.ref()), face).polylines\n"
        "print([m for m in ('PySide6', 'numpy', 'scipy') if m in sys.modules])\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
