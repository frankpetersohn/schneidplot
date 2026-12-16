; Inno-Setup-Skript für SchneidPlot
; Bauen (nach PyInstaller):  iscc /DAppVersion=0.1.0 packaging\installer.iss
; Ergebnis: packaging\Output\SchneidPlot-Setup-<Version>.exe

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6B0B6E42-3C1E-4D57-9C2B-5C4A1F0E7A11}
AppName=SchneidPlot
AppVersion={#AppVersion}
AppPublisher=BerufsschulCampus Schwalmstadt
DefaultDirName={autopf}\SchneidPlot
DefaultGroupName=SchneidPlot
DisableProgramGroupPage=yes
OutputBaseFilename=SchneidPlot-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
; Installation ohne Administratorrechte möglich (wählbar: nur für mich / für alle)
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallDisplayIcon={app}\SchneidPlot.exe
#ifexist "schneidplot.ico"
SetupIconFile=schneidplot.ico
#endif

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "Desktop-Verknüpfung erstellen"; GroupDescription: "Zusätzliche Symbole:"
Name: "assoc"; Description: "HPGL-Dateien (.plt, .hpgl) mit SchneidPlot öffnen"; GroupDescription: "Dateizuordnung:"; Flags: unchecked

[Files]
Source: "..\dist\SchneidPlot\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\SchneidPlot"; Filename: "{app}\SchneidPlot.exe"
Name: "{group}\Beispieldateien"; Filename: "{app}\_internal\examples"
Name: "{group}\SchneidPlot deinstallieren"; Filename: "{uninstallexe}"
Name: "{autodesktop}\SchneidPlot"; Filename: "{app}\SchneidPlot.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.plt\OpenWithProgids"; ValueType: string; ValueName: "SchneidPlot.hpgl"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.hpgl\OpenWithProgids"; ValueType: string; ValueName: "SchneidPlot.hpgl"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\SchneidPlot.hpgl"; ValueType: string; ValueName: ""; ValueData: "HPGL-Schneidedatei"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\SchneidPlot.hpgl\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\SchneidPlot.exe"" ""%1"""; Tasks: assoc

[Run]
Filename: "{app}\SchneidPlot.exe"; Description: "SchneidPlot starten"; Flags: nowait postinstall skipifsilent
