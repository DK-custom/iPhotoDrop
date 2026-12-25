"""Кадры видео по кускам: python tests/test_frames.py → ok"""
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import av  # noqa: E402
from PIL import Image  # noqa: E402

from frames import STEPS, VideoFrames  # noqa: E402

# 20 с: красный канал растёт со временем; левая половина кадра синяя — видно поворот
buf = io.BytesIO()
c = av.open(buf, "w", format="mov")
s = c.add_stream("libx264", rate=10, options={"g": "10", "bf": "2", "crf": "0", "preset": "ultrafast"})
s.width, s.height, s.pix_fmt = 640, 360, "yuv420p"
s.set_display_rotation(-90)                          # портрет, как у iPhone
noise = Image.frombytes("RGB", (640, 360), os.urandom(640 * 360 * 3))    # чтобы файл был большим
for i in range(200):
    im = noise.copy()
    im.paste(Image.frombytes("RGB", (120, 360), os.urandom(120 * 360 * 3)), (200, 0))
    im.paste((i, 0, 0), (320, 0, 640, 360))
    im.paste((0, 0, 255), (0, 0, 200, 360))
    c.mux(s.encode(av.VideoFrame.from_image(im)))
c.mux(s.encode(None))
c.close()
data = buf.getvalue()

got = []


def read_at(off, n):
    got.append(n)
    return data[off:off + n]


v = VideoFrames(read_at, len(data))
last = None
for step in [0, 5, 2, STEPS, STEPS, 0]:              # назад, вперёд, повтор после конца
    w, h, raw = v.at(step)
    assert (w, h) == (360, 640), (w, h)              # повёрнут по отметке
    im = Image.frombytes("RGBA", (w, h), raw)
    r, g, b, _ = im.getpixel((180, 600))
    want = 200 * min(step / STEPS, 0.98)
    assert want - 14 <= r <= want + 4, (step, r, want)
    assert im.getpixel((180, 20))[2] > 200           # синее (было слева) — сверху
    if step == 0 and last is None:
        assert sum(got) < len(data) / 3, (sum(got), len(data))        # файл не скачивается целиком
    last = r
assert max(v.at(3, max_side=200)[:2]) <= 200
v.close()
try:
    VideoFrames(lambda o, n: b"\0" * n, 5000)
    raise SystemExit("ожидалась ошибка")
except Exception:
    pass
print("ok", f"прочитано {sum(got) >> 10} из {len(data) >> 10} КБ")
