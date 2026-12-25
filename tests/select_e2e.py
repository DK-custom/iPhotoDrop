"""Выделение мышью и клавиатурой в сетке, без iPhone: python tests/select_e2e.py → ok"""
import os
import sys
from datetime import datetime

sys.stdout.reconfigure(line_buffering=True, encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import main as m  # noqa: E402
from library import Asset  # noqa: E402

m.SETTINGS_APP = "test"
m.ensure_apple_autostart = lambda: False
m.MainWindow.tick = lambda self: None
app = QApplication(sys.argv)
app.setStyle("Fusion")
w = m.MainWindow()
w.device.request_thumb_threadsafe = lambda *a: None
w.start_drag = lambda: None
w.resize(1300, 800)
w.show()
w.state = "ready"
w.on_assets([Asset("100APPLE", f"IMG_{i:04}.JPG", 1000 + i, datetime(2026, 1, 1)) for i in range(60)])
QTest.qWait(300)
S, C, N = Qt.ShiftModifier, Qt.ControlModifier, Qt.NoModifier
bad = []


def click(row, mod=N, circle=False):
    r = w.grid.visualRect(w.model.index(row))
    pos = m.check_rect(r).center().toPoint() if circle else r.center()
    QTest.mouseClick(w.grid.viewport(), Qt.LeftButton, mod, pos)
    QTest.qWait(20)
    QTest.qWait(QApplication.doubleClickInterval() if row == click.last else 0)   # не двойной клик
    click.last = row


click.last = -1


def expect(name, rows):
    got = sorted(i.row() for i in w.grid.selectionModel().selectedIndexes())
    if got != sorted(rows):
        bad.append(name)
        print(f"ПЛОХО {name}: {got}, ожидалось {sorted(rows)}")


def fresh():
    w.grid.scrollToTop()
    w.grid.clearSelection()
    w.grid.setCurrentIndex(w.model.index(11))
    w.grid.clearSelection()


R = lambda a, b: list(range(a, b + 1))  # noqa: E731
cols = sum(1 for i in range(60) if w.grid.visualRect(w.model.index(i)).y() == w.grid.visualRect(w.model.index(0)).y())
print("плиток в ряду:", cols)
fresh(); click(1); expect("клик", [1])
click(4, S); expect("Shift в ряду", R(1, 4))
click(cols + 2, S); expect("Shift на след. ряд", R(1, cols + 2))
click(2, S); expect("Shift обратно — от той же точки", R(1, 2))
click(0, S); expect("Shift выше точки отсчёта", R(0, 1))
fresh(); click(cols + 4); click(2, S); expect("Shift назад через ряд", R(2, cols + 4))
fresh(); click(1); click(3, C); click(cols + 1, C); expect("Ctrl добавляет", [1, 3, cols + 1])
click(3, C); expect("Ctrl снимает", [1, cols + 1])
click(cols + 3, C); click(cols + 5, S | C); expect("Ctrl+Shift добавляет диапазон", [1, cols + 1] + R(cols + 3, cols + 5))
fresh(); click(1, circle=True); click(4, S, circle=True); expect("кружок, затем Shift+кружок", R(1, 4))
fresh(); click(1, circle=True); click(4, S); expect("кружок, затем Shift+клик", R(1, 4))
fresh(); click(1); click(5, S); click(3); expect("клик по выбранной снимает её", [1, 2, 4, 5])
fresh(); click(1); click(3, C); click(3, circle=True); expect("кружок снимает", [1])
fresh(); click(2); click(5, S); click(3, S); expect("Shift по уже выбранной сужает", R(2, 3))
fresh(); click(2); QTest.keyClick(w.grid, Qt.Key_Right, S); QTest.keyClick(w.grid, Qt.Key_Right, S)
expect("Shift+стрелки", R(2, 4))
fresh(); click(2); click(4, S); QTest.keyClick(w.grid, Qt.Key_Right, S); expect("Shift+клик, затем Shift+стрелка", R(2, 5))


def wobble(row, mod, d=4):
    """Живой клик: между нажатием и отпусканием мышь чуть сдвинулась."""
    p = w.grid.visualRect(w.model.index(row)).center()
    vp = w.grid.viewport()
    QTest.mousePress(vp, Qt.LeftButton, mod, p)
    for k in range(1, d + 1):
        q = QPointF(p.x() + k, p.y())
        QApplication.sendEvent(vp, QMouseEvent(QEvent.MouseMove, q, vp.mapToGlobal(q), Qt.NoButton, Qt.LeftButton, mod))
    QTest.mouseRelease(vp, Qt.LeftButton, mod, QPoint(p.x() + d, p.y()))
    QTest.qWait(20)


for d in (4, 14):
    fresh(); wobble(1, N, d); wobble(6, S, d); expect(f"Shift, сдвиг {d} px", R(1, 6))
    fresh(); wobble(1, N, d); wobble(6, C, d); wobble(3, C, d); expect(f"Ctrl, сдвиг {d} px", [1, 3, 6])
    wobble(3, C, d); expect(f"Ctrl снимает, сдвиг {d} px", [1, 6])
fresh(); click(1); w.grid.verticalScrollBar().setValue(700); click(30, S); expect("Shift после прокрутки", R(1, 30))
fresh(); click(8); w.grid.setFocus(); QTest.keyClick(w.grid, Qt.Key_Left); QTest.keyClick(w.grid, Qt.Key_Left)
click(9, S); expect("стрелки, затем Shift+клик", R(6, 9))
fresh(); click(1); w.resize(1000, 800); QTest.qWait(100); click(9, S); expect("Shift после изменения окна", R(1, 9))
w.resize(1300, 800); QTest.qWait(100)
fresh(); click(1); click(3, C); click(6, S); expect("Ctrl, затем Shift: диапазон от последней", R(3, 6))
fresh(); click(1, circle=True); click(3, circle=True); click(6, S, circle=True)
expect("Shift+кружок не сбрасывает остальные", [1] + R(3, 6))
fresh(); click(2); click(4, S); QTest.keyClick(w.grid, Qt.Key_Left, S); expect("Shift+стрелка назад сужает", R(2, 3))
drags = []
w.start_drag = lambda: drags.append(sorted(a.name for a in w.selected_assets()))
fresh(); click(1); click(3, S); wobble(2, N, 30)
if not drags or len(drags[0]) != 3:
    bad.append("drag"); print("ПЛОХО перетаскивание выбранных:", drags)
for name, mod in (("Shift", S), ("Ctrl", C), ("Ctrl+Shift", S | C)):      # с клавишами — только выделение
    for row in (2, 6):                                                  # выбранная и невыбранная плитка
        fresh(); click(1); click(3, S); drags.clear(); wobble(row, mod, 60)
        if drags:
            bad.append(name); print(f"ПЛОХО {name}: началось перетаскивание с плитки {row}")
        if mod == S:
            expect(f"Shift с протяжкой, плитка {row}", R(1, row))
fresh(); click(1); click(3, S); drags.clear(); wobble(2, N, 60)
print("перетаскивание без клавиш начинается:", bool(drags))
if not drags:
    bad.append("drag")
opened = []
w.open_asset = opened.append
fresh(); click(1)
for _ in range(2):
    QTest.mouseClick(w.grid.viewport(), Qt.LeftButton, C, w.grid.visualRect(w.model.index(5)).center())
QTest.mouseDClick(w.grid.viewport(), Qt.LeftButton, C, w.grid.visualRect(w.model.index(7)).center())
QTest.qWait(20)
if opened:
    bad.append("Ctrl"); print("ПЛОХО быстрые Ctrl+клики открывают файл")
gap = w.grid.visualRect(w.model.index(1))
fresh(); click(1); click(3, C)
QTest.mouseClick(w.grid.viewport(), Qt.LeftButton, C, QPoint(gap.right(), gap.center().y())); QTest.qWait(20)
print("Ctrl+клик у края плитки 1:", sorted(i.row() for i in w.grid.selectionModel().selectedIndexes()))
print("ok" if not bad else f"ошибок: {len(bad)}")
sys.stdout.flush()
os._exit(1 if bad else 0)
