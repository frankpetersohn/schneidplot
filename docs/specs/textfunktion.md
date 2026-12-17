# Auftrag: Textfunktion für SchneidPlot

> Ablage im Repository: `docs/specs/textfunktion.md`.
> Start in Claude Code: *„Lies docs/specs/textfunktion.md und CLAUDE.md. Beginne mit Phase 0 im Planmodus.“*

## Ziel

Wir nutzen den Plotter vor allem für **Beschriftungen**. Bisher muss man Text in Inkscape setzen, in Pfade umwandeln und als SVG laden. Künftig soll man Text **direkt in SchneidPlot** erstellen: in frei platzierbaren Textfeldern, mit allen installierten Schriften und Schriftschnitten, gerade, auf einem Kreis, auf einer frei gezeichneten Bézierkurve oder entlang eines Pfads aus einer SVG.

Alle Entscheidungen unten sind mit Frank abgestimmt (Grilling vom 17.12.2026). **Weiche nicht davon ab, ohne nachzufragen.** Wo hier etwas offen ist, frag lieber, als zu raten.

---

## Getroffene Entscheidungen

| Thema | Entscheidung |
|---|---|
| Textmodell | Text **bleibt bearbeitbar**. Ein Textfeld speichert seine Parameter, die Umrisse entstehen bei Anzeige und Plot neu. Doppelklick auf ein Textfeld öffnet die Bearbeitung. |
| Technik | Umrisse über **fontTools** (+ **uharfbuzz** für Kerning/Shaping, + **pyclipper** für Geometrie), **ohne Qt**. Die Textlogik gehört in den Kern, nicht in die GUI. |
| Größe | **Versalhöhe in mm** (Höhe eines Großbuchstabens, z. B. „H“) |
| Formatierung | **einheitlich je Textfeld**. Gemischte Formatierung = mehrere Textfelder. |
| Schriftschnitte | Echte Schnitte bevorzugt. Fehlen sie, gibt es **künstlich kursiv** (Scherung) und **künstlich fett** (Kontur-Offset), in der Oberfläche als „(künstlich)“ gekennzeichnet. |
| Überlappungen | Überlappende Buchstaben werden **automatisch zu einer Kontur verschmolzen**. Innenformen (Punzen, das Loch im „O“) bleiben erhalten. |
| Bedienung | **Seitenpanel mit Live-Vorschau**. Textwerkzeug wählen, auf die Fläche klicken, im Panel tippen. Keine Eingabe direkt auf der Fläche. |
| Anordnungen | gerade (mehrzeilig) → Kreis/Bogen + Stempel → freie Bézierkurve → Pfad aus SVG. **In dieser Reihenfolge, je eine Phase.** |
| Kreistext | **Bogen** (oben außen oder unten innen lesbar, Radius, Mittenwinkel) und **Stempel-Modus** (oben und unten je ein Text auf demselben Kreis, beide aufrecht lesbar) |
| Spline | **Bézierkurve mit Anfassern** wie in Inkscape/Illustrator |
| Leitlinie | Kreis, Bézier und SVG-Pfad sind Hilfslinien (gestrichelt). **Mitschneiden optional, standardmäßig aus.** |
| Satz | Ausrichtung (links/zentriert/rechts), Zeilenabstand in %, Laufweite, Kerning aus der Schrift, **auf feste Breite in mm einpassen** (gleichmäßig skalieren, die resultierende Versalhöhe wird angezeigt) |
| Schriftauswahl | alle installierten Schriften + eigener Schriftordner, Liste mit Vorschau, Suchfeld und **Favoriten** oben. Der Schriftindex wird zwischengespeichert. |
| Folienpraxis | Warnung bei zu kleinem Text, Entgitterlinien zwischen Zeilen und Wörtern, Entgitterrahmen je Textfeld, Spiegelschrift für die Glas-Innenseite mit deutlicher Kennzeichnung |
| Projektdatei | **„Projekt speichern/laden“ kommt in Phase 1**, sonst gehen bearbeitbare Texte verloren |
| Vorgehen | Plan zuerst (Freigabe durch Frank), dann **Phase für Phase**: eigener Branch + PR mit Tests je Phase, danach Hardwaretest, erst dann die nächste Phase |

**Nicht im Umfang:** gemischte Formatierung innerhalb eines Feldes, Eingabe direkt auf der Fläche, horizontales Stauchen/Dehnen. Rückgängig/Wiederholen ist eine eigene Erweiterung. Die Datenstrukturen sollen sie aber nicht verbauen: Änderungen laufen über klar abgegrenzte Methoden.

