#!/usr/bin/env python3
"""
DIAGNOSE-WERKZEUG (eigenständig, ohne GUI) – erster Hardwaretest aus der Entstehungsphase.
Für den Alltag ist die Anwendung SchneidPlot gedacht. Achtung: Die SVG-Ausrichtung
dieses Skripts entspricht NICHT der Sicht von vorn in SchneidPlot.

Mimaki CG-60SR Sender: Testquadrat, HPGL-Dateien oder SVG (MGL-IIc / HP-GL)
per RAW-Druck über die Windows-Druckerwarteschlange.

Voraussetzungen (Windows):
  - Mimaki Driver (USB-Gerätetreiber) und CG-60SR Printer Driver installiert
  - Am Plotter: Befehlsmodus "MGL-IIc" (FUNCTION > SETUP > COMMAND)
  - pip install pywin32

Beispiele:
  python mimaki_testquadrat.py --list
  python mimaki_testquadrat.py --dry-run
  python mimaki_testquadrat.py --printer "Mimaki CG-60SR" --size 50
  python mimaki_testquadrat.py --save test.plt     (nur Datei schreiben)
  python mimaki_testquadrat.py --printer "MIMAKI CG-60SR" --file motiv.hpgl
  python mimaki_testquadrat.py --printer "MIMAKI CG-60SR" --svg motiv.svg  (pip install svgelements)

Hinweis: Druck, Geschwindigkeit und Messer-Offset kommen aus den
Werkzeugeinstellungen am Plotter (CUT1..CUT3) – das Skript setzt sie nicht.
"""

import argparse
import sys

# Schrittweite: HP-GL-Standard = 0,025 mm pro Einheit (40 Einheiten/mm).
# Am CG-60SR ist die Schrittweite für MGL-IIc einstellbar (0,025 oder 0,01 mm).
# Wenn das Quadrat 2,5x zu groß/klein wird: --step anpassen.
DEFAULT_STEP_MM = 0.025


def mm(value_mm: float, step_mm: float) -> int:
    """Millimeter in Plotter-Einheiten umrechnen."""
    return round(value_mm / step_mm)


def build_square(size_mm: float, offset_mm: float, overcut_mm: float,
                 step_mm: float, with_cross: bool) -> str:
    """Erzeugt MGL-IIc/HP-GL für ein Quadrat (plus optional ein Kreuz in der Mitte)."""
    o = mm(offset_mm, step_mm)
    s = mm(size_mm, step_mm)
    oc = mm(overcut_mm, step_mm)

    x0, y0 = o, o
    x1, y1 = o + s, o + s

    cmds = [
        "IN",                     # Initialisieren
        "SP1",                    # Werkzeug 1 wählen
        f"PU{x0},{y0}",           # Messer hoch, zum Startpunkt
        # Quadrat schneiden, am Ende um 'overcut' über den Startpunkt hinaus,
        # damit die Ecke sauber durchtrennt ist
        f"PD{x1},{y0},{x1},{y1},{x0},{y1},{x0},{y0},{x0 + oc},{y0}",
        "PU",
    ]

    if with_cross:
        cx, cy = o + s // 2, o + s // 2
        arm = mm(size_mm * 0.2, step_mm)
        cmds += [
            f"PU{cx - arm},{cy}", f"PD{cx + arm},{cy}", "PU",
            f"PU{cx},{cy - arm}", f"PD{cx},{cy + arm}", "PU",
        ]

    cmds += [
        "PU0,0",                  # zurück zum Ursprung, Messer oben
        "SP0",                    # Werkzeug ablegen
    ]
    return ";".join(cmds) + ";"


