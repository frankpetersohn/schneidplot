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


ARRANGEMENTS = {"straight": StraightArrangement}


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
    arrangement: StraightArrangement = field(default_factory=StraightArrangement)
    weed_frame: bool = False
    weed_frame_margin_mm: float = 5.0
    weed_lines_rows: bool = False
    weed_lines_words: bool = False
    cut_guide: bool = False  # Leitlinie mitschneiden, wirkt ab Phase 2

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
        arrangement = dict(values.get("arrangement") or {"type": "straight"})
        kind = arrangement.get("type")
        if kind not in ARRANGEMENTS:
            raise ValueError(f"Unbekannte Textanordnung: {kind!r}")
        values["arrangement"] = ARRANGEMENTS[kind](**arrangement)
        for name in ("cap_height_mm", "line_spacing_pct", "tracking_pct", "weed_frame_margin_mm"):
            if name in values:
                values[name] = float(values[name])
        if values.get("fit_width_mm") is not None:
            values["fit_width_mm"] = float(values["fit_width_mm"])
        return cls(**values)
