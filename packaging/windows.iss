; Inno Setup script for HexStrike AI Studio (Windows installer)
; Compiled by packaging/build.py when Inno Setup 6 is available.

#define MyAppName "HexStrike AI Studio"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "HexStrike AI"
#define MyAppURL "https://github.com/0x4m4/hexstrike-ai"
#define MyAppExeName "HexStrikeAI.exe"

[Setup]
AppId={{8B2E5C41-9A77-4D6F-B3E2-5F1C0A7D9E44}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\HexStrikeAI
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist\installers
OutputBaseFilename=HexStrikeAI-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#MyAppName}
SetupIconFile=..\packaging\hexstrike.ico
UninstallDisplayIcon={app}\HexStrikeAI.exe

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; \
    GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\HexStrikeAI\*"; DestDir: "{app}"; \
    Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; \
    Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; \
    Description: "{cm:LaunchProgram,{#MyAppName}}"; \
    Flags: nowait postinstall skipifsilent
