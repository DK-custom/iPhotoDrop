; Установщик iPhotoDrop. Сборка: ISCC.exe installer\iPhotoDrop.iss (после PyInstaller в build\dist\iPhotoDrop)
#define AppName "iPhotoDrop"
#ifndef AppVersion
  #error Версию передаёт build.ps1 (/DAppVersion, из app/update.py)
#endif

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
; приветствие показываем только при обновлении (см. [Code])
DisableWelcomePage=no

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Значок на рабочем столе"; GroupDescription: "Дополнительно:"
Name: "appledevices"; Description: "Установить «Устройства Apple» (Windows 10 22H2+ / 11) или iTunes на старых Windows 10 — нужен интернет, без них iPhone не виден"; GroupDescription: "Компоненты Apple:"

[Files]
Source: "..\build\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#ifndef Public
Source: "driver\*"; DestDir: "{app}\driver"; Flags: ignoreversion skipifsourcedoesntexist
#endif
Source: "setup-deps.ps1"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

; Меню Проводника «Повернуть вправо/влево» для уже скопированных файлов. Расширения — как ROTATABLE в app/rotate.py
[Registry]
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpg\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть вправо (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpg\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpg\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpg\shell\iPhotoDrop.1Right\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 1 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpg\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть влево (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpg\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpg\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpg\shell\iPhotoDrop.2Left\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 3 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpeg\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть вправо (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpeg\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpeg\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpeg\shell\iPhotoDrop.1Right\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 1 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpeg\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть влево (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpeg\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpeg\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.jpeg\shell\iPhotoDrop.2Left\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 3 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heic\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть вправо (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heic\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heic\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heic\shell\iPhotoDrop.1Right\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 1 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heic\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть влево (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heic\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heic\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heic\shell\iPhotoDrop.2Left\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 3 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heif\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть вправо (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heif\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heif\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heif\shell\iPhotoDrop.1Right\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 1 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heif\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть влево (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heif\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heif\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.heif\shell\iPhotoDrop.2Left\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 3 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.png\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть вправо (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.png\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.png\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.png\shell\iPhotoDrop.1Right\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 1 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.png\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть влево (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.png\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.png\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.png\shell\iPhotoDrop.2Left\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 3 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.dng\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть вправо (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.dng\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.dng\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.dng\shell\iPhotoDrop.1Right\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 1 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.dng\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть влево (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.dng\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.dng\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.dng\shell\iPhotoDrop.2Left\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 3 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mov\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть вправо (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mov\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mov\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mov\shell\iPhotoDrop.1Right\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 1 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mov\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть влево (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mov\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mov\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mov\shell\iPhotoDrop.2Left\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 3 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mp4\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть вправо (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mp4\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mp4\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mp4\shell\iPhotoDrop.1Right\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 1 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mp4\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть влево (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mp4\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mp4\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.mp4\shell\iPhotoDrop.2Left\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 3 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.m4v\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть вправо (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.m4v\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.m4v\shell\iPhotoDrop.1Right"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.m4v\shell\iPhotoDrop.1Right\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 1 ""%1"""
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.m4v\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Повернуть влево (iPhotoDrop)"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.m4v\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppName}.exe"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.m4v\shell\iPhotoDrop.2Left"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"
Root: HKLM; Subkey: "Software\Classes\SystemFileAssociations\.m4v\shell\iPhotoDrop.2Left\command"; ValueType: string; ValueData: """{app}\{#AppName}.exe"" --rotate 3 ""%1"""

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\setup-deps.ps1"" -Mode driver"; StatusMsg: "Установка драйвера Apple USB…"; Flags: runhidden waituntilterminated; Check: not IsUpdate
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\setup-deps.ps1"" -Mode appledevices"; StatusMsg: "Установка компонентов Apple (Устройства Apple или iTunes)… может занять несколько минут"; Flags: runhidden waituntilterminated runasoriginaluser; Tasks: appledevices; Check: not IsUpdate
Filename: "{app}\{#AppName}.exe"; Description: "Запустить {#AppName}"; Flags: postinstall nowait skipifsilent
; обновление из приложения (/UPDATE=1) — вернуть пользователя в новую версию
Filename: "{app}\{#AppName}.exe"; Flags: nowait runasoriginaluser; Check: IsUpdate

[Messages]
ru.FinishedLabel=Установка завершена.%n%nЕсли «Устройства Apple» установились только что, их служба запустится после следующего входа в Windows.%nЕсли iPhone был подключён во время установки — отсоедините и снова подключите кабель, разблокируйте телефон и нажмите «Доверять».

[Code]
var
  PrevVersion: String;

function IsUpdate(): Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

function InitializeSetup(): Boolean;
begin
  if not RegQueryStringValue(HKLM, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6C1E0F2A-6E2B-4C1D-9B9E-1F0D2A7C4B11}_is1',
                             'DisplayVersion', PrevVersion) then
    PrevVersion := '';
  Result := True;
end;

procedure InitializeWizard();
begin
  if PrevVersion <> '' then
  begin
    WizardForm.Caption := 'Обновление {#AppName}';
    WizardForm.WelcomeLabel1.Caption := 'Обновление {#AppName} до версии {#AppVersion}';
    WizardForm.WelcomeLabel2.Caption := 'Сейчас установлена версия ' + PrevVersion + '.' + #13#10#13#10 +
      'Новая версия встанет на её место. Настройки, папка для фото и список уже скопированного сохранятся.' + #13#10#13#10 +
      'Если iPhotoDrop открыт, установщик предложит его закрыть.';
  end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (PageID = wpWelcome) and (PrevVersion = '');   // при первой установке приветствие не нужно
end;
