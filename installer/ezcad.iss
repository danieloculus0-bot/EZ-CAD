[Setup]
AppId={{A581827A-C25F-4B12-A5F7-D643F52E4D82}
AppName=EZ-CAD
AppVersion=0.4.1
AppPublisher=BEAN
AppPublisherURL=https://github.com/danieloculus0-bot/EZ-CAD
DefaultDirName={localappdata}\Programs\EZ-CAD
DefaultGroupName=EZ-CAD
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=EZ-CAD-Setup-x64
SetupIconFile=..\build\ezcad.ico
UninstallDisplayIcon={app}\EZ-CAD.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
CloseApplications=yes
[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked
[Files]
Source: "..\build\runtime\*"; DestDir: "{app}\runtime"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\build\ezcad.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\build\EZ-CAD.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{autoprograms}\EZ-CAD"; Filename: "{app}\EZ-CAD.exe"; WorkingDir: "{app}"; IconFilename: "{app}\ezcad.ico"
Name: "{autodesktop}\EZ-CAD"; Filename: "{app}\EZ-CAD.exe"; WorkingDir: "{app}"; IconFilename: "{app}\ezcad.ico"; Tasks: desktopicon
[Run]
Filename: "{app}\EZ-CAD.exe"; Description: "Launch EZ-CAD"; Flags: nowait postinstall skipifsilent
