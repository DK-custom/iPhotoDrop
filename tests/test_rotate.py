"""Поворот файлов без пересжатия: python tests/test_rotate.py → ok"""
import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
from PIL import Image, ImageChops, ImageOps  # noqa: E402
import pillow_heif  # noqa: E402

import rotate  # noqa: E402

pillow_heif.register_heif_opener()
tmp = tempfile.mkdtemp()


def sample():
    im = Image.new("RGB", (64, 32), (255, 0, 0))
    im.paste((0, 0, 255), (0, 0, 16, 16))       # метка в левом верхнем углу
    return im


def shown(path):
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


def same(a, b, tol=40):
    if a.size != b.size:
        return False
    return max(ImageChops.difference(a, b).getextrema(), key=lambda e: e[1])[1] <= tol


def expect(before, q):
    return before.rotate(-90 * q, expand=True)   # q четвертей по часовой


# 1. таблица ориентаций EXIF согласована с Pillow (все 8 значений × 4 поворота)
for o in range(1, 9):
    for q in range(4):
        p = os.path.join(tmp, f"o{o}q{q}.jpg")
        ex = Image.Exif()
        ex[274] = o
        sample().save(p, quality=100, exif=ex.tobytes())
        before = shown(p)
        data = open(p, "rb").read()
        rotate.rotate_file(p, q)
        if q % 4 == 0:
            assert open(p, "rb").read() == data
        assert Image.open(p).getexif()[274] == rotate.compose(o, q), (o, q)
        assert same(shown(p), expect(before, q)), (o, q)
        assert len(open(p, "rb").read()) == len(data)        # только тег, без пересжатия

# 2. JPEG без EXIF — вставляется сегмент с ориентацией, картинка не пересжимается
p = os.path.join(tmp, "noexif.jpg")
sample().save(p, quality=90)
pix = Image.open(p).tobytes()
before = shown(p)
rotate.rotate_file(p, 1)
assert Image.open(p).getexif()[274] == 6 and Image.open(p).tobytes() == pix
assert same(shown(p), expect(before, 1))

# 2б. EXIF есть, но без ориентации — тег добавляется, остальное EXIF и пиксели на месте
p = os.path.join(tmp, "noori.jpg")
ex = Image.Exif()
ex[271], ex[306] = "Apple", "2026:01:02 03:04:05"
ex.get_ifd(0x8769)[36867] = "2026:01:02 03:04:05"
sample().save(p, quality=90, exif=ex.tobytes())
pix, before = Image.open(p).tobytes(), shown(p)
rotate.rotate_file(p, 1)
ex = Image.open(p).getexif()
assert (ex[271], ex[306], ex[274]) == ("Apple", "2026:01:02 03:04:05", 6), dict(ex)
assert ex.get_ifd(0x8769)[36867] == "2026:01:02 03:04:05"
assert Image.open(p).tobytes() == pix and same(shown(p), expect(before, 1))

# 2в. даты файла сохраняются (изменение +2 с — для миниатюр), черновик не остаётся, при ошибке файл цел
os.utime(p, (1_600_000_000, 1_600_000_000))
born = os.stat(p).st_birthtime
rotate.rotate_file(p, 1)
assert os.stat(p).st_mtime == 1_600_000_002 and abs(os.stat(p).st_birthtime - born) < 0.001
bad = os.path.join(tmp, "bad.jpg")
open(bad, "wb").write(b"not a jpeg")
try:
    rotate.rotate_file(bad, 1)
    raise SystemExit("ожидалась ошибка")
except rotate.Unsupported:
    pass
assert open(bad, "rb").read() == b"not a jpeg"
assert not [f for f in os.listdir(tmp) if f.endswith(".rot")]

# 3. PNG — поворот пикселей (PNG без потерь)
p = os.path.join(tmp, "a.png")
sample().save(p)
rotate.rotate_file(p, 3)
assert Image.open(p).convert("RGB").tobytes() == expect(sample(), 3).tobytes()

