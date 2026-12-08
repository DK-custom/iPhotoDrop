"""Сквозная проверка перетаскивания в Проводник настоящей мышью (на подключённом iPhone).
python tests/drag_e2e.py <пустая_папка>
Открывает Проводник на папке, запускает окно приложения, тащит первую миниатюру в Проводник."""
import json
import os
import subprocess
import sys
import tempfile
import time

import win32api
import win32con
import win32gui

dest = os.path.abspath(sys.argv[1])
os.makedirs(dest, exist_ok=True)
here = os.path.dirname(os.path.abspath(__file__))
info = os.path.join(tempfile.gettempdir(), "ipd-drag-info.json")
if os.path.exists(info):
    os.remove(info)

# окно приложения: когда список готов — пишет экранные координаты первой миниатюры
app_code = r'''
import sys, os, json; sys.path.insert(0, r"%(app)s")
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
import main as m
m.SETTINGS_APP = "test"
app = QApplication(sys.argv); app.setStyle("Fusion"); w = m.MainWindow(); w.setGeometry(40, 60, 1100, 760); w.show()
from PySide6.QtCore import QObject, QEvent
class Spy(QObject):
    def eventFilter(self, o, e):
        if e.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
            print("viewport", e.type().name, e.position().toPoint(), flush=True)
        return False
spy = Spy(); w.grid.viewport().installEventFilter(spy)
orig = w.start_drag
def traced():
    print("start_drag called", flush=True); orig()
w.start_drag = traced
print("dragEnabled", w.grid.dragEnabled(), "mode", w.grid.dragDropMode(), flush=True)
def tick():
    if w.state == "ready" and w.model.items:
        r = w.grid.visualRect(w.model.index(0)); c = w.grid.viewport().mapToGlobal(r.center())
        a = w.model.items[0]
        json.dump({"x": c.x(), "y": c.y(), "name": a.name, "size": a.size, "dpr": w.devicePixelRatioF()}, open(r"%(info)s", "w"))
QTimer(w, interval=500, timeout=tick).start(); app.exec()
''' % {"app": os.path.join(here, "..", "app"), "info": info}
app_proc = subprocess.Popen([sys.executable, "-c", app_code])

subprocess.Popen(["explorer.exe", dest])
t0 = time.time()
while not os.path.exists(info) and time.time() - t0 < 60:
    time.sleep(0.5)
time.sleep(2)
data = json.load(open(info))
print("app ready:", data)

# найти окно Проводника с нашей папкой и поставить справа
target = os.path.basename(dest)
hwnds = []
win32gui.EnumWindows(lambda h, _: hwnds.append(h) if win32gui.IsWindowVisible(h) and
                     win32gui.GetClassName(h) == "CabinetWClass" and target in win32gui.GetWindowText(h) else None, None)
if not hwnds:
    print("FAIL: окно Проводника не найдено"); app_proc.kill(); sys.exit(1)
ex = hwnds[0]
win32gui.SetWindowPos(ex, win32con.HWND_TOPMOST, 1180, 120, 700, 600, 0)
time.sleep(1)
l, t, r, b = win32gui.GetWindowRect(ex)
drop = ((l + r) // 2, (t + b) // 2 + 60)

# процесс теста не знает про масштаб экрана — Windows сама пересчитывает его координаты,
# поэтому логические координаты Qt передаём как есть
src = (data["x"], data["y"])
print("drag", src, "->", drop)
win32api.SetCursorPos(src)
time.sleep(0.4)
win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0)
time.sleep(0.2)
for i in range(1, 41):
    x = src[0] + (drop[0] - src[0]) * i // 40
    y = src[1] + (drop[1] - src[1]) * i // 40
    win32api.SetCursorPos((x, y))
    time.sleep(0.03)
time.sleep(0.5)
win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0)
win32gui.SetWindowPos(ex, win32con.HWND_NOTOPMOST, 0, 0, 0, 0, win32con.SWP_NOMOVE | win32con.SWP_NOSIZE)

path = os.path.join(dest, data["name"])
t0 = time.time()
while time.time() - t0 < 30:
    if os.path.exists(path) and os.path.getsize(path) == data["size"]:
        break
    time.sleep(0.5)
time.sleep(1)
print("в папке:", os.listdir(dest))
ok = os.path.exists(path) and os.path.getsize(path) == data["size"]
print("RESULT:", "OK" if ok else "FAIL")
app_proc.kill()
win32gui.PostMessage(ex, win32con.WM_CLOSE, 0, 0)
