; Inno Setup script — creates BusinessERP-Setup.exe (Windows installer)
#define AppName "Business ERP"
#define AppVersion GetEnv("ERP_VERSION")
#if AppVersion == ""
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6B3D2F1E-8C4A-4E5B-9A71-2C0D9E7F4B10}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Business ERP
DefaultDirName={autopf}\BusinessERP
DefaultGroupName={#AppName}
OutputDir=..\dist
OutputBaseFilename=BusinessERP-Setup-{#AppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\BusinessERP.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "firewall"; Description: "Allow other computers on my network to open the ERP (adds a firewall rule)"; GroupDescription: "Network:"

[Files]
Source: "..\dist\BusinessERP\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\BusinessERP.exe"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\BusinessERP.exe"; Tasks: desktopicon

[Run]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""Business ERP"" dir=in action=allow protocol=TCP localport=8000"; Flags: runhidden; Tasks: firewall
Filename: "{app}\BusinessERP.exe"; Description: "Start Business ERP now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Business ERP"""; Flags: runhidden; RunOnceId: "fwdel"

; Your data (database, settings, attachments) is kept in %USERPROFILE%\BusinessERP and is NOT deleted on uninstall.