def svg_to_hpgl(svg_file: str, step_mm: float, offset_mm: float, overcut_mm: float,
                tolerance_mm: float = 0.5, mirror: bool = False, rotate: bool = False) -> str:
    """
    Wandelt alle sichtbaren Pfade/Formen einer SVG in MGL-IIc/HP-GL um.
    - Kurven werden in Linienstücke von max. tolerance_mm Länge zerlegt.
    - Kleine Teile (Innenkonturen, z. B. das Loch im "O") werden zuerst geschnitten.
    - Das Motiv wird so verschoben, dass seine linke untere Ecke bei 'offset_mm' liegt.
    Benötigt: pip install svgelements
    """
    import math

    from svgelements import SVG, Close, Line, Move, Path, Shape, Text

    PX_TO_MM = 25.4 / 96.0  # svgelements rechnet intern in px (96 dpi)
    svg = SVG.parse(svg_file, reify=True, ppi=96)

    polylines = []   # Liste von (Punkte in mm, geschlossen?)
    text_count = 0
    for el in svg.elements():
        if isinstance(el, Text):
            text_count += 1
            continue
        if not isinstance(el, Shape):
            continue
        if el.values.get("visibility") in ("hidden", "collapse") or el.values.get("display") == "none":
            continue
        path = Path(el)
        path.reify()
        for sub in path.as_subpaths():
            pts, closed = [], False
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
                    n = max(2, math.ceil(length_mm / tolerance_mm))
                    for i in range(1, n + 1):
                        p = seg.point(i / n)
                        pts.append((p.x, p.y))
            if len(pts) < 2:
                continue
            pts = [(x * PX_TO_MM, y * PX_TO_MM) for x, y in pts]
            if not closed and math.dist(pts[0], pts[-1]) < 0.01:
                closed = True
            polylines.append((pts, closed))

    if text_count:
        print(f"WARNUNG: {text_count} Textobjekt(e) ignoriert – in Inkscape erst "
              f"'Pfad > Objekt in Pfad' anwenden.", file=sys.stderr)
    if not polylines:
        raise ValueError("Keine schneidbaren Pfade in der SVG gefunden.")

    # Koordinaten transformieren: SVG hat Y nach unten, Plotter Y nach oben
    all_x = [x for pts, _ in polylines for x, _ in pts]
    all_y = [y for pts, _ in polylines for _, y in pts]
    min_x, max_y = min(all_x), max(all_y)

    def transform(x, y):
        px, py = x - min_x, max_y - y
        if mirror:
            py = (max_y - min(all_y)) - py
        if rotate:
            px, py = py, px
        return px + offset_mm, py + offset_mm

    # Kleine Teile zuerst (Innenkonturen vor Außenkonturen)
    def bbox_area(item):
        pts = item[0]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (max(xs) - min(xs)) * (max(ys) - min(ys))
    polylines.sort(key=bbox_area)

    cmds = ["IN", "SP1"]
    for pts, closed in polylines:
        pts = [transform(x, y) for x, y in pts]
        # Überschnitt bei geschlossenen Konturen: ein Stück weiter entlang der Kontur
        if closed and overcut_mm > 0:
            remaining = overcut_mm
            for a, b in zip(pts, pts[1:], strict=False):
                d = math.dist(a, b)
                if d == 0:
                    continue
                if d >= remaining:
                    t = remaining / d
                    pts = pts + [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)]
                    break
                pts = pts + [b]
                remaining -= d
        units = [(mm(x, step_mm), mm(y, step_mm)) for x, y in pts]
        cmds.append(f"PU{units[0][0]},{units[0][1]}")
        cmds.append("PD" + ",".join(f"{x},{y}" for x, y in units[1:]))
        cmds.append("PU")
    cmds += ["PU0,0", "SP0"]

    w = max(all_x) - min_x
    h = max_y - min(all_y)
    print(f"SVG: {len(polylines)} Kontur(en), Größe {w:.1f} x {h:.1f} mm", file=sys.stderr)
    return ";".join(cmds) + ";"


def list_printers() -> None:
    import win32print
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    for p in win32print.EnumPrinters(flags):
        print(p[2])