---

## Architekturvorgaben

### Kern ohne Qt

Neues Unterpaket `src/schneidplot/text/` (oder ein gleichwertiger Vorschlag in Phase 0), **ohne Qt-Import**:

- **`fonts.py`: Schriftindex**
  - Durchsucht `%WINDIR%\Fonts`, `%LOCALAPPDATA%\Microsoft\Windows\Fonts`, die Linux-Schriftordner und einen **eigenen Schriftordner** (in den Einstellungen wählbar).
  - Liest Familie, Schnitt, Gewicht und Kursiv aus der `name`- bzw. `OS/2`-Tabelle. Unterstützt TTF, OTF und **TTC**.
  - Cache als JSON im Benutzerdatenordner. Eine Datei wird nur neu eingelesen, wenn sich mtime oder Größe ändern.
  - Defekte Schriften werden übersprungen und protokolliert, sie dürfen nicht zum Absturz führen.
- **`shaping.py`**
  - uharfbuzz liefert die Glyphen und Positionen (Kerning, Ligaturen, Umlaute). Laufweite wird zusätzlich addiert.
- **`outlines.py`**
  - Glyphen-Umrisse über fontTools-Pens, Kurven werden mit `segment_mm` in Polylinien zerlegt (wie bei SVG).
  - **Versalhöhe:** `OS/2.sCapHeight`, sonst die Bounding Box von „H“ ausmessen.
  - **Künstlich kursiv:** Scherung um ca. 12°.
  - **Künstlich fett:** Offset mit pyclipper (`JT_ROUND`), Stärke relativ zur Versalhöhe.
- **`geometry.py`**
  - **Verschmelzen:** Vereinigung mit pyclipper (NonZero). Ganzzahlige Skalierung, z. B. 1000 Einheiten pro mm. Löcher bleiben erhalten.
  - **Text auf Pfad:**
    - Jeder Glyph wird anhand der Bogenlänge an der Mitte seines Vorschubs platziert und um die Tangente gedreht.
    - Lage außen oder innen über einen Grundlinienversatz.
    - Eine Warnung, wenn der Text länger als der Pfad ist.
    - Pfadtypen: Kreis, kubische Bézier-Kette, Polylinie.
- **`layout.py`**
  - `TextSpec` (dataclass, JSON-serialisierbar) → Polylinien in mm, gleiche Form wie bisher: `(punkte, geschlossen)`, normalisiert.
  - Enthält: gerade mehrzeilig, Bogen, Stempel, Pfad sowie „auf Breite einpassen“.
- **Warnungen** (`list[str]`, wie bei `load_svg`)
  - Zu kleine Versalhöhe.
  - Zu dünne Striche: Test per **negativem Offset** um die halbe Mindeststrichstärke. Verschwinden dabei Konturteile, kommt eine Warnung.
  - Text länger als der Pfad, fehlende Glyphen.

### GUI

- **Gemeinsame Basisklasse:** `JobItem` und das neue `TextItem` erben von einer gemeinsamen Basisklasse mit derselben Schnittstelle (`rect_mm`, `plot_polylines`, Drehen/Spiegeln/Duplizieren, Außerhalb-Prüfung). Plotten, Anordnen, Entgitterrahmen und Listen-Panel funktionieren damit für beide ohne Sonderfälle.
- **Textwerkzeug:** Knopf in einer Werkzeugleiste + Taste **T**. Klick auf die Fläche legt ein Textfeld an und setzt den Fokus ins Panel.
- **Text-Panel:**
  - Bei Auswahl eines Textfelds ersetzt es den Bereich „Auswahl“.
  - Mehrzeiliges Eingabefeld, Schriftwahl, Schnitt, Versalhöhe, Ausrichtung, Zeilenabstand, Laufweite, Einpassbreite, Anordnung mit den jeweiligen Parametern, Verschmelzen (immer an, nur zur Info), Spiegelschrift, Entgitterrahmen je Feld, Entgitterlinien, Leitlinie mitschneiden.
  - Live-Vorschau mit Entprellung von ca. 150 ms.
- **Schriftwahl-Dialog:**
  - Vorschau jeder Schrift mit dem eigenen Kern rendern (nicht mit Qt-Schriften), damit Vorschau und Schnitt identisch sind. Vorschaubilder cachen, Liste virtualisiert.
  - Suchfeld, Favoriten (Stern, in QSettings), zuletzt verwendet.
