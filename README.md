# iPhotoDrop

Windows-приложение для быстрого просмотра и копирования фото и видео с iPhone по USB — без долгой индексации и поиска по папкам, как в Проводнике.

![значок](assets/icon.png)

- Работает напрямую со службами Apple (usbmuxd + AFC через [pymobiledevice3](https://github.com/doronz88/pymobiledevice3)), как iMazing и CopyTrans: список ~9000 файлов за 3 с (из кэша — 0,1 с), копирование ~30–35 МБ/с.
- Сетка миниатюр (берутся готовые с iPhone), месяцы с числом фото и видео, фильтр «Все / Фото / Видео», просмотр.
- Выбор галочками, «Только новые», экспорт по папкам месяцев с журналом уже скопированного.
- Перетаскивание в окно Проводника и Ctrl+C → Ctrl+V в любую папку.
- Поворот на 90° влево/вправо (Ctrl+Shift+R / Ctrl+R) перед переносом — без пересжатия: меняется только отметка ориентации (JPEG/DNG — EXIF, HEIC — irot, MOV/MP4 — матрица дорожки; PNG поворачивается без потерь). Файл на iPhone не меняется.
- Следит, чтобы служба «Устройств Apple» стартовала вместе с Windows (включает её автозагрузку, если её выключили); окно «Устройств Apple» не открывает.
- Карточка устройства: модель («iPhone 16 Pro Max») и силуэт передней панели.

## Требования

- Windows 10 1809+ или Windows 11, x64.
- «Устройства Apple» из Microsoft Store (Windows 10 22H2+ / 11) или iTunes на более старых Windows 10 — дают службу связи с iPhone. Установщик ставит их сам.
- USB-драйвер Apple. Обычно приходит через Windows Update; если нет — Microsoft Update Catalog, пакет «Apple USB» **538.0.0.0 для x64** (552.0.0.0 — только ARM64).

## Запуск из исходников

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.\run.cmd
```

## Сборка установщика

Нужен [Inno Setup 6](https://jrsoftware.org/isinfo.php).

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

Результат — `dist-installer\iPhotoDrop-Setup-1.0.0.exe`. Чтобы вложить драйвер Apple в установщик, распакуйте пакет из каталога (`AppleUsb.inf`, `appleusb.cat`, `*.sys`, `*.dll`) в `installer\driver\` — драйвер проприетарный, поэтому в репозитории его нет. Без него установщик собирается и полагается на Windows Update.

## Структура

- `app/main.py` — окно (PySide6), `app/device.py` — iPhone через AFC, `app/library.py` — логика без интерфейса, `app/rotate.py` — поворот без пересжатия.
- `tests/` — `test_library.py` и `test_rotate.py` без устройства; остальные — на подключённом iPhone (в т.ч. сквозные проверки перетаскивания и Ctrl+V настоящей мышью/клавиатурой).
- `installer/` — сценарий Inno Setup и установка зависимостей.
- `tools/make_icon.py` — генерация значка.
- `legacy-wpd/` — первая версия на PowerShell через WPD (медленнее, без зависимостей).

Подробности решений — в [PROJECT_STATE.md](PROJECT_STATE.md).
