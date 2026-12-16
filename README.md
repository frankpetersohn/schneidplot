# SchneidPlot

Schneideplotter-Software für den **Mimaki CG-60SR**. Sie ersetzt FineCut und Illustrator: SVG- oder HPGL-Dateien öffnen, auf dem Material anordnen und direkt schneiden.

## Funktionen

- **Öffnen:** SVG und HPGL (`.svg`, `.hpgl`, `.plt`, `.hgl`), mehrere Dateien gleichzeitig, auch per Drag & Drop
- **Ansicht:** Sicht von vorn wie bei FineCut, Ursprung unten rechts, Raster und Lineale in mm
- **Anordnen:** Motive mit der Maus, den Pfeiltasten oder per Zahleneingabe verschieben, optional mit Einrasten am Raster
- **Bearbeiten:** skalieren, um 90° drehen, spiegeln, duplizieren, automatisch anordnen
- **Schneiden:** Überschnitt, Reihenfolge „innen vor außen“, Entgitterrahmen mit Vorschau, nur die Auswahl schneiden
- **Kontrolle:** Warnung bei Teilen außerhalb des Materials, Anzeige der Schnittlänge
- **Ausgabe:** RAW-Druck an den Windows-Drucker oder als HPGL-Datei speichern

## Installation

**Anwender:** Unter [Releases](../../releases) `SchneidPlot-Setup-x.y.z.exe` herunterladen und installieren. Administratorrechte sind nicht nötig. Es gibt auch eine portable ZIP-Version.

**Entwickler:**
```bash
git clone <repo-url>
cd schneidplot
python -m venv .venv && .venv\Scripts\activate      # Linux: source .venv/bin/activate
pip install -e ".[dev]"
python -m schneidplot
```

**Voraussetzungen am PC:** „Mimaki Driver“ (USB) und „CG-60SR Printer Driver“ von mimaki.com, siehe [docs/PLOTTER.md](docs/PLOTTER.md).

**Am Plotter:** Befehlsmodus `MGL-IIc` einstellen, Material einlegen, Ursprung setzen, REMOTE drücken.

## Bedienung

| Aktion | Maus / Taste |
|---|---|
| Zoomen | Mausrad |
| Ansicht verschieben | mittlere Maustaste ziehen |
| Mehrere auswählen | Rahmen aufziehen oder Strg+Klick |
| Verschieben | ziehen oder Pfeiltasten (Umschalt = 10 mm) |
| Löschen | Entf |
| Duplizieren / Drehen / Spiegeln | Strg+D / Strg+R / Strg+M |
| Anordnen | Strg+L |
| Material / Motive einpassen | Strg+0 / Strg+9 |
| Plotten / HPGL speichern | Strg+P / Strg+S |

**Hinweise:** Texte in SVG vorher in Inkscape mit „Pfad › Objekt in Pfad“ umwandeln. Geschnitten wird immer die Kontur. Druck, Geschwindigkeit und Messer-Offset kommen aus den CUT-Einstellungen am Plotter.

## Dokumentation

- [docs/PLOTTER.md](docs/PLOTTER.md) – Hardware, Treiber, Menüs, Befehlssprache
- [docs/ARCHITEKTUR.md](docs/ARCHITEKTUR.md) – Aufbau des Codes, Koordinatensystem
- [docs/PAKETIERUNG.md](docs/PAKETIERUNG.md) – Wie aus dem Code ein Windows-Installer wird
- [docs/ROADMAP.md](docs/ROADMAP.md) – geplante Erweiterungen
- [CLAUDE.md](CLAUDE.md) – Projektkontext für die Weiterentwicklung mit Claude Code

## Lizenz

MIT, siehe [LICENSE](LICENSE).
