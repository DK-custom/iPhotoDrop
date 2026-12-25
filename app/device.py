"""Доступ к iPhone через службы Apple (usbmuxd + AFC). Всё асинхронное живёт в отдельном потоке."""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import threading
from collections import deque
from datetime import datetime

from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.afc import AfcService

from library import Asset, is_media

CACHE_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "iPhoneImport")
STAT_WORKERS = 4
CHUNK = 4 << 20


class Cancelled(Exception):
    pass


async def _aw(x):
    return await x if inspect.isawaitable(x) else x


def friendly_error(e: BaseException) -> str:
    name = type(e).__name__
    text = {
        "NoDeviceConnectedError": "iPhone не подключён. Подключите кабелем и разблокируйте.",
        "DeviceNotFoundError": "iPhone не подключён. Подключите кабелем и разблокируйте.",
        "PairingDialogResponsePendingError": "Разблокируйте iPhone и нажмите «Доверять».",
        "UserDeniedPairingError": "На iPhone нажали «Не доверять». Переподключите кабель и нажмите «Доверять».",
        "PasswordRequiredError": "Разблокируйте iPhone.",
        "NotPairedError": "Разблокируйте iPhone и нажмите «Доверять».",
        "ConnectionFailedToUsbmuxdError": "Не запущена служба Apple. Установите или откройте приложение «Устройства Apple».",
        "ConnectionRefusedError": "Не запущена служба Apple. Установите или откройте приложение «Устройства Apple».",
    }.get(name)
    return text or f"{name}: {e}"



APPLE_DEVICES = "AppleInc.AppleDevices_nzyj5cx40ttqa"


def usbmuxd_up() -> bool:
    """Отвечает ли служба связи с iPhone (Apple Devices / iTunes) на 127.0.0.1:27015."""
    import socket
    try:
        with socket.create_connection(("127.0.0.1", 27015), timeout=0.3):
            return True
    except OSError:
        return False


STARTUP_KEY = (r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel"
               rf"\SystemAppData\{APPLE_DEVICES}\AppleInc.AppleDevices.AppleMobileDeviceLauncher")


def ensure_apple_autostart() -> bool:
    """Служба «Устройств Apple» — их программа автозагрузки (не служба Windows): стартует при входе в систему.
    Если её отключили в «Автозагрузке», включаем снова (State: 0/1 — выключена, 2 — включена).
    Возвращает True, если пришлось включать — тогда служба заработает после следующего входа в Windows."""
    import winreg
    aliases = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps")
    if not os.path.exists(os.path.join(aliases, "AppleDevices.exe")):
        return False
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, STARTUP_KEY, 0,
                                winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
            try:
                state = winreg.QueryValueEx(k, "State")[0]
            except FileNotFoundError:
                return False                              # ещё не регистрировалась — включена по умолчанию
            if state in (0, 1):
                winreg.SetValueEx(k, "State", 0, winreg.REG_DWORD, 2)
                winreg.SetValueEx(k, "UserEnabledStartupOnce", 0, winreg.REG_DWORD, 1)
                return True
    except OSError:
        pass
    return False

