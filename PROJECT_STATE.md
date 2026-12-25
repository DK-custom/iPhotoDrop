# iPhotoDrop — состояние проекта

Windows-приложение для просмотра и копирования фото/видео с iPhone по USB через службы Apple (AFC), в стиле iMazing.

## Сейчас (2026-12-25)
- Выпущена 1.3.1: https://github.com/DK-custom/iPhotoDrop/releases/tag/v1.3.1, main отправлен. Начатых задач нет.
- Не проверено: обновление целиком на установленной программе (1.3.0 → 1.3.1) и отказ в окне UAC; поворот на внешнем диске exFAT; ползунок во время копирования с iPhone; установка на чистом ПК без драйвера и «Устройств Apple».

## Структура
- `app/main.py` — окно (PySide6): сетка миниатюр, месяцы, просмотр, галочки, экспорт, перетаскивание в Проводник, сторож зависаний (`%LOCALAPPDATA%\iPhoneImport\hang.log`), `--selftest <файл>`.
- `app/device.py` — iPhone через pymobiledevice3 (async, отдельный поток); кэш stat в `%LOCALAPPDATA%\iPhoneImport\stat-<udid>.json`.
- `app/library.py` — чистая логика (Asset, журнал `.iphone-import.txt`, путь назначения). Тест: `tests/test_library.py`.
- `tests/device_smoke.py`, `tests/gui_smoke.py`, `tests/stress.py` — проверки на подключённом iPhone.
- `tools/make_icon.py final assets` — значок (`assets/icon.ico`).
- `legacy-wpd/` — старая версия на PowerShell через WPD (без зависимостей, медленнее).
- Запуск из исходников: `run.cmd` (нужен `.venv`: pymobiledevice3 PySide6-Essentials pillow pillow-heif pywin32 pyinstaller).

## Решения
- AFC вместо WPD: список 9340 файлов 2.9 с (кэш 0.1 с), копирование ~30–35 МБ/с. Миниатюры: `/PhotoData/Thumbnails/V2/DCIM/<папка>/<файл>/5005.JPG` (у RAW+JPEG — под именем JPG-пары).
- Декодирование картинок в фоне — только Pillow; Qt-объекты изображений только в GUI-потоке (иначе deadlock с GIL).
- Перетаскивание: в Проводник уходит файл-метка `.iphonedrop`, по нему ищется папка (окна Проводника через COM + рабочий стол), затем обычный экспорт туда без папок по месяцам. Журнал: `%LOCALAPPDATA%\iPhoneImport\drag.log`. Qt-ловушки: setDragEnabled(True) после setMovement(Static) и ItemIsDragEnabled в flags(). Сквозной тест мышью: `tests/drag_e2e.py <папка>` (проверено 2026-12-07).
- Название iPhotoDrop, значок: смартфон с фото в белой рамке на тёмном фоне, синяя стрелка (без логотипа Apple — товарный знак).

## Зависимости на ПК пользователя
- Apple Devices (Microsoft Store, `winget install 9NP83LWLPZ9K -s msstore`) — служба usbmuxd.
- USB-драйвер Apple x64 538.0.0.0 из Microsoft Update Catalog (update 0bc332b5-0655-4d9f-94a2-c338e31ea4b7, `%AAPL%=Apple, NTamd64`); на этом ПК политика ExcludeWUDriversInQualityUpdate=1 блокирует его автоустановку. Пакет 552.0.0.0 — только ARM64.

## Поддержка Windows
- Windows 10 1809+ и 11, x64 (MinVersion=10.0.17763 — минимум Qt 6). Win7/8.1 невозможны: Python 3.12/pymobiledevice3 (≥3.9) их не поддерживают.
- «Устройства Apple» требуют 19045+ (22H2); на более старых Windows 10 setup-deps ставит iTunes (winget Apple.iTunes, иначе apple.com). Ветка не проверена.