- **Bézier-Editor (Phase 3):**
  - Knoten mit zwei Anfassern. Knoten setzen per Klick, Klick + Ziehen erzeugt Tangenten.
  - Doppelklick auf die Kurve fügt einen Knoten ein, Entf löscht ihn.
  - Alt-Ziehen bricht einen Knoten zur Ecke auf. Mit Esc oder Enter ist die Kurve fertig.
  - Die Geometrie (Auswertung, Bogenlänge) liegt im Kern.
- **Leitlinie in der Ansicht:** gestrichelt. Wird sie mitgeschnitten, durchgezogen in Schnittfarbe.
- **Spiegelschrift:** deutlich kennzeichnen, z. B. mit einem Schild „GESPIEGELT“ am Feld und einer Schraffur des Rahmens. Plotten fragt zusätzlich nach.

### Projektdatei `.schneidplot`

- JSON mit `format_version`, Material- und Schneideinstellungen und allen Elementen.
- **Motive aus Dateien:** Geometrie eingebettet (das Projekt ist eigenständig), dazu Dateiname, Transformation und Position.
- **Texte:** `TextSpec` und Transformation. Schriften werden über Familie + Schnitt (+ Dateiname als Hinweis) referenziert. Fehlt eine Schrift beim Laden, gibt es eine Warnung, das Feld bleibt erhalten und zeigt eine Ersatzschrift.
- Menü: Neu, Öffnen, Speichern, Speichern unter, zuletzt geöffnete Projekte. Sternchen im Fenstertitel bei ungespeicherten Änderungen, Nachfrage beim Schließen.

### Abhängigkeiten und Paketierung

- In Phase 0 prüfen, ob **fonttools, uharfbuzz und pyclipper** als Windows-Wheels für Python 3.12 verfügbar sind, und ob sie **ohne numpy** auskommen (Regel aus CLAUDE.md).
- `pyproject.toml` und die PyInstaller-Spec anpassen (Hidden Imports, Datenfiles). Prüfen, dass der Build läuft und die Größe nicht unnötig wächst.
- **Testschriften:** Für reproduzierbare Tests liegen zwei Schriften mit **OFL-Lizenz** unter `tests/fonts/`, jeweils mit Lizenzdatei. Eine Grotesk mit echtem Bold/Italic (z. B. DejaVu Sans) und eine Schreibschrift mit überlappenden Buchstaben (z. B. Pacifico). Die Tests dürfen nicht von installierten Systemschriften abhängen.

---

## Phasen

Jede Phase bekommt einen eigenen Branch (`feature/text-phase-N`) und einen PR mit Tests. Danach bereitest du mit dem Skill **hardware-test** einen Test am Plotter vor. Die nächste Phase beginnt erst nach Franks Rückmeldung. Vor jedem Commit an Geometrie oder Ausgabe den Agenten **plot-reviewer** hinzuziehen, GUI-Änderungen mit dem Skill **gui-check** prüfen.

### Phase 0: Plan (Planmodus, keine Codeänderungen)

1. Bestehenden Code lesen (`plotcore.py`, `app.py`, Tests, CLAUDE.md).
2. Abhängigkeiten prüfen (siehe oben). Falls eine nicht passt, Alternativen vorschlagen.
3. Konkreten Plan vorlegen:
   - Modulstruktur, `TextSpec`-Felder, Basisklassen-Refactoring
   - JSON-Schema der Projektdatei
   - Testliste je Phase, Risiken
4. **Auf Franks Freigabe warten.**

### Phase 1: Gerader Text, Schriften, Projektdatei, Folienhilfen

- **Kern:** Schriftindex mit Cache, Shaping, Umrisse, Versalhöhe, Verschmelzen, künstlich kursiv/fett, mehrzeiliges Layout mit Ausrichtung, Zeilenabstand, Laufweite und Einpassbreite, Warnungen
- **GUI:** Basisklasse, `TextItem`, Textwerkzeug, Text-Panel mit Live-Vorschau, Schriftwahl-Dialog mit Vorschau und Favoriten
- **Projektdatei** speichern und laden
- **Folienhilfen:**
  - Entgitterrahmen je Textfeld
  - Entgitterlinien zwischen Zeilen (waagerecht) und Wörtern (senkrecht). Sie dürfen **keine Buchstabenkontur schneiden**, sonst werden sie weggelassen und es gibt eine Warnung.
  - Spiegelschrift mit Kennzeichnung
  - Mindestgrößen-Warnung, Grenzwerte in den Einstellungen (Standard: Versalhöhe 5 mm, Strichstärke 0,8 mm)