class Device:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.lockdown = None
        self.info: dict = {}
        self.afc = None          # список, миниатюры, просмотр
        self.afc_x = None        # экспорт (отдельное соединение, чтобы превью не ждали копирования)
        self.afc_v = None        # кадры видео (открывается при первом движении ползунка)
        self._locks: dict = {}
        self._thumb_q: deque = deque()
        self._thumb_task = None

    # --- запуск корутин из GUI-потока ---
    def submit(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    def _lock(self, afc):
        return self._locks.setdefault(id(afc), asyncio.Lock())

    async def _new_afc(self):
        afc = AfcService(self.lockdown)
        if hasattr(afc, "connect"):
            await _aw(afc.connect())
        return afc

    async def connect(self) -> dict:
        await self.disconnect()
        self.lockdown = await _aw(create_using_usbmux(autopair=True))
        info = self.lockdown.short_info
        info = await _aw(info() if callable(info) else info)
        self.info = {"name": info.get("DeviceName", "iPhone"), "ios": info.get("ProductVersion", ""),
                     "model": info.get("ProductType", ""), "udid": self.lockdown.udid}
        self.afc = await self._new_afc()
        self.afc_x = await self._new_afc()
        return self.info

    async def disconnect(self):
        for afc in (self.afc, self.afc_x, self.afc_v):
            if afc is not None:
                try:
                    await _aw(afc.close())
                except Exception:
                    pass
        self.afc = self.afc_x = self.afc_v = self.lockdown = None
        self._locks.clear()
        self._thumb_q.clear()

    # --- список файлов ---
    def _cache_file(self):
        return os.path.join(CACHE_DIR, f"stat-{self.info.get('udid', 'x')}.json")

    async def list_assets(self, progress=None) -> list[Asset]:
        afc = self.afc
        async with self._lock(afc):
            folders = sorted(f for f in await afc.listdir("/DCIM") if not f.startswith("."))
            paths = []
            for folder in folders:
                for name in await afc.listdir(f"/DCIM/{folder}"):
                    if is_media(name):
                        paths.append((folder, name))
        try:
            with open(self._cache_file(), encoding="utf-8") as f:
                cache = json.load(f)
        except (OSError, ValueError):
            cache = {}

        todo = [p for p in paths if f"{p[0]}/{p[1]}" not in cache]
        done = [0]

        async def worker(items):
            w = await self._new_afc()
            try:
                for folder, name in items:
                    st = await w.stat(f"/DCIM/{folder}/{name}")
                    t = st.get("st_birthtime") or st.get("st_mtime")
                    cache[f"{folder}/{name}"] = [int(st["st_size"]), t.timestamp() if t else 0]
                    done[0] += 1
                    if progress and done[0] % 200 == 0:
                        progress(done[0], len(todo))
            finally:
                await _aw(w.close())

        if todo:
            n = min(STAT_WORKERS, len(todo))
            await asyncio.gather(*(worker(todo[i::n]) for i in range(n)))
            os.makedirs(CACHE_DIR, exist_ok=True)
            keep = {f"{f}/{n}": cache[f"{f}/{n}"] for f, n in paths}
            with open(self._cache_file(), "w", encoding="utf-8") as f:
                json.dump(keep, f)

        assets = []
        for folder, name in paths:
            size, ts = cache[f"{folder}/{name}"]
            assets.append(Asset(folder, name, size, datetime.fromtimestamp(ts) if ts else datetime(1970, 1, 1)))
        assets.sort(key=lambda a: (a.date, a.name), reverse=True)
        return assets

    # --- чтение ---
    async def read(self, path: str) -> bytes:
        async with self._lock(self.afc):
            return await self.afc.get_file_contents(path)

    async def read_range(self, path: str, offset: int, size: int) -> bytes:
        """Кусок файла — отдельным соединением, чтобы не задерживать миниатюры и копирование."""
        if self.afc_v is None:
            self.afc_v = await self._new_afc()
        afc = self.afc_v
        h = await afc.fopen(path)
        try:
            return await afc.pread(h, size, offset)
        finally:
            await afc.fclose(h)

    def request_thumb(self, asset: Asset, callback):
        """Миниатюры грузятся по одной, последние запрошенные — первыми (то, что сейчас на экране)."""
        self._thumb_q.append((asset, callback))
        while len(self._thumb_q) > 400:
            self._thumb_q.popleft()
        if self._thumb_task is None or self._thumb_task.done():
            self._thumb_task = self.loop.create_task(self._thumb_worker())

    def request_thumb_threadsafe(self, asset, callback):
        self.loop.call_soon_threadsafe(self.request_thumb, asset, callback)

    async def _thumb_worker(self):
        while self._thumb_q and self.afc is not None:
            asset, callback = self._thumb_q.pop()
            data = None
            stem = asset.thumb_path.rsplit("/", 2)[0] + "/" + os.path.splitext(asset.name)[0]
            # своя миниатюра; у RAW+JPEG она лежит под именем JPG/HEIC-пары
            for p in (asset.thumb_path, f"{stem}.JPG/5005.JPG", f"{stem}.HEIC/5005.JPG"):
                try:
                    data = await self.read(p)
                    break
                except Exception:
                    pass
            if data is None and asset.ext in (".jpg", ".jpeg", ".png", ".heic", ".heif") and asset.size < 30 << 20:
                try:
                    data = await self.read(asset.path)   # нет готовой миниатюры — берём оригинал
                except Exception:
                    pass
            callback(asset, data)

    # --- копирование ---
    async def copy_file(self, asset: Asset, dst: str, on_bytes, cancelled) -> None:
        afc = self.afc_x
        tmp = dst + ".part"
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        async with self._lock(afc):
            h = await afc.fopen(asset.path)
            try:
                with open(tmp, "wb") as f:
                    while True:
                        if cancelled():
                            raise Cancelled()
                        chunk = await afc.fread(h, CHUNK)
                        if not chunk:
                            break
                        f.write(chunk)
                        on_bytes(len(chunk))
                        if f.tell() >= asset.size:
                            break
            except BaseException:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise
            finally:
                await afc.fclose(h)
        got = os.path.getsize(tmp)
        if got != asset.size:
            os.remove(tmp)
            raise IOError(f"{asset.name}: получено {got} байт из {asset.size}")
        os.replace(tmp, dst)
        ts = asset.date.timestamp()
        if ts > 0:
            os.utime(dst, (ts, ts))
