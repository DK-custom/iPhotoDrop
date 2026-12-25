"""Обновление из приложения: последний релиз GitHub → вопрос → загрузка с проверкой SHA-256 → тихая установка."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import urllib.request

VERSION = "1.3.1"           # единственное место с номером версии; build.ps1 передаёт его установщику
REPO = "DK-custom/iPhotoDrop"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET_URL = f"https://github.com/{REPO}/releases/download/"
FOLDER = os.path.join(tempfile.gettempdir(), "iPhoneImport", "update")


def parse_version(s: str) -> tuple[int, ...]:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", s.strip())
    return tuple(map(int, m.groups())) if m else ()


def find_update(release: dict, current: str = VERSION) -> dict | None:
    """Описание новой версии или None. Установщик без контрольной суммы или с чужого адреса не берём."""
    ver = parse_version(release.get("tag_name") or "")
    if not ver or ver <= parse_version(current) or release.get("draft") or release.get("prerelease"):
        return None
    v = ".".join(map(str, ver))
    for a in release.get("assets") or []:
        digest = a.get("digest") or ""
        url = a.get("browser_download_url") or ""
        if (a.get("name") == f"iPhotoDrop-Setup-{v}.exe" and url.startswith(ASSET_URL)
                and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
            return {"version": v, "name": a["name"], "url": url, "size": int(a["size"]), "sha256": digest[7:],
                    "notes": (release.get("body") or "").strip()}
    return None


def _open(url: str):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "iPhotoDrop"}), timeout=15)


def check() -> dict | None:
    with _open(API) as r:
        return find_update(json.loads(r.read(4 << 20)))


def download(upd: dict, on_progress=lambda n: None, cancelled=lambda: False) -> str | None:
    """Путь к проверенному установщику; None — отменили."""
    os.makedirs(FOLDER, exist_ok=True)
    path = os.path.join(FOLDER, upd["name"])
    h, n = hashlib.sha256(), 0
    try:
        with _open(upd["url"]) as r, open(path + ".part", "wb") as f:
            while chunk := r.read(256 << 10):
                if cancelled():
                    return None
                f.write(chunk)
                h.update(chunk)
                n += len(chunk)
                on_progress(n)
        if n != upd["size"] or h.hexdigest() != upd["sha256"]:
            raise IOError("файл загрузился с ошибкой, попробуйте ещё раз")
        os.replace(path + ".part", path)
        return path
    finally:
        if os.path.exists(path + ".part"):
            os.remove(path + ".part")


def clean() -> None:
    for n in (os.listdir(FOLDER) if os.path.isdir(FOLDER) else []):
        try:
            os.remove(os.path.join(FOLDER, n))
        except OSError:
            pass                                          # установщик ещё закрывается — удалим в следующий раз


def attach(win) -> None:
    """Проверить обновление в фоне и, если есть, спросить пользователя. Без сети — молча ничего."""
    from PySide6.QtCore import QObject, Qt, QTimer, Signal
    from PySide6.QtWidgets import QMessageBox, QProgressDialog

    class Updater(QObject):
        found = Signal(dict)
        progress = Signal(int)
        ready = Signal(object, str)                       # путь | None, ошибка

        def __init__(self):
            super().__init__(win)
            self.found.connect(self.ask)
            self.progress.connect(self.on_progress)
            self.ready.connect(self.install)
            threading.Thread(target=self._check, daemon=True).start()

        def _check(self):
            clean()
            try:
                upd = check()
            except Exception:
                return
            if upd:
                self.found.emit(upd)

        def ask(self, upd):
            if win.exporting:                             # не мешать копированию — спросим после него
                QTimer.singleShot(3000, lambda: self.ask(upd))
                return
            box = QMessageBox(QMessageBox.Information, "iPhotoDrop", f"Доступна версия {upd['version']}", parent=win)
            box.setTextFormat(Qt.PlainText)
            box.setInformativeText(f"Сейчас установлена {VERSION}. Загрузка — {upd['size'] / (1 << 20):.0f} МБ, "
                                   "затем приложение перезапустится."
                                   + (f"\n\n{upd['notes'][:600]}" if upd["notes"] else ""))
            yes = box.addButton("Обновить", QMessageBox.AcceptRole)
            box.addButton("Отменить", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is not yes:
                return
            self.dlg = QProgressDialog(f"Загружаю версию {upd['version']}…", "Отменить", 0, upd["size"], win)
            self.dlg.setWindowTitle("iPhotoDrop")
            self.dlg.setWindowModality(Qt.WindowModal)
            self.dlg.setMinimumDuration(0)
            self.dlg.setAutoClose(False)
            self.dlg.setAutoReset(False)
            self.stop = threading.Event()
            self.dlg.canceled.connect(self.stop.set)
            self.dlg.show()
            threading.Thread(target=self._download, args=(upd,), daemon=True).start()

        def on_progress(self, n):
            if not self.stop.is_set():
                self.dlg.setValue(n)

        def _download(self, upd):
            try:
                self.ready.emit(download(upd, self.progress.emit, self.stop.is_set), "")
            except Exception as e:
                self.ready.emit(None, str(e) or type(e).__name__)

        def install(self, path, err):
            cancelled = self.stop.is_set()
            self.dlg.canceled.disconnect()
            self.dlg.close()
            if cancelled:
                return
            if err or not path:
                QMessageBox.warning(win, "iPhotoDrop", f"Не удалось загрузить обновление: {err}")
                return
            try:
                run_installer(path)
            except OSError as e:
                QMessageBox.warning(win, "iPhotoDrop", f"Не удалось запустить установку: {e}")

    win.updater = Updater()


def run_installer(path: str) -> None:
    """Windows спросит разрешение; приложение закроет и снова откроет сам установщик.
    Если пользователь ответит «Нет», ничего не изменится и окно останется открытым."""
    os.startfile(path, "open", "/SILENT /CLOSEAPPLICATIONS /FORCECLOSEAPPLICATIONS /UPDATE=1")


def installed() -> bool:
    return bool(getattr(sys, "frozen", False))
