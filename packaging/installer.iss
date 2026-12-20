; Inno Setup 6/7 — installer Windows VO Pipeline (dibangun lewat build.bat setelah PyInstaller).
; Dipasang per pengguna (tanpa hak admin). Model Whisper tidak dibundel: diunduh saat pertama dipakai.
#define AppName "VO Pipeline"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{3F1B7C52-9A4E-4D2B-8E61-0C5A7D9B2E14}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=SYNORV
AppPublisherURL=https://synorv.com
AppSupportURL=https://github.com/synorv/synorv-vo-pipeline/issues
AppCopyright=Copyright (c) 2026 SYNORV
VersionInfoCompany=SYNORV
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#AppName}.exe
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=VO-Pipeline-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
UninstallDisplayName={#AppName}

[Languages]
; Indonesian.isl tidak termasuk paket bahasa resmi Inno Setup -> pakai bawaan
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Buat ikon di desktop"; GroupDescription: "Ikon tambahan:"

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{group}\{#AppName} (bisa dibuka dari HP)"; Filename: "{app}\{#AppName}.exe"; Parameters: "--lan"
Name: "{group}\Folder hasil"; Filename: "{userdocs}\{#AppName}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

[Dirs]
Name: "{userdocs}\{#AppName}"

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "Jalankan {#AppName} sekarang"; Flags: nowait postinstall skipifsilent

; Data pengguna (%LOCALAPPDATA%\VO Pipeline: config, preset, model) dan hasil di Documents
; SENGAJA tidak dihapus saat uninstall. API key ada di Windows Credential Manager.
