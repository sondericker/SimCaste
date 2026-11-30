; Inno Setup script for the SpeakerSim Windows installer (Subcaste Sound).
; Built by tools\build_windows.ps1 after PyInstaller has produced dist\SpeakerSim.

#define AppName "SpeakerSim"
#define AppVersion "0.1.0"
#define Company "Subcaste Sound"

[Setup]
AppId={{6E2C1B57-3F0A-4C8E-9A3B-5B9D2E7F1C40}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#Company}
DefaultDirName={autopf}\{#Company}\{#AppName}
DefaultGroupName={#Company}
OutputDir=..\dist\installer
OutputBaseFilename=SpeakerSim-{#AppVersion}-setup
SetupIconFile=..\app\speakersim_app\theme\brand\app.ico
UninstallDisplayIcon={app}\SpeakerSim.exe
Compression=lzma2/max
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
ChangesAssociations=yes

[Files]
Source: "..\dist\SpeakerSim\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\SpeakerSim.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\SpeakerSim.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Registry]
; .ssim project files open in SpeakerSim
Root: HKA; Subkey: "Software\Classes\.ssim"; ValueType: string; ValueData: "SubcasteSound.SpeakerSim.Project"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\SubcasteSound.SpeakerSim.Project"; ValueType: string; ValueData: "SpeakerSim project"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SubcasteSound.SpeakerSim.Project\DefaultIcon"; ValueType: string; ValueData: "{app}\SpeakerSim.exe,0"
Root: HKA; Subkey: "Software\Classes\SubcasteSound.SpeakerSim.Project\shell\open\command"; ValueType: string; ValueData: """{app}\SpeakerSim.exe"" ""%1"""

[Run]
Filename: "{app}\SpeakerSim.exe"; Description: "Launch SpeakerSim"; Flags: nowait postinstall skipifsilent
