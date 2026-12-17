"""Tests für Text auf Kreisbogen und Stempel."""

import json
import math

import pytest

from schneidplot import plotcore
from schneidplot.text import geometry
from schneidplot.text.layout import layout_text
from schneidplot.text.spec import ArcArrangement, FontRef, StampArrangement, TextSpec

SANS = FontRef("Fira Sans", "Regular")
SCRIPT = FontRef("Pacifico", "Regular")


@pytest.fixture
def layout(font_index):
    def run(text, arrangement, font=SANS, **kw):
        kw.setdefault("cap_height_mm", 10)
        return layout_text(TextSpec(text, font, arrangement=arrangement, **kw), font_index.find(font))

    return run


def polar(result, polylines=None):
    """Punkte als (Radius, Winkel) um den Mittelpunkt. Winkel: 0 = oben, im Uhrzeigersinn."""
    cx, cy = result.anchor
    out = []
    for pts, _ in result.polylines if polylines is None else polylines:
        # Bildschirm: rechts = -Y, oben = +X
        out.append([(math.hypot(x - cx, y - cy), math.degrees(math.atan2(cy - y, x - cx))) for x, y in pts])
    return out


def radii(result):
    rs = [r for c in polar(result) for r, _ in c]
    return min(rs), max(rs)


# --- Pfad ------------------------------------------------------------------ #


def test_circle_path():
    outside = geometry.CirclePath(10, 90)
    assert outside.at(0) == pytest.approx((10, 0, 0, -1), abs=1e-9)  # rechts, läuft nach unten
    inside = geometry.CirclePath(10, 180, inside=True)
    assert inside.at(0) == pytest.approx((0, -10, 1, 0), abs=1e-9)  # unten, läuft nach rechts
    quarter = outside.length / 4
    assert outside.at(quarter)[:2] == pytest.approx((0, -10), abs=1e-9)


def test_circle_polygon_is_round():
    for radius in (1, 50, 500):
        points = geometry.circle(radius, segment_mm=100)
        middle = math.dist((0, 0), [(a + b) / 2 for a, b in zip(points[0], points[1], strict=True)])
        assert radius - middle <= 0.0201


# --- Bogen ----------------------------------------------------------------- #


@pytest.mark.parametrize("offset", [0, 3, -2])
def test_letters_stand_on_radius(layout, offset):
    """Flache Buchstaben: Die Mitte der Grundlinie liegt genau auf Radius + Versatz."""
    low, high = radii(layout("HHH", ArcArrangement(radius_mm=50, offset_mm=offset)))
    assert low == pytest.approx(50 + offset, abs=0.4)  # H ist eben, seine Ecken liegen etwas weiter außen
    assert high == pytest.approx(math.hypot(60 + offset, 3.6), abs=0.4)
    low, high = radii(
        layout("HHH", ArcArrangement(radius_mm=50, side="inside", angle_deg=180, offset_mm=offset))
    )
    assert low == pytest.approx(40 - offset, abs=0.4)
    assert high == pytest.approx(50 - offset, abs=0.4)


@pytest.mark.parametrize("tracking", [0, 100, -10])
def test_glyph_centers_on_circle(layout, tracking):
    """Mitte jedes I (Rechteck) liegt auf Radius + halbe Versalhöhe, in gleichen Winkelabständen."""
    r = layout("IIIII", ArcArrangement(radius_mm=40), tracking_pct=tracking)
    centers = []
    for pts, _ in r.polylines:
        corners = {p for p in pts}
        cx = sum(p[0] for p in corners) / len(corners) - r.anchor[0]
        cy = sum(p[1] for p in corners) / len(corners) - r.anchor[1]
        centers.append((math.hypot(cx, cy), math.degrees(math.atan2(-cy, cx))))
    centers.sort(key=lambda c: c[1])
    assert [c[0] for c in centers] == pytest.approx([45] * 5, abs=0.01)
    steps = [b[1] - a[1] for a, b in zip(centers, centers[1:], strict=False)]
    assert steps == pytest.approx([steps[0]] * 4, abs=0.01)
    assert centers[2][1] == pytest.approx(0, abs=0.01)  # Textmitte oben


