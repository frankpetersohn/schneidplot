"""Tests für den Schriftindex."""

import os
import shutil

import pytest
from conftest import FONTS
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTCollection, TTFont

from schneidplot.text.fonts import FontIndex, load_font
from schneidplot.text.layout import layout_text
from schneidplot.text.spec import FontRef, TextSpec


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "fonts"
    d.mkdir()
    shutil.copy(FONTS / "pacifico" / "Pacifico-Regular.ttf", d)
    return d


def scan(folder):
    index = FontIndex([folder], folder.parent / "cache.json")
    index.scan()
    return index


def test_families_and_styles(font_index):
    families = font_index.families()
    assert set(families) == {"Fira Sans", "Pacifico"}
    styles = {f.style: f for f in families["Fira Sans"]}
    assert set(styles) == {"Regular", "Bold", "Italic"}
    assert styles["Bold"].bold and not styles["Regular"].bold
    assert styles["Italic"].italic and not styles["Regular"].italic


def test_cache(folder):
    assert scan(folder).files_read == 1
    again = scan(folder)
    assert again.files_read == 0
    assert [f.family for f in again.faces] == ["Pacifico"]

    path = folder / "Pacifico-Regular.ttf"
    os.utime(path, ns=(1, 1))  # geändertes Datum -> neu lesen
    assert scan(folder).files_read == 1

    path.unlink()
    assert scan(folder).faces == []


def test_damaged_cache_is_rebuilt(folder):
    scan(folder)
    (folder.parent / "cache.json").write_text("{kaputt", encoding="utf-8")
    assert scan(folder).files_read == 1


def test_broken_font_is_skipped(folder):
    (folder / "kaputt.ttf").write_bytes(b"keine Schrift")
    (folder / "leer.otf").write_bytes(b"")
    index = scan(folder)
    assert [f.family for f in index.faces] == ["Pacifico"]
    assert {os.path.basename(p) for p in index.errors} == {"kaputt.ttf", "leer.otf"}
    assert len(scan(folder).errors) == 2  # auch aus dem Cache


def test_collection(folder):
    (folder / "Pacifico-Regular.ttf").unlink()
    collection = TTCollection()
    collection.fonts = [TTFont(FONTS / "firasans" / f"FiraSans-{s}.ttf") for s in ("Regular", "Bold")]
    collection.save(str(folder / "fira.ttc"))
    index = scan(folder)
    assert [(f.style, f.index) for f in index.faces] == [("Regular", 0), ("Bold", 1)]
    widths = []
    for face in index.faces:
        r = layout_text(TextSpec("H", face.ref(), cap_height_mm=50), face)
        widths.append(r.anchor[1])
    assert widths[0] != widths[1]  # wirklich zwei verschiedene Schnitte


def test_variable_font_instances(folder):
    """Kleine variable Schrift: 'H' wird mit der Achse wght breiter."""

    def box(w):
        pen = TTGlyphPen(None)
        pen.moveTo((0, 0))
        pen.lineTo((0, 700))
        pen.lineTo((w, 700))
        pen.lineTo((w, 0))
        pen.closePath()
        return pen.glyph()

    from fontTools.ttLib.tables.TupleVariation import TupleVariation

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder([".notdef", "H"])
    fb.setupCharacterMap({ord("H"): "H"})
    fb.setupGlyf({".notdef": box(100), "H": box(200)})
    fb.setupHorizontalMetrics({".notdef": (100, 0), "H": (200, 0)})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Test Variabel", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupFvar(
        [("wght", 400, 400, 700, "Weight")],
        [
            {"location": {"wght": 400}, "stylename": "Regular"},
            {"location": {"wght": 700}, "stylename": "Bold"},
        ],
    )
    deltas = [(0, 0), (0, 0), (100, 0), (100, 0), (0, 0), (100, 0), (0, 0), (0, 0)]
    fb.setupGvar({"H": [TupleVariation({"wght": (0, 1, 1)}, deltas)]})
    fb.save(folder / "variabel.ttf")

    styles = {f.style: f for f in scan(folder).families()["Test Variabel"]}
    assert set(styles) == {"Regular", "Bold"}
    widths = {
        s: layout_text(TextSpec("H", f.ref(), cap_height_mm=70), f).anchor[1] for s, f in styles.items()
    }
    assert widths == pytest.approx({"Regular": 20, "Bold": 30}, abs=0.01)


def test_find_and_substitute(font_index):
    bold = font_index.find(FontRef("Fira Sans", "Bold", "anderer-name.ttf"))
    assert bold.style == "Bold"
    assert font_index.find(FontRef("Gibt es nicht")) is None
    assert font_index.substitute(FontRef("Fira Sans", "Black")).style == "Regular"
    assert font_index.substitute(FontRef("Gibt es nicht")) is not None
    assert FontIndex([]).substitute(FontRef("x")) is None


def test_cap_height_falls_back_to_os2(folder):
    path = folder / "Pacifico-Regular.ttf"
    font = TTFont(path)
    for table in font["cmap"].tables:
        table.cmap = {k: v for k, v in table.cmap.items() if k != ord("H")}
    font["OS/2"].sCapHeight = 777
    font.save(folder / "ohneH.ttf")
    path.unlink()
    assert load_font(scan(folder).faces[0]).cap_height_units == 777
