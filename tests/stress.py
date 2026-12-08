"""Нагрузочная проверка отзывчивости окна на подключённом iPhone. Печатает максимальную паузу GUI по действиям."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import main as m  # noqa: E402
m.SETTINGS_APP = "test"   # не трогать настройки пользователя

app = QApplication(sys.argv)
app.setStyle("Fusion")
w = m.MainWindow()
m.start_watchdog(w, limit=1.0)
w.resize(1400, 880)
w.show()

stats = {}
cur = {"name": "старт", "last": time.monotonic()}


def beat():
    now = time.monotonic()
    gap = now - cur["last"]
    cur["last"] = now
    stats[cur["name"]] = max(stats.get(cur["name"], 0), gap)


QTimer(w, interval=20, timeout=beat).start()


def actions():
    sb = w.grid.verticalScrollBar()
    yield "прокрутка всей сетки", None
    for v in range(0, sb.maximum(), max(1, sb.maximum() // 150)):
        yield None, lambda v=v: sb.setValue(v)
    yield "прокрутка вверх", lambda: sb.setValue(0)
    yield "выбрать все", w.grid.selectAll
    yield "снять", w.grid.clearSelection
    yield "месяцы по кругу", None
    for i in range(w.months.count()):
        yield None, lambda i=i: w.months.setCurrentRow(i)
    yield "все месяцы", lambda: w.months.setCurrentRow(0)
    yield "просмотр подряд", None
    for r in range(0, 60):
        yield None, lambda r=r: w.grid.setCurrentIndex(w.model.index(r))
    yield "масштаб", None
    for v in list(range(90, 281, 10)) + list(range(280, 89, -10)):
        yield None, lambda v=v: w.zoom.setValue(v)
    yield "фильтры", None
    for k in (2, 1, 0, 2, 0):
        yield None, lambda k=k: w.kind.button(k).click()
    yield "только новые", lambda: w.only_new.setChecked(True)
    yield "только новые выкл", lambda: w.only_new.setChecked(False)


gen = None


def drive():
    global gen
    if w.state != "ready":
        return
    if gen is None:
        print(f"ready, assets {len(w.assets)}")
        cur["name"] = "ожидание миниатюр"
        gen = actions()
        return
    try:
        name, fn = next(gen)
    except StopIteration:
        print("\nмакс. пауза окна по действиям (с):")
        for k, v in stats.items():
            print(f"  {v:6.2f}  {k}")
        app.quit()
        return
    if name:
        cur["name"] = name
    if fn:
        fn()


QTimer(w, interval=60, timeout=drive).start()
app.exec()
