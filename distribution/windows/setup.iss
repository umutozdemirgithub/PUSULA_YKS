; Pusula YKS 10.0.1 — Inno Setup 6; use the producer build script.
#ifndef Mode
  #error Mode must be Online or Offline
#endif
#ifndef DistRoot
  #error DistRoot must be specified
#endif
#define Product "Pusula YKS " + Mode
#define Binary "Pusula_YKS_" + Mode
#if Mode == "Offline"
  #define ProductID "PusulaYKS.Offline"
#else
  #define ProductID "PusulaYKS.Online"
#endif
[Setup]
AppId={#ProductID}
AppName={#Product}
AppVersion=10.0.1
AppVerName={#Product} 10.0.1 PREMIUM
AppPublisher=Pusula YKS
DefaultDirName={localappdata}\Programs\PusulaYKS\{#Mode}
DefaultGroupName={#Product}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputBaseFilename={#Binary}_Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=pusula.ico
UninstallDisplayIcon={app}\{#Binary}.exe
VersionInfoVersion=10.0.1.0
VersionInfoProductName={#Product}
CloseApplications=yes
RestartApplications=no
UsePreviousAppDir=yes
[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
[Tasks]
Name: "desktopicon"; Description: "Masaüstü kısayolu oluştur"; Flags: checkedonce
[Files]
Source: "{#DistRoot}\{#Binary}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\{#Product}"; Filename: "{app}\{#Binary}.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\{#Product}"; Filename: "{app}\{#Binary}.exe"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{autoprograms}\{#Product} Kaldır"; Filename: "{uninstallexe}"
[Run]
Filename: "{app}\{#Binary}.exe"; Description: "Pusula YKS uygulamasını aç"; Flags: nowait postinstall skipifsilent
; No UninstallDelete entry for data: LOCALAPPDATA\PusulaYKS\{#Mode} remains.
