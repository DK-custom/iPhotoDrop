# Зависимости iPhotoDrop. Вызывается установщиком.
#   -Mode driver        (от администратора) драйвер Apple USB x64, если его нет в системе
#   -Mode appledevices  (от пользователя)   «Устройства Apple» из Microsoft Store (на Windows 10 до 22H2 — iTunes), если нет ни их, ни iTunes
param([Parameter(Mandatory)][ValidateSet('driver', 'appledevices')][string]$Mode)

$log = Join-Path $env:TEMP 'iPhotoDrop-setup.log'
function Log($m) { Add-Content -LiteralPath $log -Value "$(Get-Date -Format s) [$Mode] $m" -Encoding UTF8 }

# фоновая служба «Устройств Apple» — их программа автозагрузки; включить, если её выключили (State 0/1 → 2)
function Enable-AppleAutostart {
    $k = 'HKCU:\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\SystemAppData\AppleInc.AppleDevices_nzyj5cx40ttqa\AppleInc.AppleDevices.AppleMobileDeviceLauncher'
    $v = (Get-ItemProperty -Path $k -Name State -ErrorAction SilentlyContinue).State
    if ($v -eq 0 -or $v -eq 1) {
        Set-ItemProperty -Path $k -Name State -Value 2 -Type DWord
        Set-ItemProperty -Path $k -Name UserEnabledStartupOnce -Value 1 -Type DWord
        Log 'автозапуск службы «Устройств Apple» включён'
    }
}

try {
    if ($Mode -eq 'driver') {
        # служба iTunes (если есть) — запускать вместе с Windows
        $svc = Get-Service -Name 'Apple Mobile Device Service' -ErrorAction SilentlyContinue
        if ($svc) {
            Set-Service -Name $svc.Name -StartupType Automatic
            if ($svc.Status -ne 'Running') { Start-Service -Name $svc.Name -ErrorAction SilentlyContinue }
            Log "служба iTunes: автозапуск, состояние $((Get-Service -Name $svc.Name).Status)"
        }
        $have = Get-WindowsDriver -Online -ErrorAction Stop |
            Where-Object { $_.ProviderName -like 'Apple*' -and $_.ClassName -eq 'USBDevice' }
        if ($have) { Log "уже есть: $($have.OriginalFileName -join ', ') $($have.Version -join ', ')"; exit 0 }
        $inf = Join-Path $PSScriptRoot 'driver\AppleUsb.inf'
        if (-not (Test-Path $inf)) { Log 'драйвер не вложен в установщик — пропуск'; exit 0 }
        $out = & pnputil.exe /add-driver $inf /install 2>&1 | Out-String
        Log "pnputil exit $LASTEXITCODE`n$out"
        exit 0
    }

    if (Get-AppxPackage -Name 'AppleInc.AppleDevices' -ErrorAction SilentlyContinue) { Log 'Устройства Apple уже установлены'; Enable-AppleAutostart; exit 0 }
    if (Get-Service -Name 'Apple Mobile Device Service' -ErrorAction SilentlyContinue) { Log 'есть служба iTunes'; exit 0 }
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    $build = [Environment]::OSVersion.Version.Build
    if ($build -lt 19045) {
        # «Устройства Apple» требуют Windows 10 22H2 (19045+); раньше службу даёт iTunes
        Log "Windows build $build < 19045 — ставлю iTunes"
        if ($winget) {
            $out = & winget.exe install --id Apple.iTunes -e --source winget --accept-package-agreements --accept-source-agreements --silent 2>&1 | Out-String
            Log "winget iTunes exit $LASTEXITCODE`n$out"
            if (Get-Service -Name 'Apple Mobile Device Service' -ErrorAction SilentlyContinue) { exit 0 }
        }
        Log 'открываю загрузку iTunes с apple.com'
        Start-Process 'https://www.apple.com/itunes/download/win64'
        exit 0
    }
    if ($winget) {
        $out = & winget.exe install --id 9NP83LWLPZ9K --source msstore --accept-package-agreements --accept-source-agreements --silent 2>&1 | Out-String
        Log "winget exit $LASTEXITCODE`n$out"
        if (Get-AppxPackage -Name 'AppleInc.AppleDevices' -ErrorAction SilentlyContinue) { Enable-AppleAutostart; exit 0 }
    }
    Log 'открываю страницу в Microsoft Store'
    Start-Process 'ms-windows-store://pdp/?ProductId=9NP83LWLPZ9K'
} catch {
    Log "ошибка: $($_.Exception.Message)"
}
exit 0
