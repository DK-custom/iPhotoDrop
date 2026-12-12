"""Сквозная проверка Ctrl+C в приложении → Ctrl+V в Проводнике (на подключённом iPhone).
python tests/clip_e2e.py <пустая_папка>"""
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
info = os.path.join(tempfile.gettempdir(), "ipd-clip-info.json")
if os.path.exists(info):
    os.remove(info)

app_code = r'''
import sys, os, json; sys.path.insert(0, r"%(app)s")
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, Qt, QItemSelectionModel
from PySide6.QtTest import QTest
import main as m
m.SETTINGS_APP = "test"
app = QApplication(sys.argv); app.setStyle("Fusion"); w = m.MainWindow(); w.setGeometry(40, 60, 1100, 760); w.show()
done = [False]
def tick():
    if w.state == "ready" and w.model.items and not done[0]:
        done[0] = True
        w.grid.clearSelection()
        w.grid.selectionModel().select(w.model.index(1), QItemSelectionModel.Select)
        w.grid.selectionModel().select(w.model.index(2), QItemSelectionModel.Select)
        w.activateWindow(); w.grid.setFocus()
        QTest.keyClick(w.grid, Qt.Key_C, Qt.ControlModifier)
        a = [w.model.items[1], w.model.items[2]]
        json.dump({"files": [[x.name, x.size] for x in a], "status": w.status.currentMessage()}, open(r"%(info)s", "w"))
QTimer(w, interval=500, timeout=tick).start(); app.exec()
''' % {"app": os.path.join(here, "..", "app"), "info": info}
app_proc = subprocess.Popen([sys.executable, "-c", app_code])
subprocess.Popen(["explorer.exe", dest])

t0 = time.time()
while not os.path.exists(info) and time.time() - t0 < 60:
    time.sleep(0.5)
time.sleep(1.5)
data = json.load(open(info))
print("app:", data)
import win32clipboard  # noqa: E402
win32clipboard.OpenClipboard()
fmts, f = [], 0
while True:
    f = win32clipboard.EnumClipboardFormats(f)
    if not f:
        break
    try:
        fmts.append(win32clipboard.GetClipboardFormatName(f))
    except Exception:
        fmts.append(f)
hdrop = win32clipboard.GetClipboardData(win32con.CF_HDROP) if win32con.CF_HDROP in fmts else None
win32clipboard.CloseClipboard()
print("буфер:", fmts, "CF_HDROP:", hdrop)

target = os.path.basename(dest)
hwnds = []
win32gui.EnumWindows(lambda h, _: hwnds.append(h) if win32gui.IsWindowVisible(h) and
                     win32gui.GetClassName(h) == "CabinetWClass" and target in win32gui.GetWindowText(h) else None, None)
ex = hwnds[0]
win32gui.SetWindowPos(ex, win32con.HWND_TOP, 1180, 120, 700, 600, 0)
# вывести Проводник на передний план и кликнуть в пустое место списка файлов
win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
win32gui.SetForegroundWindow(ex)
win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
time.sleep(0.8)
l, t, r, b = win32gui.GetWindowRect(ex)
win32api.SetCursorPos(((l + r) // 2, (t + b) // 2 + 120))
win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0)
win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0)
time.sleep(0.5)
win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
win32api.keybd_event(ord("V"), 0, 0, 0)
win32api.keybd_event(ord("V"), 0, win32con.KEYEVENTF_KEYUP, 0)
win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
print("Проводник на переднем плане:", win32gui.GetForegroundWindow() == ex)
time.sleep(1.5)
if not os.listdir(dest):
    # Windows не пустила тест на передний план — та же команда «Вставить» через оболочку
    import win32com.client  # noqa: E402
    win32com.client.Dispatch("Shell.Application").NameSpace(dest).Self.InvokeVerb("paste")
    print("вставка через InvokeVerb('paste')")

want = {n: s for n, s in data["files"]}
t0 = time.time()
while time.time() - t0 < 30:
    have = {f: os.path.getsize(os.path.join(dest, f)) for f in os.listdir(dest)}
    if all(have.get(n) == s for n, s in want.items()):
        break
    time.sleep(0.5)
time.sleep(1)
print("в папке:", os.listdir(dest))
ok = all(os.path.exists(os.path.join(dest, n)) and os.path.getsize(os.path.join(dest, n)) == s for n, s in want.items())
time.sleep(2)
drop = os.path.join(tempfile.gettempdir(), "iPhoneImport", "drop")
left = [f for f in (os.listdir(drop) if os.path.isdir(drop) else []) if data["files"] and f.endswith(".iphonedrop")]
win32clipboard.OpenClipboard()
still = win32clipboard.IsClipboardFormatAvailable(win32con.CF_HDROP)
win32clipboard.CloseClipboard()
print("метка во временной папке:", left, "| в буфере ещё файлы:", bool(still))
print("RESULT:", "OK" if ok and not left and not still and not any(f.endswith(".iphonedrop") for f in os.listdir(dest)) else "FAIL")
app_proc.kill()
win32gui.PostMessage(ex, win32con.WM_CLOSE, 0, 0)
