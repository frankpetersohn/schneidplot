"""Beschreibung eines Textfelds. Unveränderlich und als JSON speicherbar."""

from __future__ import annotations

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


SIDES = ("outside", "inside")


def _check_radius(radius: float) -> None:
    if radius <= 0:
        raise ValueError("Der Radius muss größer als 0 sein.")


Arrangement = StraightArrangement | ArcArrangement | StampArrangement
ARRANGEMENTS = {"straight": StraightArrangement, "arc": ArcArrangement, "stamp": StampArrangement}


def _arrangement_from_dict(data: dict) -> Arrangement:
    kind = data.get("type")
    if kind not in ARRANGEMENTS:
        raise ValueError(f"Unbekannte Textanordnung: {kind!r}")
    cls = ARRANGEMENTS[kind]
    known = {f.name for f in fields(cls)}
    return cls(
        **{k: float(v) if k.endswith(("_mm", "_deg")) else str(v) for k, v in data.items() if k in known}
    )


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
