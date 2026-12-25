"""Ползунок по видео на подключённом iPhone (только чтение): python tests/seek_device.py"""
import os
import sys
import time

sys.stdout.reconfigure(line_buffering=True, encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
from PySide6.QtWidgets import QApplication  # noqa: E402

import main as m  # noqa: E402

m.SETTINGS_APP = "test"
app = QApplication(sys.argv)
app.setStyle("Fusion")
w = m.MainWindow()
w.resize(1300, 800)
w.show()
START = time.time()


def wait(cond, limit):
    """Ждать условие; возвращает (дождались, секунд, самая долгая пауза окна)."""
    t = last = time.time()
    gap = 0
    while not cond() and time.time() - t < limit:
        app.processEvents()
        time.sleep(0.002)
        gap, last = max(gap, time.time() - last), time.time()
    return bool(cond()), time.time() - t, gap


ok, t, _ = wait(lambda: w.state == "ready", 25)
print(f"подключение: {ok} {t:.1f} с, файлов {len(w.assets)}", "" if ok else w.empty.text())
if not ok:
    os._exit(1)
read = [0, 0]
orig = w.device.read_range


async def counted(path, off, n):
    data = await orig(path, off, n)
    read[0] += len(data)
    read[1] += 1
    return data
w.device.read_range = counted

vids = sorted((a for a in w.assets if a.is_video), key=lambda a: a.size)
print("видео:", len(vids), {e: sum(a.ext == e for a in vids) for e in {a.ext for a in vids}})
pick = [vids[int((len(vids) - 1) * k)] for k in (0, .1, .25, .5, .75, .9, .97, 1)] if vids else []
pick += [next((a for a in vids if a.ext == e), None) for e in {a.ext for a in vids}]
pick = [a for a in dict.fromkeys(a.key for a in pick if a)]
bad = 0
for key in pick:
    if time.time() - START > 60:
        print("время вышло, остальные пропущены")
        break
    row = w.model.row_of[key]
    a = w.model.items[row]
    read[:] = [0, 0]
    w.grid.setCurrentIndex(w.model.index(row))
    wait(lambda: False, 0.7)
    cover = w._pv_pm.size() if w._pv_pm else None
    before = read[0]
    w.pv_seek.setValue(5)
    ok1, t1, g1 = wait(lambda: 5 in w.frame_cache or "Не удалось" in w.status.currentMessage(), 15)
    ok1 = 5 in w.frame_cache
    kb1 = read[0] >> 10
    for i in (6, 7, 8, 9, 10):                       # быстрое движение до конца
        w.pv_seek.setValue(i)
        app.processEvents()
    ok2, t2, g2 = wait(lambda: 10 in w.frame_cache, 10)
    w.pv_seek.setValue(2)
    ok3, t3, g3 = wait(lambda: 2 in w.frame_cache, 10)
    fr = w.frame_cache.get(5)
    same = None
    if fr and cover:
        same = (fr[0] > fr[1]) == (cover.width() > cover.height())
    if not (ok1 and ok2 and ok3) or same is False or before:
        bad += 1
    print(f"{a.ext} {a.size / 1e6:7.1f} МБ | до движения {before} | кадр {ok1} {t1:.2f} с {kb1} КБ | конец {ok2} {t2:.2f} с"
          f" | назад {ok3} {t3:.2f} с | всего {read[0] >> 10} КБ | пауза окна {max(g1, g2, g3) * 1000:.0f} мс"
          f" | кадр {fr and fr[:2]} ориентация как у обложки: {same}")
    w.status.showMessage("")
print("ok" if not bad else f"проблем: {bad}")
sys.stdout.flush()
os._exit(1 if bad else 0)
