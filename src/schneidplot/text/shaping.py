"""Zeichen -> Glyphen mit Positionen (HarfBuzz: Kerning, Ligaturen, Umlaute)."""

from __future__ import annotations

from dataclasses import dataclass

from schneidplot.text.fonts import LoadedFont


@dataclass(frozen=True)
class ShapedGlyph:
    name: str
    cluster: int  # Index des zugehörigen Zeichens in der Zeile
    x: float  # Position in Schrifteinheiten
    y: float
    advance: float


def shape_line(
    font: LoadedFont, text: str, *, kerning: bool = True, tracking_units: float = 0.0
) -> tuple[list[ShapedGlyph], list[str]]:
    """
    Setzt eine Zeile. 'tracking_units' wird nach jedem Zeichen addiert, dann ohne
    Ligaturen. Gibt (glyphen, fehlende Zeichen) zurück. Fehlende Zeichen entfallen.
    """
    import uharfbuzz as hb

    buf = hb.Buffer()
    buf.add_codepoints([ord(c) for c in text])  # Cluster = Index im Python-String
    buf.guess_segment_properties()
    features = {"kern": kerning}
    if tracking_units:
        features.update(liga=False, clig=False, dlig=False)
    hb.shape(font.hb_font, buf, features)

    glyphs: list[ShapedGlyph] = []
    missing: list[str] = []
    x = 0.0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions or [], strict=True):
        if info.codepoint == 0:
            char = text[info.cluster]
            if char not in missing:
                missing.append(char)
            continue
        advance = float(pos.x_advance)
        if advance:  # Akzente ohne eigenen Vorschub bleiben beim Grundzeichen
            advance += tracking_units
        name = font.tt.getGlyphName(info.codepoint)
        glyphs.append(ShapedGlyph(name, info.cluster, x + pos.x_offset, pos.y_offset, advance))
        x += advance
    return glyphs, missing
