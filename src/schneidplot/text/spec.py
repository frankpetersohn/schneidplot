"""Beschreibung eines Textfelds. Unveränderlich und als JSON speicherbar."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field, fields

ALIGNMENTS = ("left", "center", "right")


@dataclass(frozen=True)
class FontRef:
    """Verweis auf eine Schrift. Der Dateiname ist nur ein Hinweis."""

    family: str
    style: str = "Regular"
    file_hint: str = ""


@dataclass(frozen=True)
class StraightArrangement:
    """Gerader, auch mehrzeiliger Text."""

    type: str = "straight"


@dataclass(frozen=True)
class ArcArrangement:
    """Text auf einem Kreisbogen. Der Ausrichtungspunkt des Felds ist der Mittelpunkt."""

    type: str = "arc"
    radius_mm: float = 50.0  # Leitlinie
    side: str = "outside"  # "outside": steht außen auf dem Kreis, "inside": innen
    angle_deg: float = 0.0  # Lage der Textmitte, 0 = oben, im Uhrzeigersinn
    offset_mm: float = 0.0  # Abstand der Grundlinie zur Leitlinie

    def __post_init__(self):
        _check_radius(self.radius_mm)
        if self.side not in SIDES:
            raise ValueError(f"Unbekannte Seite: {self.side!r}")


@dataclass(frozen=True)
class StampArrangement:
    """Oben und unten je ein Text im selben Ringband, beide aufrecht lesbar."""

    type: str = "stamp"
    radius_mm: float = 50.0  # Leitlinie, das Ringband beginnt 'offset_mm' weiter außen
    offset_mm: float = 0.0
    bottom_text: str = ""
    min_gap_mm: float = 5.0  # darunter gibt es eine Warnung

    def __post_init__(self):
        _check_radius(self.radius_mm)


@dataclass(frozen=True)
class BezierNode:
    """Knoten einer Bézierkurve, Anfasser relativ zum Knoten. Bei einer Ecke sind sie unabhängig."""

    x: float
    y: float
    in_dx: float = 0.0
    in_dy: float = 0.0
    out_dx: float = 0.0
    out_dy: float = 0.0
    corner: bool = False


@dataclass(frozen=True)
class BezierArrangement:
    """
    Text entlang einer freien Kurve. Koordinaten im Textsystem (x nach rechts, y nach oben)
    relativ zum Ausrichtungspunkt. Wo der Text sitzt, bestimmt TextSpec.align.
    """

    nodes: tuple[BezierNode, ...]
    type: str = "bezier"
    side: str = "left"  # "left": über der Kurve in Zeichenrichtung, "right": andere Seite
    start_mm: float = 0.0  # verschiebt den Text entlang der Kurve
    offset_mm: float = 0.0  # Abstand der Grundlinie zur Leitlinie

    def __post_init__(self):
        if len(self.nodes) < 2:
            raise ValueError("Eine Kurve braucht mindestens zwei Knoten.")
        if self.side not in CURVE_SIDES:
            raise ValueError(f"Unbekannte Seite: {self.side!r}")


@dataclass(frozen=True)
class PathArrangement:
    """
    Text entlang einer Kontur aus einem Motiv. Punkte im Textsystem relativ zum
    Ausrichtungspunkt, bei geschlossenen Pfaden im Uhrzeigersinn und ohne doppelten Endpunkt.
    """

    points: tuple[tuple[float, float], ...]
    closed: bool = False
    type: str = "path"
    side: str = "left"  # bei geschlossenen Pfaden "left" = außen, "right" = innen
    # Offen: verschiebt den Text. Geschlossen: Startpunkt, gemessen entlang der Leitlinie.
    start_mm: float = 0.0
    offset_mm: float = 0.0

    def __post_init__(self):
        if len(self.points) < (3 if self.closed else 2):
            raise ValueError("Der Pfad hat zu wenige Punkte.")
        if self.side not in CURVE_SIDES:
            raise ValueError(f"Unbekannte Seite: {self.side!r}")


SIDES = ("outside", "inside")
CURVE_SIDES = ("left", "right")


def _check_radius(radius: float) -> None:
    if radius <= 0:
        raise ValueError("Der Radius muss größer als 0 sein.")


Arrangement = StraightArrangement | ArcArrangement | StampArrangement | BezierArrangement | PathArrangement
ARRANGEMENTS = {
    "straight": StraightArrangement,
    "arc": ArcArrangement,
    "stamp": StampArrangement,
    "bezier": BezierArrangement,
    "path": PathArrangement,
}


def _finite(v) -> float:
    v = float(v)
    if not math.isfinite(v):
        raise ValueError("Ungültige Zahl in der Textanordnung.")
    return v


def _node_from_dict(d: dict) -> BezierNode:
    names = [f.name for f in fields(BezierNode) if f.name != "corner"]
    return BezierNode(**{n: _finite(d[n]) for n in names if n in d}, corner=bool(d.get("corner", False)))


def _arrangement_from_dict(data: dict) -> Arrangement:
    kind = data.get("type")
    if kind not in ARRANGEMENTS:
        raise ValueError(f"Unbekannte Textanordnung: {kind!r}")
    cls = ARRANGEMENTS[kind]
    values = {}
    for f in fields(cls):
        if f.name not in data:
            continue
        v = data[f.name]
        if f.name == "nodes":
            values[f.name] = tuple(_node_from_dict(n) for n in v)
        elif f.name == "points":
            values[f.name] = tuple((_finite(x), _finite(y)) for x, y in v)
        elif f.name == "closed":
            values[f.name] = bool(v)
        else:
            values[f.name] = _finite(v) if f.name.endswith(("_mm", "_deg")) else str(v)
    return cls(**values)


@dataclass(frozen=True)
class TextSpec:
    text: str
    font: FontRef
    synthetic_bold: bool = False
    synthetic_italic: bool = False
    cap_height_mm: float = 30.0
    align: str = "left"
    line_spacing_pct: float = 100.0  # 100 % = normaler Zeilenabstand der Schrift
    tracking_pct: float = 0.0  # zusätzliche Laufweite in % der Versalhöhe
    fit_width_mm: float | None = None  # Breite der breitesten Zeile
    arrangement: Arrangement = field(default_factory=StraightArrangement)
    weed_frame: bool = False
    weed_frame_margin_mm: float = 5.0
    weed_lines_rows: bool = False
    weed_lines_words: bool = False
    cut_guide: bool = False  # Leitlinie mitschneiden

    def __post_init__(self):
        if self.align not in ALIGNMENTS:
            raise ValueError(f"Unbekannte Ausrichtung: {self.align!r}")
        if self.cap_height_mm <= 0:
            raise ValueError("Die Versalhöhe muss größer als 0 sein.")
        if self.fit_width_mm is not None and self.fit_width_mm <= 0:
            raise ValueError("Die Einpassbreite muss größer als 0 sein.")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> TextSpec:
        """Unbekannte Felder werden übergangen, fehlende bekommen den Standardwert."""
        known = {f.name for f in fields(cls)}
        values = {k: v for k, v in data.items() if k in known}
        if "text" not in values or "font" not in values:
            raise ValueError("Textfeld ohne Text oder Schrift.")
        ref = values["font"]
        values["font"] = FontRef(
            str(ref["family"]), str(ref.get("style", "Regular")), str(ref.get("file_hint", ""))
        )
        values["arrangement"] = _arrangement_from_dict(values.get("arrangement") or {"type": "straight"})
        for name in ("cap_height_mm", "line_spacing_pct", "tracking_pct", "weed_frame_margin_mm"):
            if name in values:
                values[name] = float(values[name])
        if values.get("fit_width_mm") is not None:
            values["fit_width_mm"] = float(values["fit_width_mm"])
        return cls(**values)
