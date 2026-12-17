# Roadmap

Jeder Punkt eignet sich als GitHub-Issue. Viele davon taugen auch als Arbeitspaket für FIAE-Azubis.

## Als Nächstes

- [ ] **Ausrichtung an der Hardware bestätigen:** `examples/test_F.svg` schneiden. Steht das F auf der Folie, von vorn gesehen, richtig herum?
- [ ] **Programmsymbol** (`packaging/schneidplot.ico`)
- [ ] **Rückgängig/Wiederholen** (QUndoStack)
- [ ] **Kopien als Raster** (n × m mit Abstand)

## Schneidqualität

- [ ] Schneidreihenfolge mit kürzesten Leerfahrten (Nearest Neighbour)
- [ ] Entgitterlinien zwischen den Motiven, nicht nur ein Rahmen
- [ ] Optional Messer-Offset in der Software (falls am Gerät 0)
- [ ] Unterbrochene Konturen erkennen und warnen

## Plotter-Kommunikation

- [ ] **Blattgröße vom Plotter holen:** Abfragesequenz ermitteln (ASCII DUMP / USBPcap), dann direkten USB-Zugriff mit Rückkanal umsetzen
- [ ] Status abfragen (bereit, kein Material …)
- [ ] Passermarken für Print & Cut (aufwendig)

## Bedienung

- [ ] Text auf Kreis/Bogen und Stempel (Phase 2, siehe [Spec](specs/textfunktion.md))
- [ ] Text auf freier Bézierkurve (Phase 3)
- [ ] Text entlang eines SVG-Pfads (Phase 4)
- [ ] Hilfe-Seite in der Anwendung

## Langfristig

- [ ] Web-Schneide-Server (Raspberry Pi am Plotter, Upload aus dem Browser). `plotcore` ist schon dafür vorbereitet.
- [ ] Echtes Nesting (platzsparendes Anordnen)
