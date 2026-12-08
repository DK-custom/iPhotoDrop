"""Чистая логика: описание файла с iPhone, журнал скопированного, путь назначения."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime

PHOTO_EXT = {".jpg", ".jpeg", ".heic", ".heif", ".png", ".gif", ".webp", ".dng", ".tif", ".tiff"}
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".avi", ".3gp", ".hevc"}
MANIFEST = ".iphone-import.txt"
MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
          "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]


def is_media(name: str) -> bool:
    if name.startswith("."):
        return False
    return os.path.splitext(name)[1].lower() in PHOTO_EXT | VIDEO_EXT


@dataclass
class Asset:
    folder: str          # 100APPLE
    name: str            # IMG_0001.HEIC
    size: int
    date: datetime
    done: bool = field(default=False, compare=False)

    @property
    def path(self) -> str:
        return f"/DCIM/{self.folder}/{self.name}"

    @property
    def thumb_path(self) -> str:
        return f"/PhotoData/Thumbnails/V2/DCIM/{self.folder}/{self.name}/5005.JPG"

    @property
    def key(self) -> str:
        return f"{self.folder}/{self.name}|{self.size}"

    @property
    def ext(self) -> str:
        return os.path.splitext(self.name)[1].lower()

    @property
    def is_video(self) -> bool:
        return self.ext in VIDEO_EXT

    @property
    def month(self) -> str:
        return self.date.strftime("%Y-%m") if self.date.year >= 2000 else "без даты"


def month_label(month: str) -> str:
    try:
        y, m = month.split("-")
        return f"{MONTHS[int(m) - 1]} {y}"
    except (ValueError, IndexError):
        return month


class Manifest:
    """Список уже скопированных файлов (ключ папка/имя|размер) в папке назначения."""

    def __init__(self, dest: str):
        self.file = os.path.join(dest, MANIFEST)
        self.keys: set[str] = set()
        if os.path.exists(self.file):
            with open(self.file, encoding="utf-8-sig") as f:
                self.keys = {line.strip() for line in f if line.strip()}

    def __contains__(self, key: str) -> bool:
        return key in self.keys

    def add(self, key: str) -> None:
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        with open(self.file, "a", encoding="utf-8") as f:
            f.write(key + "\n")
        self.keys.add(key)


def target_path(dest: str, asset: Asset, by_month: bool = True) -> tuple[str, bool]:
    """Куда положить файл. Возвращает (путь, уже_есть): уже_есть=True, если там такой же файл."""
    folder = os.path.join(dest, asset.month) if by_month else dest
    base, ext = os.path.splitext(asset.name)
    path = os.path.join(folder, asset.name)
    n = 1
    while os.path.exists(path):
        if os.path.getsize(path) == asset.size:
            return path, True
        path = os.path.join(folder, f"{base}_{n}{ext}")
        n += 1
    return path, False


# передняя панель: home — кнопка «Домой», notch — «чёлка», island — Dynamic Island, pad — iPad
_HOME = {"iPhone8,4", "iPhone12,8", "iPhone14,6"}           # iPhone SE 1–3
_NOTCH = {"iPhone10,3", "iPhone10,6", "iPhone14,7", "iPhone14,8", "iPhone17,5", "iPhone18,5"}  # X, 14, 14 Plus, 16e, 17e


def model_info(product_type: str) -> tuple[str, str]:
    """ProductType (iPhone17,2) → (маркетинговое название, вид передней панели)."""
    name = product_type
    try:
        from pymobiledevice3.irecv_devices import IRECV_DEVICES
        for d in IRECV_DEVICES:
            if d.product_type == product_type:
                name = re.sub(r" \((\d+)\w* gen\w*\)", r" \1", d.display_name)  # SE (3rd generation) → SE 3
                name = name.split(" (")[0]                                      # (US)/(Global)
                break
    except Exception:
        pass
    pt = product_type
    if not pt.startswith("iPhone"):
        return name, "pad" if pt.startswith("iPad") else "home"
    try:
        major = int(pt[6:].split(",")[0])
    except ValueError:
        return name, "island"
    if pt in _NOTCH:
        kind = "notch"
    elif pt in _HOME or major <= 10:
        kind = "home"
    elif major <= 14:
        kind = "notch"
    else:
        kind = "island"
    return name, kind