- **Pflichttests** (mindestens):
  - Versalhöhe: „H“ bei 50 mm misst 50 ± 0,05 mm.
  - Kerning: „AV“ ist mit Kerning schmaler als ohne.
  - „O“ ergibt 2 Konturen, „B“ ergibt 3.
  - Schreibschrift: Nach dem Verschmelzen gibt es keine sich überschneidenden Konturen mehr (pyclipper-Prüfung).
  - Künstlich fett ist breiter als normal, künstlich kursiv verschiebt die Oberkante nach rechts.
  - Einpassbreite trifft das Ziel auf ± 0,05 mm.
  - Mehrzeilig: Ausrichtung und Zeilenabstand stimmen.
  - Die Entgitterlinien schneiden keine Glyphe.
  - Projekt-Roundtrip: speichern → laden → identische Plotausgabe.
  - Fehlende Schrift beim Laden erzeugt eine Warnung, aber keinen Absturz.
  - GUI-Rauchtest: Textfeld anlegen, Text ändern, plotten in Datei.
- **Hardwaretest:** z. B. Raumschild „Raum 1.07“ mit 30 mm Versalhöhe (die gemessene H-Höhe wird protokolliert), dazu ein Wort in Schreibschrift. Prüfen, ob es sich sauber entgittern lässt.

### Phase 2: Kreis/Bogen und Stempel

- Bogen: Radius, Mittenwinkel, Seite (oben außen lesbar / unten innen lesbar), Abstand zur Leitlinie
- Stempel: oberer und unterer Text, beide aufrecht lesbar, gemeinsamer Radius, Abstand zwischen den Texten. Der Mittelpunkt ist im Editor verschiebbar.
- Leitlinie optional mitschneiden
- **Tests:**
  - Glyph-Mittelpunkte liegen auf Radius ± Versatz.
  - Der untere Stempeltext ist aufrecht (Glyph-„Oben“ zeigt vom Mittelpunkt weg bzw. zum Mittelpunkt hin, je nach Seite).
  - Ist der Text zu lang für den Kreis, gibt es eine Warnung.
- **Hardwaretest:** Stempel-Layout mit Radius 50 mm

### Phase 3: Freie Bézierkurve

- Bézier-Editor wie oben beschrieben, Text auf Pfad, Startversatz auf dem Pfad, Seite der Kurve
- **Tests:**
  - Die Bogenlänge einer bekannten Bézierkurve stimmt.
  - Glyphen folgen der Tangente.
  - Knoten einfügen/löschen ändert die Kurve wie erwartet.
- **Hardwaretest:** Text auf einer S-Kurve

### Phase 4: Pfad aus SVG als Leitlinie

- Kontextmenü auf einem geladenen Motiv: „Als Textpfad verwenden“. Bei mehreren Konturen wählt man eine aus.
- Das Motiv wird zur Leitlinie, mit derselben Logik wie bei Bézier (Polylinie). Geschlossene Pfade bekommen einen wählbaren Startpunkt.
- **Tests:** Text auf importiertem Kreis-SVG = Text auf Kreis (Phase 2) innerhalb der Toleranz.
- **Hardwaretest:** Text entlang einer importierten Wellenlinie

---

## Definition of Done (je Phase)

- [ ] `ruff check`, `ruff format --check` und `pytest` sind grün, CI ist grün.
- [ ] Die neue Kernlogik ist Qt-frei und durch Tests abgedeckt.
- [ ] GUI mit gui-check geprüft, Screenshots im PR.
- [ ] Review durch plot-reviewer, gefundene Punkte behoben.
- [ ] PyInstaller-Build läuft (lokal oder Release-Workflow per `workflow_dispatch`).
- [ ] Hardwaretest unter `docs/hardware-tests/` vorbereitet. Nach Franks Rückmeldung ausgewertet und `docs/PLOTTER.md` ergänzt.
- [ ] README (Bedienung), CHANGELOG (unter „Unreleased“) und ROADMAP aktualisiert.

---

## Nachtrag: Entscheidungen aus Phase 0 (17.12.2026, mit Frank abgestimmt)

Diese Punkte gehen den Angaben oben vor.

