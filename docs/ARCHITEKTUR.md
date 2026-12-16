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

**`app.py` (PySide6).**

| Klasse | Aufgabe |
|---|---|
| `JobItem(QGraphicsPathItem)` | Ein Motiv. Die lokale Geometrie bleibt unverändert, Skalierung, Drehung und Spiegelung stecken in `setTransform()`, die Position in `setPos()`. `plot_polylines()` liefert die fertigen Plotterkoordinaten. |
| `PlotView(QGraphicsView)` | Raster in `drawBackground`, Ursprung und Entgitterrahmen in `drawForeground`, Zoom und Pan |
| `Ruler` | Lineal-Widget, liest die View-Transformation |
| `MainWindow` | Panels, Menüs, Einstellungen (QSettings), Plot-Ablauf |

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

QSettings unter `SchneidPlot/SchneidPlot` (Windows: Registry, HKCU\Software\SchneidPlot). Gespeichert werden Material, Raster, Schneid-Optionen, Schrittweite und der zuletzt gewählte Drucker.
