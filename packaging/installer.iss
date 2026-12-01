; Inno Setup script for the SimCaste Windows installer (Subcaste Sound).
; Built by tools\build_windows.ps1 after PyInstaller has produced dist\SimCaste.

#define AppName "SimCaste"
#define AppVersion "0.1.0"
#define Company "Subcaste Sound"

[Setup]
AppId={{6E2C1B57-3F0A-4C8E-9A3B-5B9D2E7F1C40}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#Company}
AppComments=The loudspeaker design, simulation and measurement suite
DefaultDirName={autopf}\{#Company}\{#AppName}
DefaultGroupName={#Company}
OutputDir=..\dist\installer
OutputBaseFilename=SimCaste-{#AppVersion}-setup
SetupIconFile=..\app\speakersim_app\theme\brand\app.ico
UninstallDisplayIcon={app}\SimCaste.exe
Compression=lzma2/max
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
ChangesAssociations=yes
PrivilegesRequiredOverridesAllowed=dialog

[Files]
Source: "..\dist\SimCaste\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\SimCaste.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\SimCaste.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Registry]
; .ssim project files open in SimCaste
Root: HKA; Subkey: "Software\Classes\.ssim"; ValueType: string; ValueData: "SubcasteSound.SimCaste.Project"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\SubcasteSound.SimCaste.Project"; ValueType: string; ValueData: "SimCaste project"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SubcasteSound.SimCaste.Project\DefaultIcon"; ValueType: string; ValueData: "{app}\SimCaste.exe,0"
Root: HKA; Subkey: "Software\Classes\SubcasteSound.SimCaste.Project\shell\open\command"; ValueType: string; ValueData: """{app}\SimCaste.exe"" ""%1"""

[Run]
Filename: "{app}\SimCaste.exe"; Description: "Launch SimCaste"; Flags: nowait postinstall skipifsilent