## Сборка
- `powershell -File build.ps1` → `dist-installer\iPhotoDrop-Setup-1.3.1.exe` (~51 МБ; exe-папка 183 МБ). Inno Setup 6 — `%LOCALAPPDATA%\Programs\Inno Setup 6`.
- Установщик (`installer\iPhotoDrop.iss`): приложение в Program Files, ярлыки, `setup-deps.ps1 -Mode driver` (админ; пропуск, если драйвер Apple USBDevice уже есть; если драйвер не вложен — качает CAB 538.0.0.0 с catalog.s.download.windowsupdate.com, проверяет SHA256 8AE3B300…, expand + pnputil; файлы совпадают с вложенными байт в байт, загрузка проверена 2026-12-25) и `-Mode appledevices` (от пользователя; winget msstore, иначе страница Store). Лог: `%TEMP%\iPhotoDrop-setup.log`. setup-deps.ps1 хранить в UTF-8 с BOM (PS 5.1).
- Проверено 2026-12-07: тихая установка, ярлык, `iPhotoDrop.exe --selftest` из Program Files читает iPhone.
- Не проверено: ветки «драйвера нет» и «Apple Devices нет» (на этом ПК всё уже стоит) — проверить на чистой машине.

## Ctrl+C / Ctrl+V
- Ctrl+C (и меню правой кнопки) кладёт в буфер файл-метку (CF_HDROP + Preferred DropEffect=COPY); таймер 0,7 с до 10 мин ищет, куда её вставили, и экспортирует туда. Повторная вставка в другую папку тоже работает.
- Ловушка: Windows присылает dataChanged о нашей же записи с задержкой — сравнивать содержимое буфера с меткой, а не флагом.
- Сквозной тест: `tests/clip_e2e.py <папка>` (настоящий Ctrl+V в Проводнике; проверено 2026-12-07).

## Интерфейс
- Месяцы: MonthDelegate рисует числа фото/видео колонками справа; список пересчитывается под фильтр, пустые месяцы/годы скрыты.
- Плитки подгоняются под ширину (ползунок = желаемый размер), минимальная ширина окна считается Qt по панелям.
- Карточка устройства: `library.model_info(ProductType)` → название из таблицы pymobiledevice3 (`irecv_devices`) и вид панели (home/notch/island/pad); силуэт рисует `phone_pixmap`. Обновлять pymobiledevice3 — появятся новые модели.
- Обычный клик по уже выбранной плитке снимает с неё выбор, остальные остаются (CheckClicks, после отпускания — не мешает перетаскиванию).
- Папки iPhone в Проводнике (Internal Storage509_a) не вычисляются: не совпадают ни с датой съёмки из Photos.sqlite, ни с датой AFC; часть файлов там переименована (IMG_5958.JPG → AILI8302.JPG). Поиск через WPD (IShellFolder) на всей памяти > 60 с — функцию «показать на iPhone в Проводнике» отклонили. Под просмотром — только дата и размер.
- Одна копия: QLocalServer "iPhotoDrop-<USERNAME>"; вторая шлёт show (AllowSetForegroundWindow) и выходит, первая разворачивается и выходит вперёд (проверено 2026-12-07).
- GitHub: https://github.com/DK-custom/iPhotoDrop (публичный; драйвер Apple в .gitignore, коммиты от DK-custom noreply).

## Поворот, служба Apple, временные файлы (2026-12-12)
- `app/rotate.py`: поворот копии без пересжатия; тест `tests/test_rotate.py` (входит в build.ps1). Проверено на HEIC/JPEG/PNG/MOV с iPhone: у HEIC с iPhone уже есть irot (меняется угол на месте, EXIF внутри синхронизируется), у MOV портрет = матрица (0,1,-1,0). Поворот хранится в памяти (`MainWindow.rot`), применяется в `_export` после копирования.
- Служба «Устройств Apple» — не служба Windows, а startup task AppleMobileDeviceLauncher.exe (стартует при входе в Windows). Состояние: HKCU\Software\Classes\Local Settings\...\AppModel\SystemAppData\AppleInc.AppleDevices_nzyj5cx40ttqa\AppleInc.AppleDevices.AppleMobileDeviceLauncher, State 0/1 — выключена, 2 — включена. iPhotoDrop (`ensure_apple_autostart`) и setup-deps включают её. Окно «Устройств Apple» не открываем (просьба пользователя); если служба не запущена — сообщение «войдите в Windows снова». Проверено: exe из WindowsApps напрямую — Access denied; алиас AMPDevicesAgent службу не поднимает; открытие приложения поднимает за 3–7 с. После принудительного убийства службы уже подключённый iPhone не виден до переподключения кабеля.
- iTunes: setup-deps (-Mode driver) ставит службе Apple Mobile Device Service автозапуск.
- Метка Ctrl+C/V удаляется сразу после копирования, буфер очищается (повторная вставка в другую папку — снова Ctrl+C). Метки удаляются с повторами (remove_soon); копии кнопки «Открыть» удаляются при закрытии и при запуске (cleanup_temp).

