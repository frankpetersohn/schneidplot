"""
plotcore – Kernfunktionen für den Mimaki CG-60SR (MGL-IIc / HP-GL)

- SVG und HPGL einlesen  -> Polylinien in mm (Y nach oben, linke untere Ecke = 0,0)
- Polylinien -> MGL-IIc/HP-GL erzeugen (Schneidreihenfolge, Überschnitt)
- RAW-Druck über die Windows-Druckerwarteschlange

Eine Polylinie ist ein Tupel (punkte, geschlossen), punkte = [(x_mm, y_mm), ...]
"""

from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass, field
from typing import NamedTuple

Polyline = tuple[list[tuple[float, float]], bool]

PX_TO_MM = 25.4 / 96.0  # svgelements rechnet intern in px (96 dpi)


# --------------------------------------------------------------------------- #
# Hilfsfunktionen
# --------------------------------------------------------------------------- #


def bbox(polylines: list[Polyline]) -> tuple[float, float, float, float]:
    xs = [x for pts, _ in polylines for x, _ in pts]
    ys = [y for pts, _ in polylines for _, y in pts]
    return min(xs), min(ys), max(xs), max(ys)


def normalize(polylines: list[Polyline]) -> list[Polyline]:
    """Verschiebt alles so, dass die linke untere Ecke bei (0,0) liegt."""
    x0, y0, _, _ = bbox(polylines)
    return [([(round(x - x0, 4), round(y - y0, 4)) for x, y in pts], closed) for pts, closed in polylines]


# --------------------------------------------------------------------------- #
# SVG
# --------------------------------------------------------------------------- #


def load_svg(path: str, segment_mm: float = 0.5) -> tuple[list[Polyline], list[str]]:
    """
    Liest alle sichtbaren Formen einer SVG. Kurven werden in Linienstücke von
    höchstens 'segment_mm' zerlegt. Gibt (polylinien, warnungen) zurück.
    """
    from svgelements import SVG, Close, Line, Move, Path, Shape, Text

    svg = SVG.parse(path, reify=True, ppi=96)
    polylines: list[Polyline] = []
    warnings: list[str] = []
    text_count = 0

    for el in svg.elements():
        if isinstance(el, Text):
            text_count += 1
            continue
        if not isinstance(el, Shape):
            continue
        if el.values.get("visibility") in ("hidden", "collapse") or el.values.get("display") == "none":
            continue
        p = Path(el)
        p.reify()
        for sub in p.as_subpaths():
            pts: list[tuple[float, float]] = []
            closed = False
            for seg in sub:
                if isinstance(seg, Move):
                    pts.append((seg.end.x, seg.end.y))
                elif isinstance(seg, Close):
                    closed = True
                    if pts and (seg.end.x, seg.end.y) != pts[-1]:
                        pts.append((seg.end.x, seg.end.y))
                elif isinstance(seg, Line):
                    pts.append((seg.end.x, seg.end.y))
                else:  # Bézier, Bogen …
                    length_mm = (seg.length(error=1e-4) or 0) * PX_TO_MM
                    n = max(2, math.ceil(length_mm / segment_mm))
                    for i in range(1, n + 1):
                        q = seg.point(i / n)
                        pts.append((q.x, q.y))
            if len(pts) < 2:
                continue
            # px -> mm und in Plotterachsen drehen, so dass das Motiv in der
            # Sicht von vorn (Ursprung unten rechts) richtig herum liegt:
            # SVG rechts -> Plotter -Y,  SVG unten -> Plotter -X
            pts = [(-y * PX_TO_MM, -x * PX_TO_MM) for x, y in pts]
            if not closed and math.dist(pts[0], pts[-1]) < 0.01:
                closed = True
            polylines.append((pts, closed))

    if text_count:
        warnings.append(
            f"{text_count} Textobjekt(e) ignoriert – in Inkscape erst „Pfad › Objekt in Pfad“ anwenden."
        )
    if not polylines:
        raise ValueError("Keine schneidbaren Pfade in der SVG gefunden.")
    return normalize(polylines), warnings


# --------------------------------------------------------------------------- #
# HPGL
# --------------------------------------------------------------------------- #

_CMD = re.compile(r"([A-Za-z]{2})([^A-Za-z;]*)")