def send_raw(printer_name: str, data: bytes, job_name: str = "Mimaki Testquadrat") -> None:
    """Sendet Bytes unverändert (RAW) an die Windows-Druckerwarteschlange."""
    import win32print
    handle = win32print.OpenPrinter(printer_name)
    try:
        win32print.StartDocPrinter(handle, 1, (job_name, None, "RAW"))
        try:
            win32print.StartPagePrinter(handle)
            written = win32print.WritePrinter(handle, data)
            win32print.EndPagePrinter(handle)
        finally:
            win32print.EndDocPrinter(handle)
    finally:
        win32print.ClosePrinter(handle)
    print(f"{written} Bytes an '{printer_name}' gesendet.")


def main() -> int:
    ap = argparse.ArgumentParser(description="Testquadrat für Mimaki CG-60SR (MGL-IIc/HP-GL)")
    ap.add_argument("--printer", help="Name des Windows-Druckers (Standard: Standarddrucker)")
    ap.add_argument("--list", action="store_true", help="Installierte Drucker auflisten")
    ap.add_argument("--size", type=float, default=50.0, help="Kantenlänge in mm (Standard 50)")
    ap.add_argument("--offset", type=float, default=10.0, help="Abstand vom Ursprung in mm (Standard 10)")
    ap.add_argument("--overcut", type=float, default=1.0, help="Überschnitt in mm (Standard 1)")
    ap.add_argument("--step", type=float, default=DEFAULT_STEP_MM,
                    help="Schrittweite mm/Einheit (0.025 oder 0.01, Standard 0.025)")
    ap.add_argument("--no-cross", action="store_true", help="Kein Kreuz in der Mitte")
    ap.add_argument("--dry-run", action="store_true", help="Nur Befehle anzeigen, nichts senden")
    ap.add_argument("--save", metavar="DATEI", help="Befehle in Datei schreiben statt senden")
    ap.add_argument("--file", metavar="HPGL",
                    help="Vorhandene HPGL-Datei (z. B. Inkscape-Export) senden statt Testquadrat")
    ap.add_argument("--svg", metavar="SVG", help="SVG-Datei umwandeln und senden (pip install svgelements)")
    ap.add_argument("--tolerance", type=float, default=0.5,
                    help="Max. Segmentlänge für Kurven in mm (Standard 0.5, kleiner = feiner)")
    ap.add_argument("--mirror", action="store_true", help="SVG-Motiv spiegeln")
    ap.add_argument("--rotate", action="store_true", help="SVG-Motiv um 90° drehen (X/Y tauschen)")
    args = ap.parse_args()

    if args.list:
        list_printers()
        return 0

    if args.svg:
        hpgl = svg_to_hpgl(args.svg, args.step, args.offset, args.overcut,
                           args.tolerance, args.mirror, args.rotate)
    elif args.file:
        with open(args.file, encoding="ascii", errors="ignore") as f:
            hpgl = f.read().strip()
        if not hpgl.endswith(";"):
            hpgl += ";"
        # Sicherheitshalber am Ende Messer hoch und zurück zum Ursprung
        hpgl += "PU;PU0,0;SP0;"
    else:
        hpgl = build_square(args.size, args.offset, args.overcut, args.step,
                            with_cross=not args.no_cross)

    if args.dry_run:
        print(hpgl.replace(";", ";\n"))
        return 0

    data = hpgl.encode("ascii")

    if args.save:
        with open(args.save, "wb") as f:
            f.write(data)
        print(f"Gespeichert: {args.save} ({len(data)} Bytes)")
        return 0

    if sys.platform != "win32":
        print("RAW-Druck geht nur unter Windows. Nutze --dry-run oder --save.")
        return 1

    printer = args.printer
    if not printer:
        import win32print
        printer = win32print.GetDefaultPrinter()
        print(f"Kein Drucker angegeben – verwende Standarddrucker: {printer}")

    send_raw(printer, data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
