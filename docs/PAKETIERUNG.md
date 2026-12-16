# Vom Python-Code zur installierbaren Software

## Das Problem

SchneidPlot ist Python-Code. Damit er auf einem Schulrechner läuft, bräuchte man Python, PySide6, svgelements und pywin32 in den richtigen Versionen. Das ist für Kolleginnen und Kollegen oder Schülerinnen und Schüler nicht zumutbar. Das Ziel ist eine `Setup.exe`, die man doppelklickt und die einen Startmenü-Eintrag und eine Desktop-Verknüpfung anlegt.

## Der Weg: zwei Stufen

```
Python-Code ──(1) PyInstaller──► dist/SchneidPlot/ ──(2) Inno Setup──► SchneidPlot-Setup-0.1.0.exe
                                 (Ordner mit .exe,                     (klassischer Windows-Installer
                                  Python + Qt drin)                     mit Deinstallation)
```

### Stufe 1: Bündeln mit PyInstaller

PyInstaller packt den Python-Interpreter, alle Bibliotheken und den eigenen Code in einen Ordner mit einer `SchneidPlot.exe`. Auf dem Zielrechner muss **kein Python installiert sein**.

- Konfiguration: `packaging/schneidplot.spec`
- Gewählt ist die **Ordner-Variante** (onedir). Sie startet in etwa einer Sekunde. Die Ein-Datei-Variante (onefile) müsste bei jedem Start erst alles entpacken. Sie startet dadurch langsamer und schlägt bei Virenscannern häufiger an.
- `console=False` sorgt dafür, dass kein schwarzes Konsolenfenster aufgeht.
- **Excludes:** Nicht benötigte Teile wie numpy, scipy und große Qt-Module bleiben draußen. Das macht das Paket mehrere hundert MB kleiner.

```bash
pip install -e ".[dev]"
pyinstaller packaging/schneidplot.spec --noconfirm
# -> dist/SchneidPlot/SchneidPlot.exe
```

Der Ordner `dist/SchneidPlot/` läuft schon so, als ZIP gepackt ist er die **portable Version** für den USB-Stick.

### Stufe 2: Installer mit Inno Setup

[Inno Setup](https://jrsoftware.org/isinfo.php) ist kostenlos, seit Jahrzehnten bewährt und unterstützt Deutsch. Das Skript `packaging/installer.iss` erzeugt eine Setup.exe mit diesen Eigenschaften:

- **Installation ohne Administratorrechte** (`PrivilegesRequired=lowest`). Wer Adminrechte hat, kann trotzdem „für alle Benutzer“ wählen. Das ist im Schulnetz wichtig.
- Startmenü-Eintrag, optional eine Desktop-Verknüpfung
- Optional werden `.plt`/`.hpgl`-Dateien mit SchneidPlot verknüpft
- Saubere Deinstallation über „Apps & Features“
- **Stille Installation** für die zentrale Verteilung: `SchneidPlot-Setup-0.1.0.exe /VERYSILENT /ALLUSERS`

```bash
iscc /DAppVersion=0.1.0 packaging\installer.iss
# -> packaging\Output\SchneidPlot-Setup-0.1.0.exe
```

## Automatisch bauen mit GitHub Actions

Die Installer muss niemand von Hand bauen, GitHub baut sie auf einem Windows-Rechner in der Cloud:

| Workflow | Auslöser | Was passiert |
|---|---|---|
| `.github/workflows/ci.yml` | jeder Push / Pull Request | Ruff und Tests unter Windows und Linux |
| `.github/workflows/release.yml` | Tag `v*` (z. B. `v0.2.0`) | Tests, PyInstaller und Inno Setup laufen. Installer und portable ZIP landen als **GitHub-Release**. |

**Ein Release veröffentlichen:**
1. Versionsnummer in `src/schneidplot/__init__.py` erhöhen, z. B. `0.2.0`
2. `CHANGELOG.md` ergänzen
3. Ausführen:
   ```bash
   git commit -am "Version 0.2.0"
   git tag v0.2.0
   git push && git push --tags
   ```
4. Nach einigen Minuten liegt die Setup.exe unter *Releases* im Repository.

Ein Probelauf ohne Release geht auch: Unter *Actions › Release › Run workflow* starten. Das Ergebnis liegt dann als Artefakt am Workflow-Lauf.

## Was noch zu beachten ist

| Thema | Erklärung | Empfehlung |
|---|---|---|
| **SmartScreen-Warnung** | Unsignierte Programme meldet Windows beim ersten Start als „unbekannter Herausgeber“. | Für den Schulbetrieb mit „Trotzdem ausführen“ akzeptabel. Ein Code-Signing-Zertifikat kostet Geld. Eine Alternative ist ein kostenloses Zertifikat über [SignPath Foundation](https://signpath.org) für Open-Source-Projekte. |
| **Virenscanner** | PyInstaller-Programme werden gelegentlich fälschlich gemeldet. | Die Ordner-Variante ist unauffälliger als onefile. Notfalls bei Microsoft als Fehlalarm melden. |
| **Mimaki-Treiber** | Der Installer kann sie nicht mitbringen, sie stehen unter Mimakis Lizenz. | Wie bisher separat installieren, siehe docs/PLOTTER.md |
| **Programmsymbol** | Noch keins vorhanden | `packaging/schneidplot.ico` ablegen (256×256, mehrere Größen). Spec und Installer übernehmen es automatisch. |
| **Updates** | Kein automatisches Update | Neue Setup.exe einfach drüberinstallieren, die Einstellungen bleiben erhalten. |
| **Paketgröße** | Qt ist groß | Schätzung, noch nicht unter Windows gemessen: Installer einige 10 MB, installiert gut 100 MB. Der Linux-Probebuild war 194 MB groß. Mit weiteren Excludes lässt sich das noch verkleinern. |

## Alternativen (zur Einordnung)

| Weg | Vorteil | Nachteil |
|---|---|---|
| **PyInstaller + Inno Setup** (gewählt) | bewährt, einfach, frei | größeres Paket, SmartScreen |
| Nuitka | übersetzt Python nach C, startet schneller, seltener Virenscanner-Fehlalarme | Build dauert deutlich länger und ist fehleranfälliger |
| MSIX / winget | modern, automatische Updates über winget | erfordert eine Signatur, mehr Aufwand |
| `pip install` / pipx | ideal für Entwickler | für Anwender ungeeignet |
| Umbau auf Web-Schneide-Server | nichts auf den Clients installieren | anderer Ansatz, siehe Roadmap |
