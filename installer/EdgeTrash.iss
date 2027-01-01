; EdgeTrash のインストーラー (Inno Setup 6)
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{7C1B0E5A-3D7F-4B8E-9A61-2F4C8D0E6B13}
AppName=EdgeTrash
AppVersion={#AppVersion}
DefaultDirName={autopf}\EdgeTrash
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
AppMutex=Local\EdgeTrashApp
OutputDir=..\release
OutputBaseFilename=EdgeTrash-setup
UninstallDisplayIcon={app}\EdgeTrash.exe
SetupIconFile=..\EdgeTrash.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"

[Tasks]
Name: "startup"; Description: "Windowsの起動時にEdgeTrashを自動で起動する"; Flags: unchecked

[InstallDelete]
; 入れ直しでチェックを外したときに、前の自動起動を残さない
Type: files; Name: "{userstartup}\EdgeTrash.lnk"

[Files]
Source: "..\dist\EdgeTrash\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\EdgeTrash"; Filename: "{app}\EdgeTrash.exe"
Name: "{userstartup}\EdgeTrash"; Filename: "{app}\EdgeTrash.exe"; Tasks: startup

[Run]
Filename: "{app}\EdgeTrash.exe"; Description: "EdgeTrashを起動する"; Flags: nowait postinstall skipifsilent
