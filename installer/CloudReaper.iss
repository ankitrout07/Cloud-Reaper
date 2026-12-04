; =============================================================================
; Cloud-Reaper — Inno Setup installer script
; =============================================================================
; Build the payload first (see installer/build.ps1):
;   1. PyInstaller  -> dist\CloudReaper\        (CloudReaper.exe + _internal\)
;   2. Go engine    -> bin\reaper-engine.exe    (already built, or `make build`)
;   3. This script  -> dist-installer\CloudReaper-Setup-<ver>.exe
;
; Install layout ({app}):
;   CloudReaper.exe          launcher (starts Go unified engine + web dashboard)
;   _internal\               Python runtime + bundled app
;   bin\reaper-engine.exe    Go performance core
;   pyproject.toml           repo-root marker used by both runtimes
;   docs\                    documentation indexed by the RAG engine
;   data\                    SQLite database lives here (created at runtime)
; =============================================================================

#define MyAppName      "Cloud-Reaper"
#ifndef MyAppVersion
  #define MyAppVersion   "1.0.0"
#endif
#define MyAppPublisher "ankitrout07"
#define MyAppURL       "https://github.com/ankitrout07/Cloud-Reaper"
#define MyAppExeName   "CloudReaper.exe"

[Setup]
; Unique AppId — do NOT change between releases or upgrades won't be detected.
AppId={{7E4C2A91-3B5D-4F8E-9A1C-2D6E8F0B4A37}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}

; Per-user install (no admin required): %LOCALAPPDATA%\Programs\Cloud-Reaper
; The app writes its SQLite DB to {app}\data, so the install dir must be
; user-writable — per-user install satisfies this.
DefaultDirName={localappdata}\Programs\Cloud-Reaper
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

OutputDir=..\dist-installer
OutputBaseFilename=CloudReaper-Setup-{#MyAppVersion}
SetupIconFile=..\src\reaper\web\static\assets\favicon.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Dirs]
Name: "{app}\data"
Name: "{app}\bin"

[Files]
; --- PyInstaller bundle (CloudReaper.exe + _internal\) ---
Source: "..\dist\CloudReaper\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

; --- Go performance engine ---
Source: "..\bin\reaper-engine.exe"; DestDir: "{app}\bin"; Flags: ignoreversion

; --- Repo-root marker so Python/Go resolve {app} as the data root ---
Source: "..\pyproject.toml"; DestDir: "{app}"; Flags: ignoreversion

; --- Documentation for the RAG search engine ---
Source: "..\docs\*"; DestDir: "{app}\docs"; Flags: recursesubdirs createallsubdirs ignoreversion; Excludes: "*.pyc"

; --- Environment template (rename to .env to override defaults) ---
Source: "env.example"; DestDir: "{app}"; DestName: ".env.example"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\data"