@pytest.mark.parametrize("angle", [0, 45, 90, -120])
@pytest.mark.parametrize("side", ["outside", "inside"])
def test_angle_is_text_middle(layout, angle, side):
    r = layout("HH", ArcArrangement(radius_mm=50, angle_deg=angle, side=side))
    angles = [((a - angle + 180) % 360) - 180 for c in polar(r) for _, a in c]
    assert min(angles) == pytest.approx(-max(angles), abs=0.05)


def test_reading_direction(layout):
    """„HO“: Außen oben steht das O rechts vom H, innen unten ebenfalls."""

    def right_is_o(r):
        o = [p for p in r.polylines if len(p[0]) > 20]
        h = [p for p in r.polylines if len(p[0]) <= 20]
        return plotcore.bbox(o)[1] < plotcore.bbox(h)[1]  # rechts = kleineres Y

    assert right_is_o(layout("HO", ArcArrangement(radius_mm=50)))
    assert right_is_o(layout("HO", ArcArrangement(radius_mm=50, angle_deg=180, side="inside")))
    # außen am unteren Rand stünde der Text auf dem Kopf
    assert not right_is_o(layout("HO", ArcArrangement(radius_mm=50, angle_deg=180)))


def wide_end_radius(result):
    """Beim T: Liegt der breite Balken außen (True) oder innen (False)?"""
    pts = [p for c in polar(result) for p in c]
    low, high = min(p[0] for p in pts), max(p[0] for p in pts)

    def spread(sel):
        return max(r * abs(a if abs(a) < 90 else 180 - abs(a)) for r, a in sel)

    return spread([p for p in pts if p[0] > high - 1]) > spread([p for p in pts if p[0] < low + 1])


def test_up_direction(layout):
    assert wide_end_radius(layout("T", ArcArrangement(radius_mm=80)))  # Oben zeigt nach außen
    assert not wide_end_radius(layout("T", ArcArrangement(radius_mm=80, angle_deg=180, side="inside")))


def test_lines_move_towards_bottom_of_text(layout):
    one, two = (layout(t, ArcArrangement(radius_mm=80)) for t in ("H", "H\nH"))
    assert radii(two)[1] == pytest.approx(radii(one)[1], abs=0.01)
    assert radii(two)[0] < radii(one)[0] - 10


def test_accents_stay_with_letter(layout):
    """Zerlegtes Ä (A + Trema) sieht aus wie das fertige."""
    a = layout("HÄH", ArcArrangement(radius_mm=30))
    b = layout("HA\u0308H", ArcArrangement(radius_mm=30))
    assert len(a.polylines) == len(b.polylines)
    assert plotcore.bbox(a.polylines) == pytest.approx(plotcore.bbox(b.polylines), abs=0.15)


def test_too_long_and_too_small(layout):
    r = layout("Viel zu langer Text", ArcArrangement(radius_mm=10))
    assert any("länger als der Kreis" in w for w in r.warnings)
    r = layout("Text", ArcArrangement(radius_mm=8, side="inside"))
    assert r.polylines == [] and any("Radius ist zu klein" in w for w in r.warnings)


def test_bold_and_script_on_circle(layout):
    for kw in ({}, {"synthetic_bold": True}, {"synthetic_italic": True}):
        r = layout("Willkommen", ArcArrangement(radius_mm=60), SCRIPT, **kw)
        assert len(r.polylines) < sum(
            len(layout(c, ArcArrangement(), SCRIPT).polylines) for c in "Willkommen"
        )
    plain, bold = (layout("H", ArcArrangement(radius_mm=500), synthetic_bold=b) for b in (False, True))
    assert radii(bold)[1] - radii(bold)[0] == pytest.approx(radii(plain)[1] - radii(plain)[0], abs=0.05)


# --- Stempel --------------------------------------------------------------- #


def stamp(**kw):
    return StampArrangement(**{"radius_mm": 50, "bottom_text": "HHH", **kw})


def test_stamp_texts_share_the_ring(layout):
    r = layout("HHH", stamp(offset_mm=2))
    parts = polar(r)
    top = [p for c in parts for p in c if abs(p[1]) < 90]
    bottom = [p for c in parts for p in c if abs(p[1]) > 90]
    for part in (top, bottom):
        assert min(p[0] for p in part) == pytest.approx(52, abs=0.4)
        assert max(p[0] for p in part) == pytest.approx(62, abs=0.4)


