; RL Practice Hub installer (Inno Setup 6). Build with installer\build.ps1, which passes the version.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "RL Practice Hub"
#define Root ".."

[Setup]
AppId={{6B1E2F4C-3A7D-4E59-9C1B-52D8F0A7E3B1}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=RL Practice Hub
; no spaces: bot commands go through RLBotServer, which splits on spaces (short 8.3 names can be off)
DefaultDirName={localappdata}\Programs\RLPracticeHub
DisableDirPage=yes
DisableProgramGroupPage=yes
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir={#Root}\dist
OutputBaseFilename=RL-Practice-Hub-Setup-{#AppVersion}
SetupIconFile={#Root}\app\icon.ico
UninstallDisplayIcon={app}\app\icon.ico
UninstallDisplayName={#AppName}
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "classic"; Description: "Also set up classic bots (the older RLBot v4 pack: 70+ more bots, fixed skill, no coaching reports; needs RLBotGUI)"; GroupDescription: "Extras:"; Flags: unchecked

[Files]
Source: "{#Root}\app\*"; DestDir: "{app}\app"; Excludes: "__pycache__\*,*.pyc"; Flags: recursesubdirs ignoreversion
Source: "{#Root}\tools\*"; DestDir: "{app}\tools"; Excludes: "__pycache__\*,*.pyc"; Flags: recursesubdirs ignoreversion
Source: "{#Root}\classic\*"; DestDir: "{app}\classic"; Flags: recursesubdirs ignoreversion
Source: "{#Root}\plugin\RLPracticeHubHost.dll"; DestDir: "{app}\plugin"; Flags: ignoreversion
Source: "{#Root}\scene\scene.json"; DestDir: "{app}\scene"; Flags: ignoreversion
Source: "{#Root}\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
; the app's own Python 3.11 with its packages (made by build.ps1)
Source: "{#Root}\build\runtime\*"; DestDir: "{app}\runtime"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\{#AppName}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app\hub.py"""; WorkingDir: "{app}\app"; IconFilename: "{app}\app\icon.ico"; Comment: "Bots, LAN and coaching for Rocket League"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app\hub.py"""; WorkingDir: "{app}\app"; IconFilename: "{app}\app\icon.ico"; Comment: "Bots, LAN and coaching for Rocket League"; Tasks: desktopicon

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app\hub.py"""; WorkingDir: "{app}\app"; Description: "Open {#AppName}"; Flags: postinstall nowait
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -NoExit -File ""{app}\classic\install-classic.ps1"""; Description: "Set up classic bots"; Tasks: classic; Check: ClassicReady; Flags: postinstall nowait skipifsilent
Filename: "https://rlbot.org/"; Description: "Get RLBotGUI for the classic bots"; Tasks: classic; Check: not ClassicReady; Flags: postinstall shellexec nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\app\__pycache__"
Type: filesandordirs; Name: "{app}\tools\__pycache__"


[Code]
function ClassicReady: Boolean;
begin
  Result := FileExists(ExpandConstant('{localappdata}\RLBotGUIX\Python311\python.exe'))
    and DirExists(ExpandConstant('{localappdata}\RLBotGUIX\RLBotPackDeletable'));
end;
