; Inno Setup script for the official Genesis Compute Agent installer.
; Built by agent/build_agent.py. Per-user install, no administrator rights, no auto-start.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef SourceExe
  #define SourceExe "..\..\dist\build\GenesisComputeAgent.exe"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif
#ifndef OutputBaseFilename
  #define OutputBaseFilename "GenesisComputeAgent-1.0.0-windows-x64-setup"
#endif

[Setup]
AppId={{B99E1E6B-2E8D-4F6F-9C63-2F5B6A2D8C41}
AppName=Genesis Compute Agent
AppVersion={#AppVersion}
AppVerName=Genesis Compute Agent {#AppVersion}
AppPublisher=Genesis Compute Agent
DefaultDirName={localappdata}\Programs\Genesis Compute Agent
DefaultGroupName=Genesis Compute Agent
DisableProgramGroupPage=yes
DisableStartupPrompt=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBaseFilename}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\GenesisComputeAgent.exe
; No [Registry] Run entry is written: auto-start is never enabled silently.

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "{#SourceExe}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Genesis Compute Agent"; Filename: "{app}\GenesisComputeAgent.exe"
Name: "{group}\Uninstall Genesis Compute Agent"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Genesis Compute Agent"; Filename: "{app}\GenesisComputeAgent.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\GenesisComputeAgent.exe"; Description: "Launch Genesis Compute Agent"; Flags: nowait postinstall skipifsilent
