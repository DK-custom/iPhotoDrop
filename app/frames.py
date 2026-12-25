"""Кадры видео для ползунка в просмотре: с iPhone читаются только нужные куски файла, без скачивания целиком."""
from __future__ import annotations

import io
from collections import OrderedDict

STEPS = 10                 # положений ползунка: 0…STEPS
BLOCK = 512 << 10
KEEP = 32                  # блоков в памяти (16 МБ)


class RangeFile(io.RawIOBase):
    """Файл «по требованию»: read_at(offset, size) → bytes. Недавние блоки остаются в памяти."""

    def __init__(self, read_at, size: int):
        self._read_at, self.size, self._pos = read_at, size, 0
        self._blocks: OrderedDict[int, bytes] = OrderedDict()

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self._pos

    def seek(self, off, whence=0):
        self._pos = max(0, off + (0, self._pos, self.size)[whence])
        return self._pos

    def _block(self, n: int) -> bytes:
        if n not in self._blocks:
            self._blocks[n] = self._read_at(n * BLOCK, min(BLOCK, self.size - n * BLOCK))
            if len(self._blocks) > KEEP:
                self._blocks.popitem(last=False)
        self._blocks.move_to_end(n)
        return self._blocks[n]

    def readinto(self, buf):
        if self._pos >= self.size:
            return 0
        n, off = divmod(self._pos, BLOCK)
        data = self._block(n)[off:off + len(buf)]
        buf[:len(data)] = data
        self._pos += len(data)
        return len(data)


class VideoFrames:
    """Только для одного фонового потока."""

    def __init__(self, read_at, size: int):
        import av
        self._c = av.open(RangeFile(read_at, size), mode="r")
        if not self._c.streams.video:
            raise ValueError("нет видеодорожки")
        self._s = self._c.streams.video[0]

    def at(self, step: int, max_side: int = 900):
        """Ближайший опорный кадр не позже step/STEPS длительности: (ширина, высота, RGBA)."""
        self._c.seek(int((self._c.duration or 0) * min(step / STEPS, 0.98)), backward=True)
        for packet in self._c.demux(self._s):
            if packet.dts is None or not packet.is_keyframe:
                continue
            frames = self._s.decode(packet) or self._s.decode(None)    # не ждать соседних кадров
            if not frames:
                break
            f = frames[0]
            k = min(1.0, max_side / max(f.width, f.height))
            im = f.to_image(width=max(2, int(f.width * k) & ~1), height=max(2, int(f.height * k) & ~1))
            if f.rotation:
                im = im.rotate(f.rotation, expand=True)
            im = im.convert("RGBA")
            return im.width, im.height, im.tobytes()
        raise ValueError("кадр не найден")

    def close(self):
        self._c.close()