def test_stamp_both_upright(layout):
    top = layout("T", stamp(radius_mm=80, bottom_text=""))
    bottom = layout("", stamp(radius_mm=80, bottom_text="T"))
    assert wide_end_radius(top)
    assert not wide_end_radius(bottom)
    # aufrecht auf dem Bildschirm: Balken des T jeweils oben (großes X)
    for r in (top, bottom):
        pts = r.polylines[0][0]
        x1 = max(p[0] for p in pts)
        upper = [p[1] for p in pts if p[0] > x1 - 1]
        assert max(upper) - min(upper) > 5


def test_stamp_two_lines_use_the_same_rings(layout):
    top = layout("H\nH", stamp(radius_mm=80, bottom_text=""))
    bottom = layout("", stamp(radius_mm=80, bottom_text="H\nH"))
    assert radii(top) == pytest.approx(radii(bottom), abs=0.4)


def test_stamp_gap(layout):
    r = layout("H", stamp(bottom_text="H", min_gap_mm=5))
    # halber Umfang in Bandmitte (55 mm) minus die zwei halben H
    assert r.gap_mm == pytest.approx(math.pi * 55 - 6.5, abs=1.5)
    assert r.warnings == []
    tight = layout("H", stamp(bottom_text="H", min_gap_mm=r.gap_mm + 1))
    assert any("nur" in w and "Platz" in w for w in tight.warnings)
    over = layout("Berufsschulcampus Schwalmstadt", stamp(bottom_text="Werkstatt für Metalltechnik"))
    assert over.gap_mm < 0 and any("überlappen" in w for w in over.warnings)
    assert layout("H", stamp(bottom_text="")).gap_mm is None


# --- Leitlinie ------------------------------------------------------------- #


def test_guide_only_cut_on_request(layout):
    arc = ArcArrangement(radius_mm=50, offset_mm=3)
    plain, cut = layout("HHH", arc), layout("HHH", arc, cut_guide=True)
    assert len(plain.guides) == len(cut.guides) == 1
    assert len(plain.all_polylines()) == 3
    assert len(cut.all_polylines()) == 4
    assert cut.warnings == []
    for r in (plain, cut):
        (points,) = polar(r, r.guides)
        assert {round(p[0], 2) for p in points} == {50}
        x0, y0, _, _ = plotcore.bbox(r.all_polylines())
        assert (x0, y0) == pytest.approx((0, 0), abs=1e-6)


def test_guide_touching_letters_warns(layout):
    r = layout("HHH", ArcArrangement(radius_mm=50), cut_guide=True)
    assert any("Leitlinie" in w for w in r.warnings)


def test_frame_encloses_cut_guide(layout):
    r = layout("H", ArcArrangement(radius_mm=50, offset_mm=3), cut_guide=True, weed_frame=True)
    assert plotcore.bbox([r.frame])[2] == pytest.approx(50 + 63 + 10, abs=0.1)


def test_empty_round_text_keeps_guide(layout):
    r = layout("", ArcArrangement(radius_mm=50), cut_guide=True, weed_frame=True)
    assert r.all_polylines() == []
    assert plotcore.bbox(r.guides) == pytest.approx((0, 0, 100, 100), abs=0.05)
    assert r.anchor == pytest.approx((50, 50), abs=0.05)


# --- Speichern ------------------------------------------------------------- #


@pytest.mark.parametrize(
    "arrangement", [ArcArrangement(radius_mm=33.5, side="inside", angle_deg=180), stamp(bottom_text="Ä\nb")]
)
def test_roundtrip(arrangement):
    spec = TextSpec("A", SANS, arrangement=arrangement, cut_guide=True)
    assert TextSpec.from_dict(json.loads(json.dumps(spec.to_dict()))) == spec


def test_invalid_arrangement():
    good = TextSpec("A", SANS, arrangement=ArcArrangement()).to_dict()
    for bad in ({"radius_mm": 0}, {"side": "links"}, {"radius_mm": "x"}):
        with pytest.raises(ValueError):
            TextSpec.from_dict({**good, "arrangement": {**good["arrangement"], **bad}})
