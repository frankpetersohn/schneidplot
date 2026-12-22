# Änderungen

## [Unveröffentlicht]

### Senden

- **Schneidgeschwindigkeit einstellbar:** Unter „Schneiden“ lässt sich eine Geschwindigkeit von 1 bis 60 cm/s wählen. Sie wird im Projekt gespeichert und als `VS` gesendet. Standard ist „vom Gerät“, dann gilt wie bisher CUT1 bis CUT3. Noch nicht am Plotter getestet.
- **Warteschlange vor dem Senden prüfen:** Liegen noch alte Aufträge in der Warteschlange, hat einer davon einen Fehler oder ist der Drucker offline, warnt SchneidPlot in der Rückfrage vor dem Senden. Ein Auftrag mit Fehler hält alle späteren auf, dann passiert am Plotter scheinbar nichts.
- **Gesendeten Auftrag beobachten:** Die Statusleiste zeigt die Auftragsnummer und den Fortschritt. Nimmt der Plotter den Auftrag nicht an, erscheint eine Warnung mit Hinweisen. Noch nicht am Plotter getestet.
- **Unerwartete Fehler werden angezeigt** und in `%LOCALAPPDATA%\SchneidPlot\fehler.log` protokolliert, statt im Programm ohne Konsole spurlos zu verschwinden.

## [0.2.0] – 2026-12-17

Texte entstehen jetzt direkt in SchneidPlot, und Anordnungen lassen sich als Projekt speichern.

### Text

- **Text direkt setzen:** alle installierten Schriften und ein eigener Schriftordner, Versalhöhe in mm, mehrzeilig, Ausrichtung, Zeilenabstand, Laufweite, Einpassen auf eine Breite, künstlich fett und kursiv. Leerzeichen am Zeilenrand rücken den Text ein.
- **Text auf Kreisbogen und als Stempel**
- **Text auf freier Bézierkurve**, mit Knoten und Anfassern auf der Arbeitsfläche
- **Text entlang einer Kontur aus einem Motiv** (Rechtsklick › „Als Textpfad verwenden“). Noch nicht am Plotter getestet, bitte zuerst ein Probestück schneiden.
- Leitlinien von Bogen, Stempel, Kurve und Pfad wahlweise mitschneiden
- Überlappende Buchstaben werden zu einer Kontur verschmolzen
- Schriftauswahl mit Vorschau, Suche und Favoriten
- Entgitterrahmen und Entgitterlinien je Textfeld, Spiegelschrift mit Nachfrage
- Warnung bei zu kleiner Schrift, zu dünnen Strichen und wenn sich Buchstaben auf engen Kurven berühren

### Projekte und Bedienung

- **Projekte** speichern und laden (`.schneidplot`), Nachfrage bei ungespeicherten Änderungen
- **Geänderte Tasten:** Strg+O/S gelten jetzt für Projekte. Motiv einfügen: Strg+I, HPGL speichern: Strg+E
- Deutsche Beschriftung der Standarddialoge

### Entwicklung

- Benötigt Python 3.11 oder neuer

## [0.1.0] – 2026-12-16

Erste Version, am Mimaki CG-60SR getestet.

- SVG- und HPGL-Dateien öffnen (mehrere, auch per Drag & Drop)
- Ansicht von vorn wie bei FineCut (Ursprung unten rechts) mit Raster und Linealen
- Verschieben, Skalieren, Drehen, Spiegeln, Duplizieren, Anordnen
- Überschnitt, „innen vor außen“, Entgitterrahmen, nur die Auswahl schneiden
- RAW-Druck an den Windows-Druckertreiber oder Export als HPGL-Datei
- Paketierung mit PyInstaller und Inno Setup, Builds über GitHub Actions