## Поворот файлов на диске через Проводник (2026-12-25)
- Меню правой кнопки: ключи HKLM `SystemFileAssociations\.<ext>\shell\iPhotoDrop.1Right|2Left` в секции [Registry] установщика → `iPhotoDrop.exe --rotate 1|3 "%1"` → `rotate.explorer_main` (выполняется до загрузки Qt). Список расширений в .iss держать равным ROTATABLE.
- Проводник запускает процесс на каждый файл; очередь — именованный мьютекс, окно ошибки одно, остальное в `%LOCALAPPDATA%\iPhoneImport\rotate.log`.
- Здесь файл может быть единственной копией: запись через `.rot` + fsync + замена, в MOV пишутся только 36 байт матрицы, EXIF без тега ориентации дополняется без пересжатия. Даты сохраняются, изменение +2 с (обновление миниатюры).
- В Windows 11 пункт — в «Показать дополнительные параметры»: в короткое меню пускают только подписанный пакет с IExplorerCommand, не делали.
- Проверено на собранном exe настоящим вызовом пункта (временные ключи HKCU): MP4, PNG, 21 JPEG разом. Не проверено: внешний диск exFAT. Установка 1.2.0 и меню работают у пользователя.
- 1.2.1: занятый файл (PermissionError) — повторы до 3 с в `rotate_file`; даты восстанавливаются вне повторов, чтобы не повернуть дважды.

## Кадры видео и обновление (1.3.0, 2026-12-25)
- `app/frames.py`: PyAV поверх «файла по требованию» (блоки 512 КБ, `Device.read_range`, отдельное соединение AFC). До движения ползунка ничего не читается; один поток, устаревшие запросы пропускаются; берётся опорный кадр. Проверено на iPhone 2026-12-25 (`tests/seek_device.py`, 9 видео 0,6 МБ–1,4 ГБ): первый кадр 0,1–0,7 с, прочитано до 13 МБ, паузы окна до 17 мс.
- `app/update.py`: VERSION — единственный номер версии (build.ps1 передаёт его в ISCC). Релиз на GitHub: тег `vX.Y.Z`, файл `iPhotoDrop-Setup-X.Y.Z.exe`; SHA-256 берётся из поля digest API, без него обновление не предлагается. Проверка только в собранном exe.
- Приложение само не закрывается: это делает установщик (`/SILENT /CLOSEAPPLICATIONS /FORCECLOSEAPPLICATIONS /UPDATE=1`) после разрешения Windows, затем открывает новую версию; setup-deps при /UPDATE=1 пропускается. Загрузчик Inno — asInvoker, права просит сам; запускать его через runas нельзя: новая версия открылась бы с правами администратора и перетаскивание в Проводник сломалось бы.
- Проверено на тестовой копии установщика без прав админа: старое окно закрыто, файлы заменены, новое открыто. С настоящим релизом v1.3.1 проверены поиск, загрузка и SHA-256.

## Выделение (1.3.1)
- Клики с Ctrl/Shift и по кружку обрабатывает `CheckClicks` (Qt их не видит до отпускания кнопки), Shift+стрелки — `GridView.keyPressEvent`; точка отсчёта общая — `GridView.anchor`. Причина: Qt при сдвиге мыши на 10+ px во время Shift/Ctrl+клика сбрасывал выбор. Из-за этого перетаскивание с зажатым Ctrl/Shift не начинается — тащить без клавиш.
- Тест без iPhone: `tests/select_e2e.py`.

## Выпуск
- Поднять VERSION в `app/update.py` → `build.ps1` → коммит → `gh release create vX.Y.Z dist-installer/github/iPhotoDrop-Setup-X.Y.Z.exe`. На GitHub — только файл из `dist-installer\github` (без проприетарного драйвера Apple); в `dist-installer` лежит полный, для себя.