def load_hpgl(path: str, step_mm: float = 0.025) -> tuple[list[Polyline], list[str]]:
    """Liest PU/PD/PA/PR aus einer HPGL-Datei (z. B. Inkscape-Export)."""
    with open(path, encoding="ascii", errors="ignore") as f:
        text = f.read()

    polylines: list[Polyline] = []
    current: list[tuple[float, float]] = []
    x = y = 0.0
    pen_down = False
    absolute = True
    ignored: set[str] = set()

    def flush():
        nonlocal current
        if len(current) >= 2:
            closed = math.dist(current[0], current[-1]) < 0.01
            polylines.append((current, closed))
        current = []

    for cmd, args in _CMD.findall(text):
        cmd = cmd.upper()
        nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", args)]
        if cmd in ("PU", "PD"):
            if cmd == "PU":
                flush()
                pen_down = False
            else:
                if not pen_down:
                    current = [(x * step_mm, y * step_mm)]
                pen_down = True
            for i in range(0, len(nums) - 1, 2):
                if absolute:
                    x, y = nums[i], nums[i + 1]
                else:
                    x, y = x + nums[i], y + nums[i + 1]
                if pen_down:
                    current.append((x * step_mm, y * step_mm))
        elif cmd == "PA":
            absolute = True
        elif cmd == "PR":
            absolute = False
        elif cmd in ("IN", "SP", "VS", "FS"):
            pass
        else:
            ignored.add(cmd)
    flush()

    warnings = []
    if ignored:
        warnings.append("Nicht unterstützte HPGL-Befehle ignoriert: " + ", ".join(sorted(ignored)))
    if not polylines:
        raise ValueError("Keine Schneidpfade in der HPGL-Datei gefunden.")
    return normalize(polylines), warnings


# --------------------------------------------------------------------------- #
# HPGL erzeugen
# --------------------------------------------------------------------------- #


def _with_overcut(pts: list[tuple[float, float]], overcut_mm: float) -> list[tuple[float, float]]:
    """Geschlossene Kontur um 'overcut_mm' entlang der Kontur weiterführen."""
    remaining = overcut_mm
    out = list(pts)
    for a, b in zip(pts, pts[1:], strict=False):
        d = math.dist(a, b)
        if d == 0:
            continue
        if d >= remaining:
            t = remaining / d
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            break
        out.append(b)
        remaining -= d
    return out


def to_hpgl(
    polylines: list[Polyline],
    step_mm: float = 0.025,
    overcut_mm: float = 1.0,
    sort_inner_first: bool = True,
    speed_cm_s: int = 0,
) -> str:
    """Erzeugt MGL-IIc/HP-GL. Koordinaten in mm relativ zum Plotter-Ursprung.

    speed_cm_s = 0: kein VS, es gilt die Geschwindigkeit aus CUT1 bis CUT3 am Gerät.
    """

    def area(item: Polyline) -> float:
        x0, y0, x1, y1 = bbox([item])
        return (x1 - x0) * (y1 - y0)

    items = sorted(polylines, key=area) if sort_inner_first else list(polylines)

    def u(v: float) -> int:
        return round(v / step_mm)

    cmds = ["IN", "SP1"]
    if speed_cm_s > 0:
        cmds.append(f"VS{int(speed_cm_s)}")
    for pts, closed in items:
        if closed and overcut_mm > 0:
            pts = _with_overcut(pts, overcut_mm)
        units = [(u(x), u(y)) for x, y in pts]
        # doppelte aufeinanderfolgende Punkte entfernen
        dedup = [units[0]] + [p for i, p in enumerate(units[1:], 1) if p != units[i - 1]]
        if len(dedup) < 2:
            continue
        cmds.append(f"PU{dedup[0][0]},{dedup[0][1]}")
        cmds.append("PD" + ",".join(f"{x},{y}" for x, y in dedup[1:]))
        cmds.append("PU")
    cmds += ["PU0,0", "SP0"]
    return ";".join(cmds) + ";"


def cut_length_mm(polylines: list[Polyline]) -> float:
    return sum(math.dist(a, b) for pts, _ in polylines for a, b in zip(pts, pts[1:], strict=False))


# --------------------------------------------------------------------------- #
# Senden (Windows)
# --------------------------------------------------------------------------- #


def list_printers() -> list[str]:
    if sys.platform != "win32":
        return []
    try:
        import win32print
    except ImportError:
        return []
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    return [p[2] for p in win32print.EnumPrinters(flags)]


class Sent(NamedTuple):
    written: int  # Bytes
    job_id: int  # Auftragsnummer in der Windows-Warteschlange


def send_raw(printer_name: str, data: bytes, job_name: str = "SchneidPlot") -> Sent:
    """Sendet Bytes unverändert (RAW) an die Windows-Druckerwarteschlange."""
    import win32print

    handle = win32print.OpenPrinter(printer_name)
    try:
        job_id = win32print.StartDocPrinter(handle, 1, (job_name, None, "RAW"))
        try:
            win32print.StartPagePrinter(handle)
            written = win32print.WritePrinter(handle, data)
            win32print.EndPagePrinter(handle)
        finally:
            win32print.EndDocPrinter(handle)
    finally:
        win32print.ClosePrinter(handle)
    return Sent(written, job_id)


# --------------------------------------------------------------------------- #
# Warteschlange prüfen (Windows)
#
# Der RAW-Druck kommt ohne Fehler zurück, sobald die Daten in der Warteschlange
# liegen. Ob der Plotter sie annimmt, steht nur im Status der Aufträge. Ein Auftrag
# mit Fehler bleibt stehen und blockiert alle späteren (Dezember 2026).
# --------------------------------------------------------------------------- #

