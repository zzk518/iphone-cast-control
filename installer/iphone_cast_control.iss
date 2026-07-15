#define MyAppName "iPhone Cast Control"
#ifndef MyAppVersion
#define MyAppVersion "1.0.0"
#endif
#define MyAppPublisher "iPhone Cast Control contributors"
#define ReleaseDir "..\dist\release"

[Setup]
AppId={{0A45387C-56E8-40D2-A44B-278583C67B85}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\iPhone Cast Control
DefaultGroupName={#MyAppName}
OutputDir=..\dist\installer
OutputBaseFilename=iPhoneCastControl-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
UninstallDisplayIcon={app}\iPhoneCastControl.exe
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "{#ReleaseDir}\iPhoneCastControl.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ReleaseDir}\ESP32Flasher.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ReleaseDir}\SetupDependencies.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ReleaseDir}\QUICKSTART.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ReleaseDir}\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ReleaseDir}\firmware\*.bin"; DestDir: "{app}\firmware"; Flags: ignoreversion
Source: "{#ReleaseDir}\esptool\esptool.exe"; DestDir: "{app}\esptool"; Flags: ignoreversion

[Icons]
Name: "{group}\iPhone 投屏控制"; Filename: "{app}\iPhoneCastControl.exe"
Name: "{group}\ESP32 固件烧录助手"; Filename: "{app}\ESP32Flasher.exe"
Name: "{group}\安装或修复投屏依赖"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\SetupDependencies.ps1"" -Repair"; WorkingDir: "{app}"
Name: "{group}\快速使用说明"; Filename: "{app}\QUICKSTART.md"
Name: "{autodesktop}\iPhone 投屏控制"; Filename: "{app}\iPhoneCastControl.exe"

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\SetupDependencies.ps1"""; Description: "安装 Bonjour、UxPlay 并配置防火墙（需要网络）"; Flags: postinstall skipifsilent
Filename: "{app}\iPhoneCastControl.exe"; Description: "启动 iPhone 投屏控制"; Flags: nowait postinstall skipifsilent unchecked
