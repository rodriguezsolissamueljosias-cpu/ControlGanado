#define AppName "Control Ganado"
#define AppVersion "0.1.0"
#define AppPublisher "Control Ganado"

[Setup]
AppId={{AE7E1825-12B3-4E43-8D42-F2D61B565426}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\ControlGanado
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist
OutputBaseFilename=ControlGanado-Instalador
Compression=lzma
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\ControlGanado.exe

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"

[Files]
Source: "dist\ControlGanadoDesktop\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Control Ganado"; Filename: "{app}\ControlGanado.exe"
Name: "{autodesktop}\Control Ganado"; Filename: "{app}\ControlGanado.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ControlGanado.exe"; Description: "Iniciar Control Ganado"; Flags: nowait postinstall skipifsilent