# Statusbits aus winspool.h, hier fest, damit die Auswertung ohne pywin32 testbar ist
JOB_STATUS_PAUSED = 0x1
JOB_STATUS_ERROR = 0x2
JOB_STATUS_DELETING = 0x4
JOB_STATUS_PRINTING = 0x10
JOB_STATUS_OFFLINE = 0x20
JOB_STATUS_PAPEROUT = 0x40
JOB_STATUS_PRINTED = 0x80
JOB_STATUS_DELETED = 0x100
JOB_STATUS_BLOCKED_DEVQ = 0x200
JOB_STATUS_USER_INTERVENTION = 0x400
JOB_STATUS_COMPLETE = 0x1000

PRINTER_STATUS_PAUSED = 0x1
PRINTER_STATUS_ERROR = 0x2
PRINTER_STATUS_PAPER_JAM = 0x8
PRINTER_STATUS_PAPER_OUT = 0x10
PRINTER_STATUS_OFFLINE = 0x80
PRINTER_STATUS_USER_INTERVENTION = 0x100000
PRINTER_STATUS_NOT_AVAILABLE = 0x1000
PRINTER_ATTRIBUTE_WORK_OFFLINE = 0x400

_PRINTER_PROBLEMS = (
    (PRINTER_STATUS_ERROR, "Fehler"),
    (PRINTER_STATUS_OFFLINE, "offline"),
    (PRINTER_STATUS_NOT_AVAILABLE, "nicht verfügbar"),
    (PRINTER_STATUS_PAUSED, "angehalten"),
    (PRINTER_STATUS_PAPER_OUT, "kein Material"),
    (PRINTER_STATUS_PAPER_JAM, "Materialstau"),
    (PRINTER_STATUS_USER_INTERVENTION, "Eingriff am Gerät nötig"),
)

_JOB_PROBLEMS = (
    (JOB_STATUS_ERROR, "Fehler"),
    (JOB_STATUS_OFFLINE, "offline"),
    (JOB_STATUS_BLOCKED_DEVQ, "vom Treiber blockiert"),
    (JOB_STATUS_PAUSED, "angehalten"),
    (JOB_STATUS_PAPEROUT, "kein Material"),
    (JOB_STATUS_USER_INTERVENTION, "Eingriff am Gerät nötig"),
)


def printer_problem(status: int, attributes: int) -> str | None:
    """Klartext für einen Drucker, der nicht bereit ist, sonst None."""
    texts = [text for bit, text in _PRINTER_PROBLEMS if status & bit]
    if attributes & PRINTER_ATTRIBUTE_WORK_OFFLINE and "offline" not in texts:
        texts.append("offline")
    return ", ".join(texts) or None


@dataclass
class QueueJob:
    job_id: int
    document: str
    status: int
    status_text: str = ""  # Text, den der Port-Monitor selbst setzt

    @property
    def problem(self) -> str | None:
        texts = [text for bit, text in _JOB_PROBLEMS if self.status & bit]
        if self.status_text:
            texts.append(self.status_text)
        return ", ".join(texts) or None

    @property
    def done(self) -> bool:
        return bool(self.status & (JOB_STATUS_PRINTED | JOB_STATUS_COMPLETE | JOB_STATUS_DELETED))


@dataclass
class QueueState:
    printer_problem: str | None
    jobs: list[QueueJob] = field(default_factory=list)

    def job(self, job_id: int) -> QueueJob | None:
        return next((j for j in self.jobs if j.job_id == job_id), None)

    def warnings(self, ignore_job: int | None = None) -> list[str]:
        """Hinweise vor dem Senden: Drucker nicht bereit, alte Aufträge, blockierende Fehler."""
        out = []
        if self.printer_problem:
            out.append(f"Der Drucker meldet: {self.printer_problem}.")
        old = [j for j in self.jobs if j.job_id != ignore_job and not j.done]
        if old:
            n = f"{len(old)} ältere Aufträge liegen" if len(old) > 1 else "1 älterer Auftrag liegt"
            out.append(f"{n} noch in der Warteschlange und werden zuerst geschnitten.")
        for j in old:
            if j.problem:
                out.append(
                    f"Auftrag Nr. {j.job_id} („{j.document}“) meldet: {j.problem}. "
                    "Er blockiert die Warteschlange."
                )
        return out


def queue_state(printer_name: str) -> QueueState | None:
    """Status des Druckers und seiner Aufträge. None, wenn er sich nicht abfragen lässt."""
    if sys.platform != "win32":
        return None
    try:
        import win32print
    except ImportError:
        return None
    handle = win32print.OpenPrinter(printer_name)
    try:
        info = win32print.GetPrinter(handle, 2)
        raw = win32print.EnumJobs(handle, 0, -1, 1)
    finally:
        win32print.ClosePrinter(handle)
    jobs = [
        QueueJob(j["JobId"], j.get("pDocument") or "", j.get("Status") or 0, j.get("pStatus") or "")
        for j in raw
    ]
    return QueueState(printer_problem(info.get("Status") or 0, info.get("Attributes") or 0), jobs)
