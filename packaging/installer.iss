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
SetupMutex=MissionControlSetupRunning
; Programs started by setup inherit this guard, and then can't follow folder links. The agents' own folders are full of
; those. The guard protects installers with administrator rights, which this one never has.
RedirectionGuard=no
SetupIconFile={#AppFolder}\app-{#AppVersion}\mission_control\web\icon.ico
UninstallDisplayIcon={app}\Mission Control.exe
UninstallDisplayName=Mission Control
OutputDir={#OutFolder}
OutputBaseFilename=MissionControl-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktopicon; Description: "Create a &desktop shortcut"

; Each version has its own folder next to the exe, and the exe is replaced last. So when an update breaks off, the old
; version still works. The folders of other versions are removed at the very end. Notes and settings live elsewhere.
[Files]
Source: "{#AppFolder}\app-{#AppVersion}\*"; DestDir: "{app}\app-{#AppVersion}"; Flags: recursesubdirs ignoreversion
Source: "{#AppFolder}\Mission Control.exe"; DestDir: "{app}"; Flags: ignoreversion

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app-{#AppVersion}"

[Icons]
Name: "{autoprograms}\Mission Control"; Filename: "{app}\Mission Control.exe"
Name: "{autodesktop}\Mission Control"; Filename: "{app}\Mission Control.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Mission Control.exe"; Description: "Open Mission Control"; Flags: nowait postinstall skipifsilent

; The app updates itself with: /SILENT /UPDATE=1 /DIR=<its folder> /RUNAPP=<its exe>. Then setup waits until the app has
; closed, and opens it again at the end. Also when setup could not install: then that is still the old version.
[Code]
function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

function InitializeSetup: Boolean;
var
  Tries: Integer;
begin
  Result := True;
  if IsUpdate then
  begin
    Tries := 0;
    while CheckForMutexes('MissionControlAppRunning') and (Tries < 240) do
    begin
      Sleep(500);
      Tries := Tries + 1;
    end;
    Result := not CheckForMutexes('MissionControlAppRunning');
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Found: TFindRec;
begin
  if CurStep = ssPostInstall then
  begin
    DelTree(ExpandConstant('{app}\_internal'), True, True, True);  { from version 0.0.1 }
    if FindFirst(ExpandConstant('{app}\app-*'), Found) then
    try
      repeat
        if CompareText(Found.Name, 'app-{#AppVersion}') <> 0 then
          DelTree(ExpandConstant('{app}\') + Found.Name, True, True, True);
      until not FindNext(Found);
    finally
      FindClose(Found);
    end;
  end;
end;

procedure DeinitializeSetup;
var
  App: String;
  Code: Integer;
begin
  App := ExpandConstant('{param:RUNAPP|}');
  if IsUpdate and (App <> '') and FileExists(App) then
    Exec(App, '--after-update', '', SW_SHOWNORMAL, ewNoWait, Code);
end;

[Messages]
FinishedLabel=Mission Control is installed. It has no accounts or keys inside: sign in to your own agents under Profile, Connections. The guide is in Documents\Mission Control after the first start.
