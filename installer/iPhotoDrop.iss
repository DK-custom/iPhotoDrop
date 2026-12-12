; Установщик iPhotoDrop. Сборка: ISCC.exe installer\iPhotoDrop.iss (после PyInstaller в build\dist\iPhotoDrop)
#define AppName "iPhotoDrop"
#define AppVersion "1.0.0"

[Setup]
AppId={{6C1E0F2A-6E2B-4C1D-9B9E-1F0D2A7C4B11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppName}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
; Windows 10 1809+ (минимум Qt 6); Win7/8.1 не поддерживаются Python 3.12 и pymobiledevice3
MinVersion=10.0.17763
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppName}.exe
OutputDir=..\dist-installer
OutputBaseFilename={#AppName}-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Значок на рабочем столе"; GroupDescription: "Дополнительно:"
Name: "appledevices"; Description: "Установить «Устройства Apple» (Windows 10 22H2+ / 11) или iTunes на старых Windows 10 — нужен интернет, без них iPhone не виден"; GroupDescription: "Компоненты Apple:"

[Files]
Source: "..\build\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "driver\*"; DestDir: "{app}\driver"; Flags: ignoreversion skipifsourcedoesntexist
Source: "setup-deps.ps1"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\setup-deps.ps1"" -Mode driver"; StatusMsg: "Установка драйвера Apple USB…"; Flags: runhidden waituntilterminated
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\setup-deps.ps1"" -Mode appledevices"; StatusMsg: "Установка компонентов Apple (Устройства Apple или iTunes)… может занять несколько минут"; Flags: runhidden waituntilterminated runasoriginaluser; Tasks: appledevices
Filename: "{app}\{#AppName}.exe"; Description: "Запустить {#AppName}"; Flags: postinstall nowait skipifsilent

[Messages]
ru.FinishedLabel=Установка завершена.%n%nЕсли «Устройства Apple» установились только что, их служба запустится после следующего входа в Windows.%nЕсли iPhone был подключён во время установки — отсоедините и снова подключите кабель, разблокируйте телефон и нажмите «Доверять».
