"""
Schriftindex: installierte Schriften finden, Namen und Schnitte lesen, zwischenspeichern.

Der Index enthält nur Metadaten. Umrisse und Shaping brauchen eine geladene Schrift
(load_font), die im Speicher gehalten wird.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from functools import cached_property, lru_cache
from io import BytesIO
from pathlib import Path

from schneidplot.text.spec import FontRef

log = logging.getLogger(__name__)

FONT_SUFFIXES = (".ttf", ".otf", ".ttc", ".otc")
CACHE_VERSION = 1


@dataclass(frozen=True)
class FontFace:
    """Ein Schriftschnitt: Datei, Nummer in der Sammlung (TTC) und ggf. Variationsachsen."""

    family: str
    style: str
    weight: int
    italic: bool
    path: str
    index: int = 0
    variations: tuple[tuple[str, float], ...] = ()

    @property
    def bold(self) -> bool:
        return self.weight >= 600

    def ref(self) -> FontRef:
        return FontRef(self.family, self.style, os.path.basename(self.path))


# --------------------------------------------------------------------------- #
# Ordner
# --------------------------------------------------------------------------- #


def system_font_dirs() -> list[Path]:
    home = Path.home()
    if sys.platform == "win32":
        dirs = [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"]
        if local := os.environ.get("LOCALAPPDATA"):
            dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
        return dirs
    return [
        Path("/usr/share/fonts"),
        Path("/usr/local/share/fonts"),
        home / ".local" / "share" / "fonts",
        home / ".fonts",
    ]


def default_cache_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
        return base / "SchneidPlot" / "fonts.json"
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "schneidplot" / "fonts.json"


# --------------------------------------------------------------------------- #
# Metadaten lesen
# --------------------------------------------------------------------------- #


def read_faces(path: str) -> list[FontFace]:
    """Liest alle Schnitte einer Datei. Wirft eine Ausnahme, wenn sie defekt ist."""
    from fontTools.ttLib import TTCollection, TTFont

    if path.lower().endswith((".ttc", ".otc")):
        with TTCollection(path, lazy=True) as collection:
            return [f for i, font in enumerate(collection.fonts) for f in _faces_of(font, path, i)]
    with TTFont(path, lazy=True) as font:
        return _faces_of(font, path, 0)


def _faces_of(font, path: str, index: int) -> list[FontFace]:
    if not any(tag in font for tag in ("glyf", "CFF ", "CFF2")):
        return []  # reine Bitmapschrift
    names = font["name"]
    family = names.getDebugName(16) or names.getDebugName(1)
    if not family:
        raise ValueError("kein Familienname")
    style = names.getDebugName(17) or names.getDebugName(2) or "Regular"
    weight, italic = 400, False
    if "OS/2" in font:
        weight = font["OS/2"].usWeightClass
        italic = bool(font["OS/2"].fsSelection & 1)
    elif "head" in font:
        weight = 700 if font["head"].macStyle & 1 else 400
        italic = bool(font["head"].macStyle & 2)

    instances = font["fvar"].instances if "fvar" in font else []
    if not instances:
        return [FontFace(family, style, weight, italic, path, index)]
    faces = []
    for instance in instances:
        axes = {tag: float(v) for tag, v in instance.coordinates.items()}
        faces.append(
            FontFace(
                family,
                names.getDebugName(instance.subfamilyNameID) or style,
                int(axes.get("wght", weight)),
                italic or axes.get("ital", 0) > 0 or axes.get("slnt", 0) != 0,
                path,
                index,
                tuple(sorted(axes.items())),
            )
        )
    return faces


# --------------------------------------------------------------------------- #
# Index
# --------------------------------------------------------------------------- #


class FontIndex:
    def __init__(self, dirs: Iterable[Path | str] | None = None, cache_path: Path | str | None = None):
        self.dirs = [Path(d) for d in (system_font_dirs() if dirs is None else dirs)]
        self.cache_path = Path(cache_path) if cache_path else default_cache_path()
        self.faces: list[FontFace] = []
        self.errors: dict[str, str] = {}
        self._families: dict[str, list[FontFace]] | None = None
        self.files_read = 0  # beim letzten scan() neu eingelesene Dateien

    def scan(self, progress: Callable[[int, int], None] | None = None) -> None:
        """Sucht alle Schriften. Unveränderte Dateien kommen aus dem Cache."""
        cached = self._load_cache()
        entries: dict[str, dict] = {}
        faces: list[FontFace] = []
        errors: dict[str, str] = {}
        files = self._font_files()
        read = 0
        for i, path in enumerate(files):
            if progress:
                progress(i, len(files))
            try:
                stat = os.stat(path)
            except OSError as e:
                errors[path] = str(e)
                continue
            entry = cached.get(path)
            found = None
            try:
                if entry["mtime"] == stat.st_mtime_ns and entry["size"] == stat.st_size:
                    found = [_face_from_dict(f, path) for f in entry["faces"]]
            except (KeyError, TypeError, ValueError):
                pass  # nicht im Cache oder Eintrag beschädigt
            if found is None:
                read += 1
                entry = {"mtime": stat.st_mtime_ns, "size": stat.st_size, "faces": [], "error": ""}
                found = []
                try:
                    found = read_faces(path)
                    entry["faces"] = [_face_to_dict(f) for f in found]
                except Exception as e:  # noqa: BLE001  (defekte Schriften dürfen nichts stoppen)
                    log.warning("Schrift übersprungen: %s (%s)", path, e)
                    entry["error"] = f"{type(e).__name__}: {e}"
            if entry.get("error"):
                errors[path] = entry["error"]
            entries[path] = entry
            faces += found
        faces.sort(key=lambda f: (f.family.casefold(), f.weight, f.italic, f.style.casefold()))
        self.faces, self.errors, self.files_read = faces, errors, read
        self._families = None
        if entries != cached:
            self._save_cache(entries)

    def families(self) -> dict[str, list[FontFace]]:
        """Familie -> Schnitte, doppelte Schnitte (gleicher Name) nur einmal."""
        if self._families is None:
            result: dict[str, list[FontFace]] = {}
            for face in self.faces:
                styles = result.setdefault(face.family, [])
                if all(f.style != face.style for f in styles):
                    styles.append(face)
            self._families = result
        return self._families

    def find(self, ref: FontRef) -> FontFace | None:
        """Genau dieser Schnitt, bei mehreren Dateien bevorzugt die mit dem passenden Namen."""
        matches = [f for f in self.faces if f.family == ref.family and f.style == ref.style]
        for f in matches:
            if os.path.basename(f.path) == ref.file_hint:
                return f
        return matches[0] if matches else None

    def substitute(self, ref: FontRef) -> FontFace | None:
        """Ersatz für eine fehlende Schrift: gleiche Familie, sonst eine gängige Grotesk."""
        for family in (ref.family, "Arial", "Segoe UI", "DejaVu Sans", "Liberation Sans"):
            faces = [f for f in self.faces if f.family == family]
            if faces:
                return min(faces, key=lambda f: (f.italic, abs(f.weight - 400)))
        return self.faces[0] if self.faces else None

    # --- intern ----------------------------------------------------------- #

    def _font_files(self) -> list[str]:
        files: dict[str, None] = {}
        for d in self.dirs:
            for root, _, names in os.walk(d):
                for n in sorted(names):
                    if n.lower().endswith(FONT_SUFFIXES):
                        files[os.path.join(root, n)] = None
        return list(files)

    def _load_cache(self) -> dict[str, dict]:
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if data["version"] == CACHE_VERSION and isinstance(data["files"], dict):
                return data["files"]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.warning("Schriftcache unbrauchbar, wird neu aufgebaut: %s", e)
        return {}

    def _save_cache(self, entries: dict[str, dict]) -> None:
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_path.with_name(self.cache_path.name + ".tmp")
            tmp.write_text(
                json.dumps({"version": CACHE_VERSION, "files": entries}, ensure_ascii=False),
                encoding="utf-8",
            )
            os.replace(tmp, self.cache_path)
        except OSError as e:
            log.warning("Schriftcache nicht gespeichert: %s", e)


def _face_to_dict(face: FontFace) -> dict:
    d = asdict(face)
    del d["path"]  # steht schon als Schlüssel im Cache
    d["variations"] = [list(v) for v in face.variations]
    return d


def _face_from_dict(d: dict, path: str) -> FontFace:
    return FontFace(**{**d, "path": path, "variations": tuple((t, float(v)) for t, v in d["variations"])})


# --------------------------------------------------------------------------- #
# Geladene Schrift
# --------------------------------------------------------------------------- #


class LoadedFont:
    """Schrift im Speicher: fontTools für die Umrisse, HarfBuzz für das Shaping."""

    def __init__(self, face: FontFace):
        import uharfbuzz as hb
        from fontTools.ttLib import TTFont

        data = Path(face.path).read_bytes()  # Datei nicht offen halten
        self.face = face
        self.tt = TTFont(BytesIO(data), fontNumber=face.index, lazy=True)
        location = dict(face.variations)
        self.glyph_set = self.tt.getGlyphSet(location=location or None)
        self.units_per_em = self.tt["head"].unitsPerEm
        self.hb_font = hb.Font(hb.Face(hb.Blob(data), face.index))
        self.hb_font.scale = (self.units_per_em, self.units_per_em)
        if location:
            self.hb_font.set_variations(location)

    @cached_property
    def cap_height_units(self) -> float:
        """Versalhöhe: gemessenes „H“, ersatzweise OS/2.sCapHeight."""
        from fontTools.pens.boundsPen import BoundsPen

        # über HarfBuzz, damit auch Symbolschriften mit eigener Kodierung passen
        gid = self.hb_font.get_nominal_glyph(ord("H"))
        if gid:
            name = self.tt.getGlyphName(gid)
            pen = BoundsPen(self.glyph_set)
            self.glyph_set[name].draw(pen)
            if pen.bounds and pen.bounds[3] > pen.bounds[1]:
                return pen.bounds[3] - pen.bounds[1]
        cap = getattr(self.tt["OS/2"], "sCapHeight", 0) if "OS/2" in self.tt else 0
        return cap if cap and cap > 0 else 0.7 * self.units_per_em

    @cached_property
    def line_height_units(self) -> float:
        """Normaler Zeilenabstand der Schrift."""
        if "hhea" in self.tt:
            t = self.tt["hhea"]
            height = t.ascent - t.descent + t.lineGap
            if height > 0:
                return height
        return 1.2 * self.units_per_em


@lru_cache(maxsize=32)
def load_font(face: FontFace) -> LoadedFont:
    return LoadedFont(face)
