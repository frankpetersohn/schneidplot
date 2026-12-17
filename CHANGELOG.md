# Änderungen

## Unreleased

- **Text direkt setzen:** alle installierten Schriften und ein eigener Schriftordner, Versalhöhe in mm, mehrzeilig, Ausrichtung, Zeilenabstand, Laufweite, Einpassen auf eine Breite, künstlich fett und kursiv
- **Text entlang einer Kontur aus einem Motiv** (Rechtsklick › „Als Textpfad verwenden“)
- Warnung, wenn sich Buchstaben auf engen Kurven berühren
- Leerzeichen am Zeilenrand rücken den Text ein
- **Text auf freier Bézierkurve**, mit Knoten und Anfassern auf der Arbeitsfläche
- **Text auf Kreisbogen und als Stempel**, Leitlinie wahlweise mitschneiden
- Überlappende Buchstaben werden zu einer Kontur verschmolzen
- Schriftauswahl mit Vorschau, Suche und Favoriten
- Entgitterrahmen und Entgitterlinien je Textfeld, Spiegelschrift mit Nachfrage, Warnung bei zu kleiner Schrift oder zu dünnen Strichen
- **Projekte** speichern und laden (`.schneidplot`), Nachfrage bei ungespeicherten Änderungen
- **Geänderte Tasten:** Strg+O/S gelten jetzt für Projekte. Motiv einfügen: Strg+I, HPGL speichern: Strg+E
- Deutsche Beschriftung der Standarddialoge
- Benötigt für die Entwicklung Python 3.11 oder neuer

## [0.1.0] – 2026-12-16

Erste Version, am Mimaki CG-60SR getestet.

- SVG- und HPGL-Dateien öffnen (mehrere, auch per Drag & Drop)
- Ansicht von vorn wie bei FineCut (Ursprung unten rechts) mit Raster und Linealen
- Verschieben, Skalieren, Drehen, Spiegeln, Duplizieren, Anordnen
- Überschnitt, „innen vor außen“, Entgitterrahmen, nur die Auswahl schneiden
- RAW-Druck an den Windows-Druckertreiber oder Export als HPGL-Datei
- Paketierung mit PyInstaller und Inno Setup, Builds über GitHub Actions
