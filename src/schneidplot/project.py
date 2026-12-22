"""
Projektdatei (.schneidplot): JSON mit Material, Schneideinstellungen und allen Elementen.

Ohne Qt. Motive aus Dateien stecken mit ihrer Geometrie im Projekt, Texte als TextSpec.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from schneidplot import __version__
from schneidplot.plotcore import Polyline
from schneidplot.text.spec import TextSpec

FORMAT_VERSION = 5  # 2: Text auf Kreisbogen und Stempel, 3: Bézierkurve, 4: Pfad aus Motiv,
# 5: Schneidgeschwindigkeit
SUFFIX = ".schneidplot"


class ProjectError(ValueError):
    """Projektdatei lässt sich nicht lesen. Der Text ist für die Anzeige gedacht."""


@dataclass(frozen=True)
class Transform:
    x: float = 0.0
    y: float = 0.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    rotation_deg: int = 0
    mirrored: bool = False


@dataclass(frozen=True)
class ImportElement:
    name: str
    polylines: list[Polyline]
    transform: Transform = Transform()


@dataclass(frozen=True)
class TextElement:
    spec: TextSpec
    transform: Transform = Transform()


@dataclass(frozen=True)
class Material:
    length_x_mm: float = 1000.0
    width_y_mm: float = 600.0


@dataclass(frozen=True)
class Cutting:
    overcut_mm: float = 1.0
    segment_mm: float = 0.5
    inner_first: bool = True
    weed_frame: bool = False
    weed_margin_mm: float = 5.0
    speed_cm_s: int = 0  # 0 = Einstellung am Gerät, sonst wird VS gesendet


@dataclass(frozen=True)
class Project:
    material: Material = Material()
    cutting: Cutting = Cutting()
    items: list[ImportElement | TextElement] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Speichern
# --------------------------------------------------------------------------- #


def to_dict(project: Project) -> dict:
    items = []
    for item in project.items:
        if isinstance(item, TextElement):
            items.append({"type": "text", "transform": asdict(item.transform), "spec": item.spec.to_dict()})
        else:
            polylines = [
                {"closed": closed, "points": [list(p) for p in pts]} for pts, closed in item.polylines
            ]
            items.append(
                {
                    "type": "import",
                    "name": item.name,
                    "transform": asdict(item.transform),
                    "polylines": polylines,
                }
            )
    return {
        "format_version": FORMAT_VERSION,
        "app_version": __version__,
        "material": asdict(project.material),
        "cutting": asdict(project.cutting),
        "items": items,
    }


def save_project(project: Project, path: str | Path) -> None:
    """Schreibt erst eine Nebendatei, damit ein Abbruch das alte Projekt nicht zerstört."""
    data = json.dumps(to_dict(project), ensure_ascii=False, allow_nan=False)
    tmp = f"{path}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(data)
        os.replace(tmp, path)
    except OSError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# --------------------------------------------------------------------------- #
# Laden
# --------------------------------------------------------------------------- #


def load_project(path: str | Path) -> Project:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as e:
        raise ProjectError(f"Die Datei lässt sich nicht öffnen: {e.strerror or e}") from e
    except ValueError as e:
        raise ProjectError("Die Datei ist beschädigt oder kein SchneidPlot-Projekt.") from e
    return from_dict(data)


def from_dict(data: dict) -> Project:
    version = data.get("format_version") if isinstance(data, dict) else None
    if not isinstance(version, int) or version < 1:
        raise ProjectError("Die Datei ist kein SchneidPlot-Projekt.")
    if version > FORMAT_VERSION:
        raise ProjectError(
            f"Das Projekt stammt aus einer neueren Version ({data.get('app_version', 'unbekannt')}). "
            "Bitte SchneidPlot aktualisieren."
        )
    try:
        m, c = data.get("material", {}), data.get("cutting", {})
        dm, dc = Material(), Cutting()
        return Project(
            Material(
                _number(m.get("length_x_mm", dm.length_x_mm)), _number(m.get("width_y_mm", dm.width_y_mm))
            ),
            Cutting(
                _number(c.get("overcut_mm", dc.overcut_mm)),
                _number(c.get("segment_mm", dc.segment_mm)),
                bool(c.get("inner_first", dc.inner_first)),
                bool(c.get("weed_frame", dc.weed_frame)),
                _number(c.get("weed_margin_mm", dc.weed_margin_mm)),
                _speed(c.get("speed_cm_s", dc.speed_cm_s)),
            ),
            [_item(i) for i in data.get("items", [])],
        )
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise ProjectError(f"Das Projekt enthält ungültige Daten: {e}") from e


def _number(v) -> float:
    v = float(v)
    if not math.isfinite(v):
        raise ValueError("ungültige Zahl")
    return v


def _speed(v) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise ValueError("ungültige Geschwindigkeit")
    return v


def _item(d: dict) -> ImportElement | TextElement:
    t = d.get("transform", {})
    transform = Transform(
        _number(t.get("x", 0)),
        _number(t.get("y", 0)),
        _number(t.get("scale_x", 1)),
        _number(t.get("scale_y", 1)),
        int(t.get("rotation_deg", 0)) % 360,
        bool(t.get("mirrored", False)),
    )
    if not transform.scale_x or not transform.scale_y:
        raise ValueError("Skalierung 0")
    if d["type"] == "text":
        return TextElement(TextSpec.from_dict(d["spec"]), transform)
    if d["type"] != "import":
        raise ValueError(f"unbekanntes Element {d['type']!r}")
    polylines = [
        ([(_number(x), _number(y)) for x, y in p["points"]], bool(p["closed"])) for p in d["polylines"]
    ]
    if not polylines or any(len(pts) < 2 for pts, _ in polylines):
        raise ValueError("Motiv ohne Konturen")
    return ImportElement(str(d.get("name", "Motiv")), polylines, transform)