- **Versalhöhe:** Das „H“ wird ausgemessen. `OS/2.sCapHeight` dient nur als Ersatz, wenn die Schrift kein „H“ hat.
- **Tasten:** Strg+N/O/S = Projekt neu/öffnen/speichern, Strg+Umschalt+S = speichern unter, Strg+I = Motiv einfügen, Strg+E = HPGL speichern.
- **Zeilenabstand:** 100 % = normaler Zeilenabstand der Schrift.
- **Skills und Agent** (`hardware-test`, `gui-check`, `plot-reviewer`) gibt es nicht. Review, GUI-Prüfung und Testprotokoll macht Claude direkt.
- **Testschriften:** Fira Sans und Pacifico (beide OFL). DejaVu Sans steht nicht unter OFL.
- **Laufweite** in % der Versalhöhe. Bei Laufweite ungleich 0 sind Ligaturen aus.
- **Ausrichtung und Einpassbreite** beziehen sich auf die sichtbare Kante der Buchstaben.
- **Künstlich fett:** Die Versalhöhe bleibt erhalten, der Vorschub wächst um die zusätzliche Strichstärke.
- **Kurven:** höchstens `segment_mm` lang und höchstens 0,02 mm neben der echten Kurve.
- **Variable Schriften:** Benannte Schnitte erscheinen als eigene Schnitte.
- **Fehlende Glyphen** werden nicht geschnitten, es gibt eine Warnung.
- **Spiegelschrift** ist derselbe Zustand wie „Spiegeln“ am Element.
- **Entgitterlinien** halten mindestens 0,5 mm Abstand zu jeder Kontur.

### Entscheidungen zu Phase 2 (17.12.2026)

- **Mittenwinkel** = Lage der Textmitte auf dem Kreis (0° = oben, im Uhrzeigersinn). Die Buchstabenabstände ändern sich dadurch nicht.
- **Stempel:** Beide Texte füllen dasselbe Ringband. Es beginnt am Radius der Leitlinie plus Linienabstand.
- **Abstand zwischen den Texten** = Mindestabstand. Das Panel zeigt die tatsächliche Lücke und warnt, wenn sie kleiner ist.
- **Auf dem Kreis nicht verfügbar:** Entgitterlinien, Ausrichtung und Einpassbreite. Der Entgitterrahmen bleibt rechteckig.
- Phase 2 begann auf Franks Wunsch vor dem Hardwaretest von Phase 1.

### Umsetzung Phase 3 (17.12.2026)

- **Lage auf der Kurve:** Ausrichtung links/mittig/rechts bezieht sich auf Anfang, Mitte und Ende der Kurve. Der Startversatz verschiebt den Text von dort aus.
- **Andere Seite:** Der Text läuft in Gegenrichtung, damit er nicht gespiegelt ist.
- **Bogenlänge** wird auf der Grundlinie gemessen, also einschließlich Linienabstand. Weitere Zeilen laufen parallel darunter.
- **Überlänge:** Der Text läuft am Kurvenende gerade weiter, mit Warnung.
- **Ecken** entstehen mit Alt+Ziehen am Anfasser, Alt+Ziehen am Knoten rundet ihn wieder.
- Entgitterlinien und Einpassbreite gibt es nur bei geradem Text.

### Umsetzung Phase 4 (17.12.2026)

- **Auswahl:** Bei mehreren Konturen gilt die, die dem Rechtsklick am nächsten liegt. Sie ist markiert, solange das Menü offen ist.
- **Die Kontur verlässt das Motiv** und wird zur Leitlinie. Geschnitten wird sie nur noch mit „Leitlinie mitschneiden“. Der Rest des Motivs bleibt genau liegen.
- **Geschlossene Pfade:** Seite „Außen“ oder „Innen“. Der Text beginnt, sitzt mittig oder endet am Startpunkt, je nach Ausrichtung. Vorgabe ist oben mittig.
- **Offene Pfade** laufen von links nach rechts und verhalten sich wie die Bézierkurve.
- **Ecken:** Knicke ab 30° bleiben Ecken, kleinere gelten als Teil einer Rundung.
- **HPGL-Motive** gehen ebenfalls.
- **Warnung bei Berührung:** Wachsen auf Bogen, Stempel, Kurve oder Pfad getrennte Buchstaben zusammen, gibt es eine Warnung.

### Korrektur nach Phase 4 (17.12.2026)

- **Leerzeichen am Zeilenrand** rücken die sichtbaren Buchstaben ein: linksbündig die am Anfang, rechtsbündig die am Ende, zentriert beide je zur Hälfte. Das gilt auch auf Bogen, Stempel, Kurve und Pfad. Ein Tabulator zählt vier Leerzeichen.
- Die **Einpassbreite** gilt weiter für die sichtbaren Buchstaben.
