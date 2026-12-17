# SchneidPlot

Schneideplotter-Software für den **Mimaki CG-60SR**. Sie ersetzt FineCut und Illustrator: SVG- oder HPGL-Dateien öffnen, auf dem Material anordnen und direkt schneiden.

## Funktionen

- **Text:** direkt setzen, mit allen installierten Schriften, Versalhöhe in mm oder auf Breite eingepasst. Der Text bleibt bearbeitbar.
- **Projekte:** Anordnung samt Texten als `.schneidplot` speichern und laden
- **Motive einfügen:** SVG und HPGL (`.svg`, `.hpgl`, `.plt`, `.hgl`), mehrere Dateien gleichzeitig, auch per Drag & Drop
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
| Textwerkzeug | T, dann auf die Fläche klicken |
| Text bearbeiten | Doppelklick auf das Textfeld |
| Projekt neu / öffnen / speichern / speichern unter | Strg+N / Strg+O / Strg+S / Strg+Umschalt+S |
| Motiv einfügen | Strg+I |
| Plotten / HPGL speichern | Strg+P / Strg+E |

### Text setzen

1. **T** drücken und auf die Fläche klicken. Der Klickpunkt wird der Anfang der Grundlinie.
2. Links im Panel tippen. Die Vorschau zeigt genau die Konturen, die geschnitten werden.
3. **Versalhöhe** ist die Höhe eines „H“ in mm. Mit **Auf Breite einpassen** gibt man stattdessen die Breite vor.

- **Einrücken:** Leerzeichen am Zeilenanfang schieben die Zeile nach rechts, bei rechtsbündigem Text schieben Leerzeichen am Ende sie nach links.
- **Schrift:** Ein Klick auf den Schriftnamen öffnet die Liste mit Vorschau, Suche und Favoriten (Stern).
- **Künstlich fett/kursiv** erscheint nur, wenn die Schrift keinen echten Schnitt dafür hat.
- **Entgitterlinien** entfallen mit einer Warnung, wenn sie einem Buchstaben näher als 0,5 mm kämen.
- **Kreis und Stempel:** Unter **Anordnung** „Bogen“ oder „Stempel“ wählen. Der Bogen steht außen oder innen auf dem Kreis, der Stempel hat oben und unten je einen Text. Am Kreuz in der Mitte lässt sich das Feld verschieben.
- **Kurve:** Anordnung „Kurve“ setzt den Text auf eine freie Bézierkurve. Knoten und Anfasser lassen sich ziehen, ein Doppelklick fügt einen Knoten ein, Entf löscht ihn. **Kurve neu zeichnen**: klicken für Knoten, ziehen für Rundungen, Enter zum Beenden.
- **Pfad aus einem Motiv:** Rechtsklick auf ein Motiv › **Als Textpfad verwenden**. Bei mehreren Konturen gilt die markierte. Sie verlässt das Motiv und wird zur Leitlinie. Auf geschlossenen Konturen verschiebt der blaue Punkt den Text.
- **Leitlinie:** Der gestrichelte Kreis, die Kurve oder der Pfad wird nur mitgeschnitten, wenn man es im Panel einschaltet.
- **Mehrere Textfelder:** Für jedes Feld erneut **T** drücken und klicken, oder ein Feld mit Strg+D duplizieren.
- **Spiegelschrift** ist in der Ansicht deutlich markiert, und vor dem Plotten fragt SchneidPlot nach.
- **Warngrenzen** und ein **eigener Schriftordner** stehen unter *Datei › Einstellungen für Texte*.
- Öffnet man ein Projekt auf einem PC ohne die verwendete Schrift, erscheint eine Ersatzschrift mit Warnung. Das Projekt merkt sich die ursprüngliche Schrift.

**Hinweise:** Texte in SVG vorher in Inkscape mit „Pfad › Objekt in Pfad“ umwandeln. Geschnitten wird immer die Kontur. Druck, Geschwindigkeit und Messer-Offset kommen aus den CUT-Einstellungen am Plotter.

## Dokumentation

- [docs/PLOTTER.md](docs/PLOTTER.md) – Hardware, Treiber, Menüs, Befehlssprache
- [docs/ARCHITEKTUR.md](docs/ARCHITEKTUR.md) – Aufbau des Codes, Koordinatensystem
- [docs/PAKETIERUNG.md](docs/PAKETIERUNG.md) – Wie aus dem Code ein Windows-Installer wird
- [docs/ROADMAP.md](docs/ROADMAP.md) – geplante Erweiterungen
- [CLAUDE.md](CLAUDE.md) – Projektkontext für die Weiterentwicklung mit Claude Code

## Lizenz

MIT, siehe [LICENSE](LICENSE).
