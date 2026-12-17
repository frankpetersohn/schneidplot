# Architektur

```
 SVG / HPGL-Datei
        │  plotcore.load_svg() / load_hpgl()
        ▼
 Polylinien in mm  ──────────────►  JobItem (Qt)  ── verschieben, skalieren, drehen, spiegeln
 (Ursprung 0,0)                        │  sceneTransform()
                                        ▼
                              Polylinien in Plotterkoordinaten
                                        │  plotcore.to_hpgl()
                                        ▼
                              MGL-IIc-Text  ──►  plotcore.send_raw()  ──►  Windows-Spooler  ──►  Plotter
                                             └─►  Datei (.hpgl)
```

## Schichten

**`plotcore.py` (ohne Qt).** Enthält reine Funktionen und lässt sich mit pytest gut testen. Eine spätere Weboberfläche oder ein Schneide-Server auf einem Raspberry Pi kann sie direkt nutzen.

| Funktion | Aufgabe |
|---|---|
| `load_svg(path, segment_mm)` | svgelements wendet Transformationen, viewBox und Einheiten an. Kurven werden in Linienstücke von höchstens `segment_mm` zerlegt. Texte überspringt die Funktion mit einer Warnung. |
| `load_hpgl(path, step_mm)` | Versteht PU/PD/PA/PR. Andere Befehle meldet sie als Warnung. |
| `to_hpgl(polylines, step_mm, overcut_mm, sort_inner_first)` | Sortiert nach Fläche der Bounding Box (kleine Teile zuerst) und hängt bei geschlossenen Konturen den Überschnitt an. |
| `send_raw(printer, data)` | win32print im RAW-Modus |

**`text/` (ohne Qt).** Macht aus einer `TextSpec` Polylinien in derselben Form wie `load_svg`.

| Modul | Aufgabe |
|---|---|
| `spec.py` | `TextSpec` und `FontRef`, unveränderlich und als JSON speicherbar |
| `fonts.py` | Schriftindex mit Cache (`%LOCALAPPDATA%\SchneidPlot\fonts.json`), geladene Schriften, gemessene Versalhöhe |
| `shaping.py` | HarfBuzz: Zeichen → Glyphen mit Kerning, Ligaturen und Laufweite |
| `outlines.py` | Glyphen-Umrisse, Kurven in Linienstücke (höchstens `segment_mm` lang und 0,02 mm neben der Kurve) |
| `curves.py` | Bézierkurven und Linienzüge aus Motiven: Bogenlänge, Tangente, Parallele (`SampledPath`), Knoten bearbeiten |
| `geometry.py` | pyclipper: verschmelzen, Offset, Prüfung auf dünne Striche. `CirclePath` und `bend()` setzen Glyphen auf einen Kreis. |
| `layout.py` | `layout_text()`: Zeilen setzen, ausrichten, einpassen, Entgitterlinien, Warnungen, Drehung in Plotterachsen |

**`project.py` (ohne Qt).** Liest und schreibt `.schneidplot`-Dateien (JSON). `format_version` steigt mit jeder Änderung am Format. Neuere Versionen weist die Software mit einer Meldung ab.

**`app.py` und `gui/` (PySide6).**

| Klasse | Aufgabe |
|---|---|
| `PlotItem(QGraphicsPathItem)` | Basis für alles, was geschnitten wird. Die lokale Geometrie bleibt unverändert, Skalierung, Drehung und Spiegelung stecken in `setTransform()`, die Position in `setPos()`. `plot_polylines()` liefert die fertigen Plotterkoordinaten. |
| `JobItem` | Motiv aus einer SVG- oder HPGL-Datei |
| `TextItem` | Textfeld. Jede Änderung läuft über `set_spec()`, der Ausrichtungspunkt (`anchor`) bleibt dabei liegen. |
| `TextPanel`, `FontDialog` | Textbearbeitung mit 150 ms Entprellung, Schriftauswahl |
| `PlotView(QGraphicsView)` | Raster in `drawBackground`, Ursprung und Entgitterrahmen in `drawForeground`, Zoom, Pan, Textwerkzeug |
| `Ruler` | Lineal-Widget, liest die View-Transformation |
| `MainWindow` | Panels, Menüs, Einstellungen (QSettings), Projekt, Plot-Ablauf |

**Ungespeicherte Änderungen:** `MainWindow.project()` liefert den aktuellen Stand als `Project`. Weicht er vom zuletzt gespeicherten ab, erscheint das Sternchen im Titel. Einzelne „geändert“-Merker gibt es nicht.

## Koordinatensystem

Die Qt-Scene arbeitet direkt in **Plotterkoordinaten (mm)**: Ursprung unten rechts, X = Vorschub, Y = quer. Damit es auf dem Bildschirm aussieht wie von vorn auf den Plotter geschaut, dreht die View alles mit

```python
QTransform(0, -s, -s, 0, 0, 0)   # Scene-X -> Bildschirm nach oben, Scene-Y -> nach links
```

Dabei ist `s` die Zoomstufe in px/mm. Deshalb sind in der Oberfläche einige Dinge „vertauscht“:

- **Breite** im Panel = Ausdehnung in Y, **Höhe** = Ausdehnung in X
- Die Pfeiltaste ← verschiebt um +Y, ↑ um +X
- „90°“ entspricht +270° in Plotterkoordinaten, also im Uhrzeigersinn auf dem Bildschirm
- „Spiegeln“ kehrt Y um, also links/rechts auf dem Bildschirm

## Einstellungen

QSettings unter `SchneidPlot/SchneidPlot` (Windows: Registry, HKCU\Software\SchneidPlot). Gespeichert werden Material, Raster, Schneid-Optionen, Schrittweite, der zuletzt gewählte Drucker, zuletzt geöffnete Projekte, Warngrenzen und eigener Schriftordner für Texte sowie Schriftfavoriten.

## Threads und Garbage Collector

Pythons Garbage Collector läuft in dem Thread, der ihn gerade auslöst. In einem Hintergrund-Thread zerstört er dabei auch Qt-Objekte, und das Programm stürzt ab. Deshalb pausiert er, solange `MainWindow._start_font_scan()` die Schriften einliest. Weitere Python-Threads brauchen dieselbe Vorsicht.