# 4. HEIC с irot и без него; размер mdat не меняется
for exif_o in (None, 6, 3):
    for q in (1, 2, 3):
        p = os.path.join(tmp, f"h{exif_o}{q}.heic")
        kw = {}
        if exif_o:
            ex = Image.Exif()
            ex[274] = exif_o
            kw["exif"] = ex.tobytes()
        sample().save(p, quality=95, **kw)
        before = Image.open(p).convert("RGB")
        rotate.rotate_file(p, q)
        assert same(Image.open(p).convert("RGB"), expect(before, q)), (exif_o, q)
        rotate.rotate_file(p, 4 - q)                           # обратно
        assert same(Image.open(p).convert("RGB"), before), (exif_o, q)

# 5. TIFF/DNG — тег ориентации в IFD0
p = os.path.join(tmp, "a.dng")
sample().save(p, format="TIFF", tiffinfo={274: 1})
rotate.rotate_file(p, 1)
assert Image.open(p).getexif()[274] == 6


# 6. MOV/MP4 — матрица в tkhd видеодорожки
def atom(t, body):
    return struct.pack(">I4s", 8 + len(body), t) + body


def tkhd(w, h, matrix=(0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)):
    return atom(b"tkhd", b"\0\0\0\x07" + b"\0" * 20 + b"\0" * 16 + struct.pack(">9i", *matrix)
                + struct.pack(">II", w << 16, h << 16))


def matrix_of(path):
    b = open(path, "rb").read()
    i = b.rindex(b"tkhd") - 4                      # видеодорожка — последняя
    m = struct.unpack(">9i", b[i + 8 + 4 + 20 + 16:i + 8 + 4 + 20 + 16 + 36])
    return m[0] >> 16, m[1] >> 16, m[3] >> 16, m[4] >> 16, m[6] >> 16, m[7] >> 16


p = os.path.join(tmp, "a.mov")
audio = atom(b"trak", tkhd(0, 0))
with open(p, "wb") as f:
    f.write(atom(b"ftyp", b"qt  \0\0\0\0") + atom(b"mdat", b"x" * 100)
            + atom(b"moov", atom(b"mvhd", b"\0" * 100) + audio + atom(b"trak", tkhd(1920, 1080))))
rotate.rotate_file(p, 1)
assert matrix_of(p)[:4] == (0, 1, -1, 0) and matrix_of(p)[4:] == (1080, 0), matrix_of(p)   # 90° по часовой
rotate.rotate_file(p, 1)
assert matrix_of(p) == (-1, 0, 0, -1, 1920, 1080), matrix_of(p)
rotate.rotate_file(p, 2)
assert matrix_of(p) == (1, 0, 0, 1, 0, 0)
assert open(p, "rb").read().count(b"x" * 100) == 1

# 6б. файл ненадолго занят другой программой — ждём и поворачиваем ровно один раз
if sys.platform == "win32":
    import ctypes
    import threading
    k = ctypes.WinDLL("kernel32")
    k.CreateFileW.restype = ctypes.c_void_p
    for name in ("a.mov", "noori.jpg"):
        p = os.path.join(tmp, name)
        def state():
            return matrix_of(p)[:4] if name == "a.mov" else Image.open(p).getexif()[274]
        was = state()
        h = k.CreateFileW(p, 0x80000000, 1, None, 3, 0, None)     # читает и не даёт писать
        threading.Timer(1, lambda: k.CloseHandle(ctypes.c_void_p(h))).start()
        rotate.rotate_file(p, 1)
        assert state() == ((0, 1, -1, 0) if name == "a.mov" else rotate.compose(was, 1)), (name, was, state())

# 7. что умеем поворачивать
assert rotate.can_rotate("IMG_1.HEIC") and rotate.can_rotate("a.mov") and not rotate.can_rotate("a.gif")
print("ok")
