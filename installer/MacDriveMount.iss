; Inno Setup script for Mac Drive Mount.
; Build:  ISCC.exe installer\MacDriveMount.iss   (after running PyInstaller)

#define AppName "Mac Drive Mount"
#define AppVersion "1.0.0"
#define AppExe "MacDriveManager.exe"

[Setup]
AppId={{6B0C2E1D-8E4A-4B7C-9F3E-5A1D2C3B4E5F}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Mac Drive Mount
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=MacDriveMount-Setup-{#AppVersion}
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Files]
Source: "..\dist\MacDriveMount\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "redist\winfsp.msi"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: not WinFspInstalled

[Icons]
Name: "{group}\Mac Drive Manager"; Filename: "{app}\{#AppExe}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"

[Registry]
; Tray helper for every user: prompts for passwords of encrypted Mac drives.
Root: HKLM; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; \
  ValueName: "MacDriveManager"; ValueData: """{app}\{#AppExe}"" --tray"; Flags: uninsdeletevalue

[Run]
Filename: "msiexec.exe"; Parameters: "/i ""{tmp}\winfsp.msi"" /qb- /norestart"; \
  StatusMsg: "Installing WinFsp (file system driver)..."; Check: not WinFspInstalled; Flags: waituntilterminated
Filename: "{app}\macmount.exe"; Parameters: "install-service"; StatusMsg: "Starting the Mac Drive Mount service..."; \
  Flags: runhidden waituntilterminated
Filename: "{app}\{#AppExe}"; Parameters: "--tray"; Flags: nowait runasoriginaluser skipifsilent
Filename: "{app}\{#AppExe}"; Description: "Open Mac Drive Manager"; Flags: nowait postinstall runasoriginaluser skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM {#AppExe}"; Flags: runhidden; RunOnceId: "KillTray"
Filename: "{app}\macmount.exe"; Parameters: "uninstall-service"; Flags: runhidden waituntilterminated; RunOnceId: "DelService"

[UninstallDelete]
; Settings, logs and saved (DPAPI-encrypted) passwords.
Type: filesandordirs; Name: "{commonappdata}\MacDriveMount"

[Code]
function WinFspInstalled: Boolean;
var
  Dir: String;
begin
  Result := RegQueryStringValue(HKLM32, 'SOFTWARE\WinFsp', 'InstallDir', Dir) and
            FileExists(AddBackslash(Dir) + 'bin\winfsp-x64.dll');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  { Upgrade: stop the service and tray app so their files can be replaced. }
  Exec(ExpandConstant('{sys}\sc.exe'), 'stop MacDriveMount', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#AppExe}', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM macmount.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(1500);
  Result := '';
end;
