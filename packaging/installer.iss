; Mission Control installer (Inno Setup 6). Built by packaging/build.py, which passes AppVersion, AppFolder and OutFolder.
[Setup]
AppId={{7C1E5B1E-52B7-4B0B-9E59-6A0C2D7F4A01}
AppName=Mission Control
AppVersion={#AppVersion}
AppVerName=Mission Control {#AppVersion}
AppPublisher=MaSsTerKidd0
AppPublisherURL=https://github.com/MaSsTerKidd0/MultiAgentMissionControl
AppSupportURL=https://github.com/MaSsTerKidd0/MultiAgentMissionControl/issues
AppUpdatesURL=https://github.com/MaSsTerKidd0/MultiAgentMissionControl/releases
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\Mission Control
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
AppMutex=MissionControlAppRunning
SetupIconFile={#AppFolder}\_internal\mission_control\web\icon.ico
UninstallDisplayIcon={app}\Mission Control.exe
UninstallDisplayName=Mission Control
OutputDir={#OutFolder}
OutputBaseFilename=MissionControl-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktopicon; Description: "Create a &desktop shortcut"

; The program folder holds only our files, so an update starts clean. Notes and settings live elsewhere.
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#AppFolder}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Mission Control"; Filename: "{app}\Mission Control.exe"
Name: "{autodesktop}\Mission Control"; Filename: "{app}\Mission Control.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Mission Control.exe"; Description: "Open Mission Control"; Flags: nowait postinstall skipifsilent

[Messages]
FinishedLabel=Mission Control is installed. It has no accounts or keys inside: sign in to your own agents under Profile, Connections. The guide is in Documents\Mission Control after the first start.
