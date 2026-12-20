# Hardwaretest: Rückmeldung beim Senden

**Datum:** ________  **Version/Commit:** ________

Hintergrund: Am 18.12.2026 blieb ein Auftrag mit „Fehler“ in der Windows-Warteschlange hängen und hielt vier weitere auf. SchneidPlot meldete trotzdem „gesendet“. Ob der Mimaki-Port-Monitor Fehler zuverlässig an die Warteschlange meldet, ist noch offen.

## 1. Normalfall

Plotter bereit (Material, Ursprung, REMOTE), ein kleines Motiv senden.

- [ ] Vor dem Senden erscheint keine ACHTUNG-Warnung
- [ ] Die Statusleiste zeigt „Auftrag Nr. … wird übertragen“ und danach „… wurde übertragen“

## 2. Plotter nicht bereit

Plotter auf LOCAL lassen (oder USB-Kabel ziehen) und ein Motiv senden. Bis zu fünf Minuten warten.

- [ ] SchneidPlot meldet „Der Plotter nimmt Auftrag Nr. … nicht an“
- [ ] Wie lange hat es bis zur Meldung gedauert? ______ s
- [ ] Welcher Status stand in der Meldung? ______

## 3. Blockierte Warteschlange

Den hängenden Auftrag aus Schritt 2 liegen lassen und erneut senden.

- [ ] Die Rückfrage beginnt mit ACHTUNG und nennt den blockierenden Auftrag

Danach die Warteschlange leeren (Einstellungen › Drucker › Druckwarteschlange öffnen).

## Ergebnis

Auffälligkeiten:
