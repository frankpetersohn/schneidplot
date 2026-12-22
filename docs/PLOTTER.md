# Mimaki CG-60SR – Hardware-Wissen

## Anschluss und Treiber (Windows)

- **Schnittstelle:** Der CG-60SR läuft nur über **USB**, ein RS-232C-Kabel unterstützt er laut Mimaki nicht.
- **Treiber**, beide unter <https://mimaki.com/download/cutting.html> (dort den CG-60SR auswählen):
  1. **Mimaki Driver** (USB-Gerätetreiber). Vor der Installation das USB-Kabel abziehen und erst nach dem Neustart wieder einstecken.
  2. **CG-60SR Printer Driver** (ver. 1.60). Er legt den Drucker an, an den SchneidPlot die RAW-Daten schickt. Offiziell gilt er bis Windows 10. Für die neuere CG-SRIII-Serie meldet Mimaki, dass der Druckertreiber 1.6 unter Windows 11 funktioniert. Für den CG-60SR ist das nicht offiziell bestätigt.
- **USB-1.1-Hinweis von Mimaki:** Unter Windows 10/11 kann die Verbindung je nach USB-Typ-C-Controller (UCSI) scheitern. Dann einen anderen Port nehmen, am besten direkt am Mainboard.
- **Wenn RAW-Daten nicht ankommen:** Einen zweiten Drucker mit dem Treiber „Generic / Text Only“ auf denselben USB-Port legen und an diesen senden.

## Einstellungen am Gerät

| Einstellung | Weg | Wert |
|---|---|---|
| Befehlssprache | LOCAL › FUNCTION › SET UP › COMMAND | **MGL-IIc** (Werkseinstellung). AUTO geht meist auch, kann aber `ERR16 AUTO I/F` melden. |
| Schrittweite | FUNCTION › SET UP › STEP SIZE | 0,025 mm (Standard) oder 0,01 mm, **muss zur Software passen** |
| Ursprung | LOCAL, Messer mit den Jog-Tasten positionieren, ENTER | liegt unten rechts im Schneidbereich |
| Empfangsbereit | REMOTE-Taste | wechselt zwischen LOCAL und REMOTE |

Druck, Geschwindigkeit und Messer-Offset sind die Werkzeugeinstellungen CUT1 bis CUT3 am Gerät. SchneidPlot setzt Druck und Offset nie. Die Geschwindigkeit sendet es nur, wenn unter „Schneiden“ ein Wert eingestellt ist (Standard: „vom Gerät“). Das Gerät kennt 1–10 cm/s in 1er-Schritten und 10–60 cm/s in 5er-Schritten.

**Noch nicht am Plotter getestet:** Übernimmt der CG-60SR den gesendeten `VS`-Wert, oder hat die Einstellung am Bedienfeld Vorrang?

**ASCII DUMP:** Mit dieser Funktion druckt der Plotter die empfangenen Daten als Text aus. Damit lässt sich herausfinden, was FineCut sendet, zum Beispiel für die Abfrage der Blattgröße.

## Koordinaten

- Ursprung **unten rechts** (von vorn gesehen)
- **X** = Vorschubrichtung (Blatt vor/zurück), **Y** = Wagenrichtung (quer)
- **Ausrichtung bestätigt (Dezember 2026):** Der Schnitt entspricht der Darstellung in SchneidPlot, auch bei Textfeldern.
- Der Plotter hält ab dem gesetzten Ursprung einen eigenen Randabstand. Beim ersten Test lagen zwischen Materialkante und Schnitt ca. 20 mm, plus der eingestellte Versatz.

## Befehlssprache MGL-IIc (HP-GL-kompatibel)

SchneidPlot verwendet nur diese Befehle:

| Befehl | Bedeutung |
|---|---|
| `IN;` | Initialisieren |
| `SP1;` / `SP0;` | Werkzeug wählen / ablegen |
| `PUx,y;` | Messer hoch, zu (x,y) fahren |
| `PDx,y,x,y,…;` | Messer runter, Linienzug schneiden |
| `VSn;` | Geschwindigkeit in cm/s, nur wenn in SchneidPlot eingestellt |

Einheiten: Bei STEP SIZE 0,025 mm entsprechen 40 Einheiten 1 mm, bei 0,01 mm sind es 100 Einheiten.

## Offene Punkte

- **Blattgröße abfragen:** FineCut kann das. Dafür braucht es einen Rückkanal, also direkten USB-Zugriff statt der Druckerwarteschlange. Die Abfragesequenz ist noch unbekannt und lässt sich per ASCII DUMP oder USBPcap/Wireshark ermitteln.
- **Passermarken (Print & Cut):** Das Gerät kann Passermarken erkennen. Das Protokoll dafür ist nicht dokumentiert.
