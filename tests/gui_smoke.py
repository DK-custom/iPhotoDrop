"""Сквозная проверка окна на подключённом iPhone: python tests/gui_smoke.py <папка_для_скриншотов_и_экспорта>"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import main as m  # noqa: E402
m.SETTINGS_APP = "test"   # не трогать настройки пользователя

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
app = QApplication(sys.argv)
app.setStyle("Fusion")
w = m.MainWindow()
w.dest = os.path.join(out, "export")
w.update_dest_label()
w.resize(1400, 880)
w.show()
t0 = time.time()
step = {"n": 0}


def shot(name):
    w.grab().save(os.path.join(out, name))
    print("shot", name, f"{time.time() - t0:.1f}s", "|", w.sel_label.text(), "|", w.status.currentMessage())


def drive():
    s = step["n"]
    if s == 0:
        if w.state != "ready":
            if time.time() - t0 > 60:
                shot("fail.png"); app.quit()
            return
        print(f"ready {time.time() - t0:.1f}s, assets {len(w.assets)}, months {w.months.count()}")
        step["n"] = 1; step["t"] = time.time()
    elif s == 1 and time.time() - step["t"] > 3:       # дать прогрузиться миниатюрам
        print("thumbs cached:", len(w.model.thumbs))
        shot("1-grid.png")
        w.grid.clearSelection()
        for r in (0, 1, 2, 1, 1):        # 1 снимается и ставится снова — проверка переключения
            pt = m.check_rect(w.grid.visualRect(w.model.index(r))).center().toPoint()
            QTest.mouseClick(w.grid.viewport(), Qt.LeftButton, Qt.NoModifier, pt)
        print("checked rows:", sorted(i.row() for i in w.grid.selectionModel().selectedIndexes()))
        step["n"] = 2; step["t"] = time.time()
    elif s == 2 and time.time() - step["t"] > 2:
        shot("2-selected.png")
        w.export(w.selected_assets())
        step["n"] = 3
    elif s == 3 and not w.exporting:
        shot("3-exported.png")
        for root, _, files in os.walk(w.dest):
            for f in files:
                print("  exported", os.path.relpath(os.path.join(root, f), w.dest), os.path.getsize(os.path.join(root, f)))
        w.only_new.setChecked(True)
        idx = next(i for i in range(w.months.count()) if w.months.item(i).data(0x0100))
        w.months.setCurrentRow(idx)
        step["n"] = 4; step["t"] = time.time()
    elif s == 4 and time.time() - step["t"] > 2:
        shot("4-month-new.png")
        w.only_new.setChecked(False)
        w.months.setCurrentRow(0)
        w.kind.button(2).click()
        step["n"] = 5; step["t"] = time.time()
    elif s == 5 and time.time() - step["t"] > 3:
        shot("5-video.png")
        # перетаскивание: метка в «окне Проводника» → находим папку → плоский экспорт туда
        drop = os.path.join(out, "drop")
        os.makedirs(drop, exist_ok=True)
        open(os.path.join(drop, "x.iphonedrop"), "w").close()
        m.explorer_folders = lambda: [drop]
        print("marker found in:", m.find_marker("x.iphonedrop") == drop)
        w.export([w.model.items[0]], drop, by_month=False)
        step["n"] = 6
    elif s == 6 and not w.exporting:
        print("drop folder:", sorted(os.listdir(os.path.join(out, "drop"))))
        app.quit()


QTimer(w, interval=200, timeout=drive).start()
app.exec()
