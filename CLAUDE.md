# CLAUDE.md – Projektkontext für Claude Code

## Worum es geht

SchneidPlot ersetzt FineCut, das alte Illustrator-Plugin von Mimaki, für den Schneideplotter **Mimaki CG-60SR** am BerufsschulCampus Schwalmstadt. Die Anwendung öffnet SVG- und HPGL-Dateien, zeigt sie auf dem Material an, man ordnet sie dort an und schickt sie als MGL-IIc/HP-GL per RAW-Druck an den Windows-Druckertreiber.

**Stand:** v0.2.0 (Dezember 2026) ergänzt Text und Projekte. An der echten Hardware getestet sind v0.1.0 und die Textfunktion bis Phase 3 (Kurve). Der Test für Phase 4 (Pfad aus Motiv) steht noch aus.

## Befehle

```bash
pip install -e ".[dev]"     # Entwicklungsinstallation
python -m schneidplot       # Anwendung starten (oder: schneidplot)
pytest -q                   # Tests
ruff check src tests        # Codeprüfung
ruff format src tests       # Formatierung (CI prüft mit --check)
pyinstaller packaging/schneidplot.spec --noconfirm   # Windows-Bundle -> dist/SchneidPlot/
```

GUI-Tests ohne Bildschirm (Linux/CI): `QT_QPA_PLATFORM=offscreen`. Modale Dialoge (`QMessageBox`, `QFileDialog`) in Tests per Monkeypatch ersetzen, sonst hängt der Test.

## Aufbau

| Pfad | Inhalt |
|---|---|
| `src/schneidplot/plotcore.py` | Kernlogik **ohne Qt**: SVG/HPGL einlesen, HPGL erzeugen, RAW-Druck. Muss ohne GUI nutzbar bleiben (späterer Web-Schneide-Server). |
| `src/schneidplot/text/` | Textkern **ohne Qt**: Schriftindex, Shaping, Umrisse, Verschmelzen, Satz (`TextSpec` → Polylinien) |
| `src/schneidplot/project.py` | Projektdatei `.schneidplot`, **ohne Qt** |
| `src/schneidplot/app.py` | PySide6-Oberfläche: `PlotView` (Ansicht, Raster), `Ruler`, `MainWindow` |
| `src/schneidplot/gui/` | `PlotItem` (Basis), `JobItem` (Motiv), `TextItem`, Text-Panel, Schriftdialog |
| `tests/` | pytest. Testschriften in `tests/fonts/` (OFL), Tests nutzen nie Systemschriften |
| `examples/` | Testdateien (`test_F.svg` für Ausrichtungstests) |
| `tools/mimaki_testquadrat.py` | Eigenständiges Diagnoseskript aus dem ersten Hardwaretest |
| `packaging/` | PyInstaller-Spec, Inno-Setup-Skript |
| `docs/` | Plotter-Wissen, Architektur, Paketierung, Roadmap |

## Feste Regeln (nicht ohne Rücksprache ändern)

- **Einheiten:** intern immer **mm** (float). Plotter-Einheiten erst in `plotcore.to_hpgl()` mit der Schrittweite umrechnen.
- **Koordinatensystem = Plotter:** Ursprung **unten rechts** (von vorn gesehen). **X = Vorschub** (auf dem Bildschirm nach oben), **Y = Wagen/quer** (nach links). Die Scene-Koordinaten in Qt *sind* Plotterkoordinaten. Die Drehung passiert nur über die View-Transformation `QTransform(0, -s, -s, 0, 0, 0)`.
- **SVG-Import:** SVG rechts → Plotter −Y, SVG unten → Plotter −X. Danach normalisieren (linke untere Ecke der Bounding Box = 0,0). So steht ein Motiv auf dem Bildschirm richtig herum. So kommt es auch aus dem Plotter (Hardwaretest Dezember 2026).
- **Polylinie** = `(list[(x_mm, y_mm)], geschlossen: bool)`. Kurven werden beim Import segmentiert.
- **Plotter-Einstellungen:** Druck und Messer-Offset kommen vom Gerät. Die Geschwindigkeit wird nur gesendet (`VS`), wenn sie im Projekt gesetzt ist, sonst gilt CUT1–3 am Gerät. `FS` wird nie gesendet.
- **Textfelder:** Versalhöhe am „H“ gemessen. Änderungen nur über `TextItem.set_spec()`. Spiegelschrift ist `mirrored` am Element, nicht in der `TextSpec`. Entscheidungen stehen in `docs/specs/textfunktion.md`.
- **Projektformat:** Bei Änderungen `FORMAT_VERSION` in `project.py` erhöhen und alte Versionen weiter lesen.
- **Sprache:** Bedienoberfläche, Kommentare, Doku und Commit-Nachrichten auf **Deutsch**. Bezeichner im Code auf Englisch.
- `numpy`/`scipy` **nicht** als Abhängigkeit einführen. svgelements kommt ohne sie aus, und das hält den Installer klein (siehe Excludes in der Spec).

## Hardware-Wissen (Kurzfassung, Details in docs/PLOTTER.md)

- Anschluss nur über USB (RS-232C wird vom CG-60SR nicht unterstützt). Windows braucht den „Mimaki Driver“ und den „CG-60SR Printer Driver“.
- Befehlsmodus am Gerät: FUNCTION › SET UP › COMMAND = `MGL-IIc`. STEP SIZE 0,025 mm (Standard) oder 0,01 mm, muss zur Software passen.
- Der RAW-Druck über die Warteschlange ist **nur Senden**. Rückmeldungen wie die Blattgröße brauchen direkten USB-Zugriff (offen, siehe Roadmap).
- Den Ursprung setzt man am Gerät mit den Jog-Tasten und ENTER. Der Plotter hält von sich aus einen Randabstand.

## Arbeitsweise

- Kleine, getestete Schritte. Für neue `plotcore`-Funktionen zuerst einen Test schreiben.
- Alles, was die Hardware betrifft, **kann ich hier nicht testen**. Solche Änderungen markieren und Frank um einen Test am Plotter bitten.
- Versionsnummer steht in `src/schneidplot/__init__.py`. Bei einem Release `CHANGELOG.md` pflegen und ein Tag `vX.Y.Z` setzen. Den Installer baut dann GitHub Actions.
