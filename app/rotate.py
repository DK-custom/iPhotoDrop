"""Поворот скопированного файла на 90° без пересжатия: меняется только отметка ориентации.
JPEG/DNG — тег Orientation (EXIF/TIFF), HEIC — свойство irot, MOV/MP4 — матрица дорожки, PNG — пиксели (без потерь)."""
from __future__ import annotations

import os
import struct
import sys
import time

ROTATABLE = {".jpg", ".jpeg", ".heic", ".heif", ".png", ".dng", ".mov", ".mp4", ".m4v"}

# ориентация EXIF ↔ (зеркало, четверти по часовой)
_MR = {1: (0, 0), 6: (0, 1), 3: (0, 2), 8: (0, 3), 2: (1, 0), 7: (1, 1), 4: (1, 2), 5: (1, 3)}
_ORI = {v: k for k, v in _MR.items()}


class Unsupported(Exception):
    pass


def can_rotate(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in ROTATABLE


def compose(orientation: int, q: int) -> int:
    """Ориентация после поворота ещё на q четвертей по часовой."""
    m, r = _MR.get(orientation, (0, 0))
    return _ORI[(m, (r + q) % 4)]


def rotate_file(path: str, q: int) -> None:
    q %= 4
    if not q:
        return
    ext = os.path.splitext(path)[1].lower()
    fn = {".jpg": _jpeg, ".jpeg": _jpeg, ".png": _png, ".dng": _tiff,
          ".heic": _heic, ".heif": _heic, ".mov": _qt, ".mp4": _qt, ".m4v": _qt}.get(ext)
    if fn is None:
        raise Unsupported(ext)
    st = os.stat(path)
    deadline = time.monotonic() + 3
    try:
        while True:
            try:
                fn(path, q)
                break
            except PermissionError:                       # Проводник или антивирус ненадолго заняли файл — подождать
                if not os.access(path, os.W_OK) or time.monotonic() > deadline:
                    raise
                time.sleep(0.2)
    finally:
        if os.path.exists(path + ".rot"):                 # замена не удалась — оригинал цел, убрать черновик
            os.remove(path + ".rot")
    try:
        _restore_times(path, st)
    except OSError:
        pass                                              # уже повёрнут; ошибка подтолкнула бы повернуть ещё раз


def _save(path: str, data) -> None:
    """Полностью записать рядом и только потом заменить: оригинал не портится при сбое или отключении диска."""
    tmp = path + ".rot"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _restore_times(path: str, st) -> None:
    """Вернуть даты создания и изменения. Дата изменения +2 с, иначе Проводник покажет старую миниатюру из кэша."""
    mtime = st.st_mtime_ns + 2_000_000_000
    os.utime(path, ns=(st.st_atime_ns, mtime))
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    k.SetFileTime.argtypes = [wintypes.HANDLE] + [wintypes.LPVOID] * 3
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.CreateFileW(path, 0x100, 7, None, 3, 0, None)   # FILE_WRITE_ATTRIBUTES, OPEN_EXISTING
    if h == wintypes.HANDLE(-1).value:
        return                                            # дата создания — не повод считать поворот неудачным
    created = ctypes.c_ulonglong(st.st_birthtime_ns // 100 + 116444736000000000)
    k.SetFileTime(h, ctypes.byref(created), None, None)
    k.CloseHandle(h)


def _tiff_orientation(buf, t: int):
    """Смещение значения тега 274 в IFD0 TIFF, начинающегося с t, и порядок байт; None — тега нет."""
    e = "<" if buf[t:t + 2] == b"II" else ">"
    ifd = t + struct.unpack_from(e + "I", buf, t + 4)[0]
    for i in range(struct.unpack_from(e + "H", buf, ifd)[0]):
        entry = ifd + 2 + 12 * i
        if struct.unpack_from(e + "H", buf, entry)[0] == 274:
            return entry + 8, e
    return None


def _patch_tiff(buf, t: int, q: int, only_if: int | None = None) -> bool:
    r = _tiff_orientation(buf, t)
    if not r:
        return False
    off, e = r
    o = struct.unpack_from(e + "H", buf, off)[0]
    if only_if is None or o == only_if:
        struct.pack_into(e + "H", buf, off, compose(o, q))
    return True


def _add_orientation(tiff: bytes, value: int) -> bytes:
    """Копия IFD0 с добавленным тегом 274 дописывается в конец; прочие смещения не меняются."""
    e = "<" if tiff[:2] == b"II" else ">"
    ifd = struct.unpack_from(e + "I", tiff, 4)[0]
    n = struct.unpack_from(e + "H", tiff, ifd)[0]
    end = ifd + 2 + 12 * n
    entries = [tiff[i:i + 12] for i in range(ifd + 2, end, 12)]
    entries.append(struct.pack(e + "HHIHH", 274, 3, 1, value, 0))
    entries.sort(key=lambda x: struct.unpack_from(e + "H", x)[0])
    tiff += b"\0" * (len(tiff) % 2)
    return (tiff[:4] + struct.pack(e + "I", len(tiff)) + tiff[8:]
            + struct.pack(e + "H", n + 1) + b"".join(entries) + tiff[end:end + 4])


# ---------- JPEG ----------
def _jpeg(path, q):
    b = bytearray(open(path, "rb").read())
    if b[:2] != b"\xff\xd8":
        raise Unsupported("не JPEG")
    i, insert_at = 2, 2
    while i + 4 <= len(b) and b[i] == 0xFF:
        mk = b[i + 1]
        if mk == 0xFF:
            i += 1
            continue
        ln = struct.unpack_from(">H", b, i + 2)[0]
        if mk == 0xDA:                                   # начались данные изображения
            break
        if mk == 0xE0:
            insert_at = i + 2 + ln
        if mk == 0xE1 and b[i + 4:i + 10] == b"Exif\0\0":
            if _patch_tiff(b, i + 10, q):
                return _save(path, b)
            # EXIF есть, но без ориентации — добавить тег, не трогая остальное
            tiff = _add_orientation(bytes(b[i + 10:i + 2 + ln]), compose(1, q))
            if len(tiff) + 8 > 0xFFFF:
                raise Unsupported("в EXIF нет места для ориентации")
            b[i + 2:i + 2 + ln] = struct.pack(">H", len(tiff) + 8) + b"Exif\0\0" + tiff
            return _save(path, b)
        i += 2 + ln
    # EXIF нет — вставить минимальный сегмент с одной ориентацией
    tiff = b"MM\0\x2a" + struct.pack(">IHHHIHHI", 8, 1, 274, 3, 1, compose(1, q), 0, 0)
    seg = b"\xff\xe1" + struct.pack(">H", 2 + 6 + len(tiff)) + b"Exif\0\0" + tiff
    b[insert_at:insert_at] = seg
    _save(path, b)


# ---------- PNG ----------
def _png(path, q):
    import io
    from PIL import Image, PngImagePlugin
    with Image.open(path) as im:
        if im.format != "PNG" or getattr(im, "n_frames", 1) > 1:
            raise Unsupported("не PNG или анимированный PNG")
        im.load()
        params = {k: im.info[k] for k in ("icc_profile", "dpi", "exif", "transparency") if k in im.info}
        text = PngImagePlugin.PngInfo()
        for k, v in im.text.items():
            text.add_itxt(k, str(v))
        out = im.rotate(-90 * q, expand=True)
    buf = io.BytesIO()
    out.save(buf, format="PNG", pnginfo=text, **params)
    _save(path, buf.getvalue())


# ---------- TIFF / DNG ----------
def _tiff(path, q):
    with open(path, "r+b") as f:
        h = f.read(8)
        if h[:2] not in (b"II", b"MM"):
            raise Unsupported("не TIFF")
        e = "<" if h[:2] == b"II" else ">"
        ifd = struct.unpack(e + "I", h[4:8])[0]
        f.seek(ifd)
        n = struct.unpack(e + "H", f.read(2))[0]
        entries = f.read(12 * n)
        for i in range(n):
            if struct.unpack_from(e + "H", entries, 12 * i)[0] == 274:
                o = struct.unpack_from(e + "H", entries, 12 * i + 8)[0]
                f.seek(ifd + 2 + 12 * i + 8)
                f.write(struct.pack(e + "H", compose(o, q)))
                return
    raise Unsupported("в TIFF нет тега ориентации")


# ---------- ISO BMFF (HEIC, MOV, MP4) ----------
def _boxes(b, start, end):
    pos = start
    while pos + 8 <= end:
        size, typ = struct.unpack_from(">I4s", b, pos)
        hdr = 8
        if size == 1:
            size, hdr = struct.unpack_from(">Q", b, pos + 8)[0], 16
        elif size == 0:
            size = end - pos
        if size < hdr:
            raise Unsupported("повреждённая структура")
        yield typ, pos, hdr, size
        pos += size


def _grow(b, box, delta):
    """Увеличить размер бокса (pos, hdr, size) на delta."""
    pos, hdr, size = box
    if hdr == 16:
        struct.pack_into(">Q", b, pos + 8, size + delta)
    else:
        struct.pack_into(">I", b, pos, size + delta)


def _uint(b, pos, n):
    return int.from_bytes(b[pos:pos + n], "big") if n else 0


def _iloc(b, box):
    """Записи iloc: [(item_id, cm, base_pos, base_size, [(off_pos, off_size)])]."""
    p, h, _ = box
    ver = b[p + h]
    pos = p + h + 4
    osz, lsz, bsz, isz = b[pos] >> 4, b[pos] & 15, b[pos + 1] >> 4, b[pos + 1] & 15
    pos += 2
    cnt = _uint(b, pos, 4 if ver == 2 else 2)
    pos += 4 if ver == 2 else 2
    out = []
    for _ in range(cnt):
        iid = _uint(b, pos, 4 if ver == 2 else 2)
        pos += 4 if ver == 2 else 2
        cm = 0
        if ver in (1, 2):
            cm = _uint(b, pos, 2) & 15
            pos += 2
        pos += 2                                          # data_reference_index
        base_pos = pos
        pos += bsz
        n = _uint(b, pos, 2)
        pos += 2
        ext = []
        for _ in range(n):
            if ver in (1, 2):
                pos += isz
            ext.append((pos, osz))
            pos += osz + lsz
        out.append((iid, cm, base_pos, bsz, ext))
    return out


def _heic(path, q):
    b = bytearray(open(path, "rb").read())
    top = {t: (p, h, s) for t, p, h, s in _boxes(b, 0, len(b))}
    if b"meta" not in top:
        raise Unsupported("нет meta")
    meta = top[b"meta"]
    mb = {t: (p, h, s) for t, p, h, s in _boxes(b, meta[0] + meta[1] + 4, meta[0] + meta[2])}
    p, h, _ = mb[b"pitm"]
    primary = _uint(b, p + h + 4, 2 if b[p + h] == 0 else 4)

    items = {primary}                                     # основное изображение и его миниатюры
    if b"iref" in mb:
        p, h, s = mb[b"iref"]
        n = 2 if b[p + h] == 0 else 4
        for t, rp, rh, _rs in _boxes(b, p + h + 4, p + s):
            frm, cnt = _uint(b, rp + rh, n), _uint(b, rp + rh + n, 2)
            tos = [_uint(b, rp + rh + n + 2 + n * k, n) for k in range(cnt)]
            if t == b"thmb" and primary in tos:
                items.add(frm)

    iprp = mb[b"iprp"]
    ib = {t: (p, h, s) for t, p, h, s in _boxes(b, iprp[0] + iprp[1], iprp[0] + iprp[2])}
    ipco, ipma = ib[b"ipco"], ib[b"ipma"]
    props = list(_boxes(b, ipco[0] + ipco[1], ipco[0] + ipco[2]))      # индекс свойства = i + 1
    p, h, _ = ipma
    ver, flags = b[p + h], _uint(b, p + h + 1, 3)
    wide = flags & 1
    pos = p + h + 8
    assoc = {}                                            # item → (pos счётчика, конец записи, [индексы])
    for _ in range(_uint(b, p + h + 4, 4)):
        iid = _uint(b, pos, 2 if ver < 1 else 4)
        pos += 2 if ver < 1 else 4
        cnt_pos, cnt = pos, b[pos]
        pos += 1
        idx = []
        for _ in range(cnt):
            v = _uint(b, pos, 2 if wide else 1)
            idx.append(v & (0x7FFF if wide else 0x7F))
            pos += 2 if wide else 1
        assoc[iid] = (cnt_pos, pos, idx)
    if primary not in assoc:
        raise Unsupported("нет свойств изображения")
    kinds = {i: props[i - 1][0] for i in assoc[primary][2] if 0 < i <= len(props)}
    if b"imir" in kinds.values():
        raise Unsupported("отражённое изображение")
    old_ccw = next((b[props[i - 1][1] + 8] & 3 for i, k in kinds.items() if k == b"irot"), 0)  # против часовой

    # EXIF внутри HEIC держим в согласии с irot, если он ему соответствовал
    loc = _iloc(b, mb[b"iloc"])
    if b"iinf" in mb:
        p, h, s = mb[b"iinf"]
        start = p + h + 4 + (2 if b[p + h] == 0 else 4)
        for t, ep, eh, _es in _boxes(b, start, p + s):
            if t != b"infe" or b[ep + eh] < 2:
                continue
            w = 2 if b[ep + eh] == 2 else 4
            if bytes(b[ep + eh + 4 + w + 2:ep + eh + 4 + w + 6]) == b"Exif":
                iid = _uint(b, ep + eh + 4, w)
                for lid, cm, bp, bs, ext in loc:
                    if lid == iid and cm == 0 and ext:
                        off = _uint(b, bp, bs) + _uint(b, *ext[0])
                        try:
                            t0 = off + 4 + struct.unpack_from(">I", b, off)[0]
                            if b[t0:t0 + 6] == b"Exif\0\0":
                                t0 += 6
                            _patch_tiff(b, t0, q, only_if=compose(1, (-old_ccw) % 4))
                        except (struct.error, IndexError):
                            pass

    irots = {i for it in items if it in assoc for i in assoc[it][2]
             if 0 < i <= len(props) and props[i - 1][0] == b"irot"}
    if irots:                                             # поворот уже записан — меняем угол на месте
        for i in irots:
            _t, pp, _ph, _ps = props[i - 1]
            b[pp + 8] = (b[pp + 8] & ~3) | ((b[pp + 8] - q) & 3)
        return _save(path, b)

    # irot нет — добавить свойство и связать его с изображением и миниатюрами
    new_idx = len(props) + 1
    if new_idx > (0x7FFF if wide else 0x7F):
        raise Unsupported("слишком много свойств")
    irot = struct.pack(">I4sB", 9, b"irot", (-q) % 4)
    entry = new_idx.to_bytes(2 if wide else 1, "big")
    targets = [it for it in items if it in assoc and b[assoc[it][0]] < 255]
    insert_at = ipco[0] + ipco[2]
    delta = len(irot) + len(entry) * len(targets)
    for lid, cm, bp, bs, ext in loc:                      # данные после вставки сдвинутся
        if cm != 0:
            continue
        base = _uint(b, bp, bs)
        if bs and base >= insert_at:
            b[bp:bp + bs] = (base + delta).to_bytes(bs, "big")
            continue
        for op, osz in ext:
            if osz and base + _uint(b, op, osz) >= insert_at:
                b[op:op + osz] = (_uint(b, op, osz) + delta).to_bytes(osz, "big")
    _grow(b, meta, delta)
    _grow(b, iprp, delta)
    _grow(b, ipco, len(irot))
    _grow(b, ipma, len(entry) * len(targets))
    for it in targets:
        b[assoc[it][0]] += 1
    for pos in sorted([assoc[it][1] for it in targets], reverse=True):   # с конца, чтобы не сбить смещения
        b[pos:pos] = entry
    b[insert_at:insert_at] = irot
    _save(path, b)


def _qt(path, q):
    with open(path, "r+b") as f:
        end = f.seek(0, 2)
        moov = None
        pos = 0
        while pos + 8 <= end:                             # moov бывает и в конце большого файла
            f.seek(pos)
            h = f.read(16)
            size, typ = struct.unpack_from(">I4s", h)
            hdr = 8
            if size == 1:
                size, hdr = struct.unpack_from(">Q", h, 8)[0], 16
            elif size == 0:
                size = end - pos
            if size < hdr:
                raise Unsupported("повреждённая структура")
            if typ == b"moov":
                moov = (pos, hdr, size)
                break
            pos += size
        if moov is None:
            raise Unsupported("нет moov")
        f.seek(moov[0])
        b = bytearray(f.read(moov[2]))
        patches = []                                      # пишем только матрицы, остальной файл не трогаем
        for t, p, h, s in _boxes(b, moov[1], len(b)):
            if t != b"trak":
                continue
            for t2, p2, h2, _s2 in _boxes(b, p + h, p + s):
                if t2 != b"tkhd":
                    continue
                mo = p2 + h2 + 4 + (32 if b[p2 + h2] == 1 else 20) + 16
                m = list(struct.unpack_from(">9i", b, mo))
                w, hh = (x / 65536 for x in struct.unpack_from(">II", b, mo + 36))
                if not w or not hh:
                    continue                              # звуковая дорожка
                a, bb, c, d = m[0], m[1], m[3], m[4]
                for _ in range(q):
                    a, bb, c, d = -bb, a, -d, c          # ещё 90° по часовой
                xs = [a * x / 65536 + c * y / 65536 for x, y in ((0, 0), (w, 0), (0, hh), (w, hh))]
                ys = [bb * x / 65536 + d * y / 65536 for x, y in ((0, 0), (w, 0), (0, hh), (w, hh))]
                m[0], m[1], m[3], m[4] = a, bb, c, d
                m[6], m[7] = round(-min(xs) * 65536), round(-min(ys) * 65536)
                patches.append((moov[0] + mo, struct.pack(">9i", *m)))
        if not patches:
            raise Unsupported("нет видеодорожки")
        for off, data in patches:
            f.seek(off)
            f.write(data)


# ---------- вызов из меню Проводника ----------
def explorer_main(q: int, paths: list[str]) -> int:
    """iPhotoDrop.exe --rotate 1|3 <файлы>. Проводник запускает по процессу на файл — работаем по очереди."""
    import ctypes
    k, u, sh = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32"), ctypes.WinDLL("shell32")
    k.CreateMutexW.restype = ctypes.c_void_p
    mutex = ctypes.c_void_p(k.CreateMutexW(None, False, "iPhotoDrop-rotate"))
    k.WaitForSingleObject(mutex, -1)
    errors = []
    try:
        for path in paths:
            try:
                rotate_file(path, q)
                sh.SHChangeNotify(0x2000, 0x1005, ctypes.c_wchar_p(path), None)   # обновить миниатюру
            except PermissionError:
                errors.append(f"{path}\nНет доступа: файл открыт в другой программе или защищён от записи.")
            except Exception as e:
                errors.append(f"{path}\nНе удалось повернуть: {e or type(e).__name__}")
        if errors:
            log = os.path.join(os.environ.get("LOCALAPPDATA", "."), "iPhoneImport", "rotate.log")
            os.makedirs(os.path.dirname(log), exist_ok=True)
            with open(log, "a", encoding="utf-8") as f:
                f.write("\n".join(errors) + "\n")
    finally:
        k.ReleaseMutex(mutex)
    title = "iPhotoDrop — поворот"
    if errors and not u.FindWindowW(None, title):          # при десятках файлов — одно окно, остальное в журнале
        u.MessageBoxW(None, errors[0] + f"\n\nПолный список ошибок: {log}", title, 0x30)
    return 1 if errors else 0
