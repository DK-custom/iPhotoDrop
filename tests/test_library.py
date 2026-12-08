import os
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from library import Asset, Manifest, is_media, month_label, target_path  # noqa: E402


def write(path, size):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x" * size)


def main():
    assert is_media("IMG_1.HEIC") and is_media("IMG_2.mov") and is_media("IMG_E3.JPG")
    assert not is_media("IMG_1.AAE") and not is_media("._IMG_1.JPG") and not is_media(".MISC")

    a = Asset("117APPLE", "IMG_7970.JPG", 10, datetime(2026, 12, 7, 10, 0))
    assert a.path == "/DCIM/117APPLE/IMG_7970.JPG"
    assert a.thumb_path == "/PhotoData/Thumbnails/V2/DCIM/117APPLE/IMG_7970.JPG/5005.JPG"
    assert a.key == "117APPLE/IMG_7970.JPG|10" and a.month == "2026-12" and not a.is_video
    assert Asset("1", "x.MOV", 1, datetime(1970, 1, 1)).month == "без даты"
    assert Asset("1", "x.MOV", 1, datetime(2020, 1, 1)).is_video
    assert month_label("2026-12") == "Декабрь 2026" and month_label("без даты") == "без даты"

    with tempfile.TemporaryDirectory() as dest:
        p, exists = target_path(dest, a)
        assert p == os.path.join(dest, "2026-12", "IMG_7970.JPG") and not exists
        write(p, 10)                                   # такой же уже лежит
        assert target_path(dest, a) == (p, True)
        b = Asset("118APPLE", "IMG_7970.JPG", 20, a.date)  # то же имя, другой файл
        p2, exists = target_path(dest, b)
        assert p2.endswith("IMG_7970_1.JPG") and not exists
        write(p2, 20)
        assert target_path(dest, b) == (p2, True)
        c = Asset("119APPLE", "IMG_7970.JPG", 30, a.date)
        assert target_path(dest, c)[0].endswith("IMG_7970_2.JPG")

        flat, exists = target_path(dest, a, by_month=False)
        assert flat == os.path.join(dest, "IMG_7970.JPG") and not exists

        m = Manifest(dest)
        assert a.key not in m
        m.add(a.key)
        assert a.key in Manifest(dest)               # пережил перезагрузку
    from library import model_info
    assert model_info("iPhone17,2") == ("iPhone 16 Pro Max", "island")
    assert model_info("iPhone14,6") == ("iPhone SE 3", "home")
    assert model_info("iPhone10,6") == ("iPhone X", "notch")
    assert model_info("iPhone17,5") == ("iPhone 16e", "notch")
    assert model_info("iPhone18,5") == ("iPhone 17e", "notch")
    assert model_info("iPhone19,3") == ("iPhone 18 Pro Max", "island")
    assert model_info("iPhone99,9")[1] == "island"
    print("ok")


if __name__ == "__main__":
    main()
