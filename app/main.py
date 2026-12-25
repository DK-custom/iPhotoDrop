"""iPhone Фото — просмотр и копирование фото/видео с iPhone на ПК (через службы Apple, AFC)."""
from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if __name__ == "__main__" and len(sys.argv) > 3 and sys.argv[1] == "--rotate":   # до загрузки Qt — ради скорости
    from rotate import explorer_main
    sys.exit(explorer_main(int(sys.argv[2]), sys.argv[3:]))

from PySide6.QtCore import (QAbstractListModel, QEvent, QItemSelection, QItemSelectionModel, QModelIndex, QObject,
                            QPersistentModelIndex, QPointF, QRect, QRectF,
                            QSettings, QSize, Qt, QTimer, Signal)
from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtGui import (QAction, QColor, QDrag, QFont, QGuiApplication, QIcon, QImage, QKeySequence, QTransform,
                           QPainter, QPainterPath, QPalette, QPen, QPixmap)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem, QMainWindow,
                               QMessageBox, QProgressBar, QPushButton, QSizePolicy, QSlider, QSplitter, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

from device import Cancelled, Device, ensure_apple_autostart, friendly_error, usbmuxd_up  # noqa: E402
import update  # noqa: E402
from frames import STEPS, VideoFrames  # noqa: E402
from rotate import can_rotate, rotate_file  # noqa: E402
from library import Asset, Manifest, model_info, month_label, target_path  # noqa: E402

APP = "iPhotoDrop"
BASE = getattr(sys, "_MEIPASS", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
ICON = os.path.join(BASE, "assets", "icon.ico")
THUMB_LRU = 1500
SETTINGS_APP = "iPhoneФото"     # тесты подменяют, чтобы не трогать настройки пользователя

LIGHT = dict(bg="#f5f5f7", panel="#ffffff", side="#ececf0", text="#1d1d1f", sub="#6e6e73", line="#d8d8dd",
             accent="#0a84ff", hover="#e3e3e8", cell="#e5e5ea", ok="#30a46c")
DARK = dict(bg="#1c1c1e", panel="#242426", side="#2a2a2d", text="#f2f2f7", sub="#9a9aa0", line="#3a3a3c",
            accent="#0a84ff", hover="#343437", cell="#2f2f32", ok="#3fbf7f")


def fmt_size(n: float) -> str:
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if n < 1024 or unit == "ГБ":
            return f"{n:.0f} {unit}" if unit in ("Б", "КБ") else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def decode_pil(data: bytes, max_side: int = 0):
    """Декодирование в фоновом потоке — только Pillow, никаких объектов Qt
    (Qt-декодер вне GUI-потока взаимно блокировался с GIL и вешал окно).
    Возвращает (ширина, высота, RGBA-байты) или None."""
    try:
        from PIL import Image, ImageOps
        import pillow_heif
        pillow_heif.register_heif_opener()
        pil = Image.open(io.BytesIO(data))
        if max_side and pil.format == "JPEG":
            pil.draft("RGB", (max_side, max_side))       # быстрое уменьшение при чтении JPEG
        pil = ImageOps.exif_transpose(pil)
        if max_side:
            pil.thumbnail((max_side, max_side))
        pil = pil.convert("RGBA")
        return pil.width, pil.height, pil.tobytes("raw", "RGBA")
    except Exception:
        return None


def rgba_to_qimage(t) -> QImage:
    """Только в GUI-потоке."""
    if not t:
        return QImage()
    w, h, raw = t
    return QImage(raw, w, h, 4 * w, QImage.Format_RGBA8888).copy()


class Bridge(QObject):
    """Сигналы из потока устройства в GUI."""
    connected = Signal(dict)
    connect_failed = Signal(str)
    assets_loaded = Signal(list)
    list_progress = Signal(int, int)
    thumb = Signal(str, object)      # bytes (JPEG) | (w, h, rgba) | None
    preview = Signal(int, object)    # (w, h, rgba) | None
    frame = Signal(int, int, object)  # токен, шаг, (w, h, rgba) | None
    export_progress = Signal(int, int, object, float)   # файл i, всего, asset|None, байт
    export_done = Signal(int, str)
    opened = Signal(str)
    lost = Signal(str)


# ---------------- модель и отрисовка сетки ----------------
class AssetModel(QAbstractListModel):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        self.items: list[Asset] = []
        self.thumbs: OrderedDict[str, QPixmap] = OrderedDict()
        self.pending: set[str] = set()
        self.row_of: dict[str, int] = {}

    def set_items(self, items):
        self.beginResetModel()
        self.items = items
        self.row_of = {a.key: i for i, a in enumerate(items)}
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def flags(self, index):
        # без ItemIsDragEnabled Qt не начинает перетаскивание в Проводник
        return Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsDragEnabled if index.isValid() else Qt.NoItemFlags

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        a = self.items[index.row()]
        if role == Qt.UserRole:
            return a
        if role == Qt.DisplayRole:
            return a.name
        if role == Qt.ToolTipRole:
            return f"{a.name}\n{a.date:%d.%m.%Y %H:%M}\n{fmt_size(a.size)}" + ("\nуже скопирован" if a.done else "")
        if role == Qt.DecorationRole:
            pm = self.thumbs.get(a.key)
            if pm is not None:
                self.thumbs.move_to_end(a.key)
                q = self.win.rot.get(a.key)
                return pm.transformed(QTransform().rotate(90 * q)) if q else pm
            if a.key not in self.pending and self.win.device.afc is not None:
                self.pending.add(a.key)
                self.win.device.request_thumb_threadsafe(a, self.win.on_thumb_bytes)
            return None
        return None

    def put_thumb(self, key: str, img: QImage):
        self.pending.discard(key)
        if img.isNull():
            return
        side = 360
        img = img.scaled(side, side, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        self.thumbs[key] = QPixmap.fromImage(img)
        while len(self.thumbs) > THUMB_LRU:
            self.thumbs.popitem(last=False)
        row = self.row_of.get(key)
        if row is not None:
            idx = self.index(row)
            self.dataChanged.emit(idx, idx, [Qt.DecorationRole])

    def refresh_row(self, key: str):
        row = self.row_of.get(key)
        if row is not None:
            idx = self.index(row)
            self.dataChanged.emit(idx, idx)


class ThumbDelegate(QStyledItemDelegate):
    def __init__(self, win):
        super().__init__()
        self.win = win

    def sizeHint(self, option, index):
        s = self.win.cell
        return QSize(s, s)

    def paint(self, p: QPainter, option, index):
        c = self.win.colors
        a: Asset = index.data(Qt.UserRole)
        pm = index.data(Qt.DecorationRole)
        r = QRectF(option.rect).adjusted(3, 3, -3, -3)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        p.setClipPath(path)
        p.fillRect(r, QColor(c["cell"]))
        if pm is not None:
            src = QRectF(pm.rect())
            k = max(r.width() / src.width(), r.height() / src.height())
            w, h = r.width() / k, r.height() / k
            p.drawPixmap(r, pm, QRectF(src.center().x() - w / 2, src.center().y() - h / 2, w, h))
        else:
            p.setPen(QColor(c["sub"]))
            p.drawText(r, Qt.AlignCenter, "…")
        if a.done:
            p.fillRect(r, QColor(0, 0, 0, 90))
        p.setClipping(False)
        f = QFont(p.font())
        f.setPointSizeF(8.5)
        f.setBold(True)
        p.setFont(f)
        if a.is_video:
            p.fillRect(QRectF(r.left(), r.bottom() - 30, r.width(), 30), QColor(0, 0, 0, 70))
            text = fmt_size(a.size)
            tw = p.fontMetrics().horizontalAdvance(text)
            pill = QRectF(r.right() - tw - 40, r.bottom() - 25, tw + 35, 20)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 160))
            p.drawRoundedRect(pill, 10, 10)
            # значок видеокамеры
            p.setBrush(Qt.white)
            body = QRectF(pill.left() + 7, pill.top() + 6, 11, 8)
            p.drawRoundedRect(body, 2, 2)
            lens = QPainterPath()
            lens.moveTo(body.right() + 1, body.center().y())
            lens.lineTo(body.right() + 6, body.top())
            lens.lineTo(body.right() + 6, body.bottom())
            lens.closeSubpath()
            p.drawPath(lens)
            p.setPen(Qt.white)
            p.drawText(QRectF(pill.left() + 26, pill.top(), tw + 6, pill.height()), Qt.AlignVCenter, text)
        if a.done:
            badge = QRectF(r.left() + 5, r.bottom() - 22, 18, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c["ok"]))
            p.drawEllipse(badge)
            p.setPen(Qt.white)
            p.drawText(badge, Qt.AlignCenter, "✓")
        dot = check_rect(option.rect)
        if option.state & QStyle.State_Selected:
            p.setPen(QPen(QColor(c["accent"]), 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), 6, 6)
            p.setPen(QPen(Qt.white, 1.5))
            p.setBrush(QColor(c["accent"]))
            p.drawEllipse(dot)
            p.setPen(Qt.white)
            p.drawText(dot, Qt.AlignCenter, "✓")
        else:   # пустой кружок-галочка: клик по нему отмечает файл
            hover = bool(option.state & QStyle.State_MouseOver)
            p.setPen(QPen(QColor(255, 255, 255, 255 if hover else 200), 1.8))
            p.setBrush(QColor(0, 0, 0, 90 if hover else 50))
            p.drawEllipse(dot)
        p.restore()


def dlog(msg: str) -> None:
    """Журнал перетаскивания: %LOCALAPPDATA%\\iPhoneImport\\drag.log"""
    try:
        path = os.path.join(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()), "iPhoneImport", "drag.log")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except OSError:
        pass


class MonthDelegate(QStyledItemDelegate):
    """Строка месяца: название слева, числа фото и видео — колонками по правому краю."""
    COL_PHOTO, COL_VIDEO, GAP = 64, 62, 18

    def __init__(self, win):
        super().__init__()
        self.win = win

    def paint(self, p, option, index):
        super().paint(p, option, index)
        counts = index.data(Qt.UserRole + 1)
        if not counts:
            return
        photos, videos = counts
        c = self.win.colors
        selected = bool(option.state & QStyle.State_Selected)
        r = option.rect.adjusted(0, 0, -10, 0)
        p.save()
        p.setPen(QColor("white") if selected else QColor(c["sub"]))
        kind = self.win.kind.checkedId()
        cols = []                               # (текст, ширина) справа налево
        if kind in (0, 2):
            cols.append((f"{videos} видео" if videos else "", self.COL_VIDEO))
        if kind in (0, 1):
            cols.append((f"{photos} фото" if photos else "", self.COL_PHOTO))
        right = r.right()
        both = len(cols) == 2
        for i, (text, w) in enumerate(cols):
            # при двух колонках видео прижато влево к разделителю, фото — вправо: «61 фото | 4 видео»
            align = (Qt.AlignLeft if both and i == 0 else Qt.AlignRight) | Qt.AlignVCenter
            p.drawText(QRect(right - w, r.top(), w, r.height()), align, text)
            right -= w + self.GAP
            if both and i == 0 and photos and videos:          # разделитель — тонкая линия по центру зазора
                x = right + self.GAP // 2
                p.drawLine(x, r.center().y() - 6, x, r.center().y() + 6)
        p.restore()


class StatusText:
    """Сообщения в правой части строки статуса (папка слева не скрывается)."""

    def __init__(self, label: QLabel):
        self.label = label
        self.timer = QTimer(label, singleShot=True, timeout=lambda: label.setText(""))

    def showMessage(self, text: str, timeout: int = 0):
        self.label.setText(text)
        self.timer.stop()
        if timeout:
            self.timer.start(timeout)

    def currentMessage(self) -> str:
        return self.label.text()


class GridView(QListView):
    """Сетка, из которой можно перетащить выбранное в окно Проводника или на рабочий стол."""

    def __init__(self, win):
        super().__init__(objectName="grid")
        self.win = win
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.anchor = QPersistentModelIndex()      # от неё считается диапазон Shift; после смены списка недействительна

    def select_range(self, idx: QModelIndex, add: bool = False):
        """Как в Проводнике: от последней плитки, выбранной без Shift, до idx; add — остальные не сбрасываются."""
        if not self.anchor.isValid():
            self.anchor = QPersistentModelIndex(self.currentIndex() if self.currentIndex().isValid() else idx)
        a, b = sorted((self.anchor.row(), idx.row()))
        sm = self.selectionModel()
        sm.select(QItemSelection(self.model().index(a), self.model().index(b)),
                  QItemSelectionModel.Select if add else QItemSelectionModel.ClearAndSelect)
        sm.setCurrentIndex(idx, QItemSelectionModel.NoUpdate)

    def toggle(self, idx: QModelIndex):
        sm = self.selectionModel()
        sm.select(idx, QItemSelectionModel.Toggle)
        sm.setCurrentIndex(idx, QItemSelectionModel.NoUpdate)
        self.anchor = QPersistentModelIndex(idx)

    NAV = {Qt.Key_Left: QAbstractItemView.MoveLeft, Qt.Key_Right: QAbstractItemView.MoveRight,
           Qt.Key_Up: QAbstractItemView.MoveUp, Qt.Key_Down: QAbstractItemView.MoveDown,
           Qt.Key_Home: QAbstractItemView.MoveHome, Qt.Key_End: QAbstractItemView.MoveEnd,
           Qt.Key_PageUp: QAbstractItemView.MovePageUp, Qt.Key_PageDown: QAbstractItemView.MovePageDown}

    def keyPressEvent(self, e):
        move = self.NAV.get(e.key())
        if move is not None and e.modifiers() & Qt.ShiftModifier:
            idx = self.moveCursor(move, e.modifiers())
            if idx.isValid():
                self.select_range(idx, bool(e.modifiers() & Qt.ControlModifier))
            return
        super().keyPressEvent(e)
        if move is not None:
            self.anchor = QPersistentModelIndex(self.currentIndex())

    def startDrag(self, actions):
        self.win.start_drag()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.win.fit_cells()


def explorer_folders() -> list[str]:
    """Папки открытых окон Проводника и рабочий стол — куда могли бросить файлы."""
    folders = [os.path.join(os.path.expanduser("~"), "Desktop"),
               os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop")]
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        for w in win32com.client.Dispatch("Shell.Application").Windows():
            try:
                folders.append(w.Document.Folder.Self.Path)
            except Exception:
                pass
    except Exception:
        pass
    try:
        from win32com.shell import shell, shellcon
        folders.insert(0, shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0))
    except Exception:
        pass
    return [f for f in dict.fromkeys(folders) if f and os.path.isdir(f)]


def find_marker(name: str) -> str | None:
    for folder in explorer_folders():
        if os.path.exists(os.path.join(folder, name)):
            return folder
        try:   # бросили на значок папки внутри окна
            for sub in os.scandir(folder):
                if sub.is_dir() and os.path.exists(os.path.join(sub.path, name)):
                    return sub.path
        except OSError:
            pass
    return None


def check_rect(cell: QRect) -> QRectF:
    r = QRectF(cell).adjusted(3, 3, -3, -3)
    return QRectF(r.right() - 26, r.top() + 6, 20, 20)


class CheckClicks(QObject):
    """Кружок отмечает/снимает файл, не сбрасывая остальные; Ctrl и Shift + клик — как в Проводнике.
    Клики с Ctrl/Shift обрабатываем сами: Qt при малейшем сдвиге мыши сбрасывал выбор или начинал перетаскивание."""

    def __init__(self, view: QListView):
        super().__init__(view)
        self.view = view
        self.press = None
        self.own = False
        view.viewport().installEventFilter(self)
        view.viewport().setMouseTracking(True)

    def eventFilter(self, obj, e):
        if e.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) and e.button() == Qt.LeftButton:
            pos = e.position().toPoint()
            idx = self.view.indexAt(pos)
            circle = idx.isValid() and check_rect(self.view.visualRect(idx)).adjusted(-6, -6, 6, 6).contains(pos)
            shift, ctrl = bool(e.modifiers() & Qt.ShiftModifier), bool(e.modifiers() & Qt.ControlModifier)
            self.press = None
            self.own = idx.isValid() and (circle or shift or ctrl)      # до отпускания кнопки Qt клик не видит
            if self.own:
                self.view.setFocus(Qt.MouseFocusReason)
                if shift:
                    self.view.select_range(idx, add=ctrl or circle)
                else:
                    self.view.toggle(idx)
                return True
            if idx.isValid():
                self.view.anchor = QPersistentModelIndex(idx)
            # обычный клик по уже выбранной плитке — снять с неё выбор (после отпускания, чтобы не мешать перетаскиванию)
            if idx.isValid() and e.type() == QEvent.MouseButtonPress and not e.modifiers()                     and self.view.selectionModel().isSelected(idx):
                self.press = (idx, pos, self.view.selectionModel().selection())
        elif self.own and e.type() == QEvent.MouseMove and e.buttons() & Qt.LeftButton:
            return True
        elif self.own and e.type() == QEvent.MouseButtonRelease and e.button() == Qt.LeftButton:
            self.own = False
            return True
        elif e.type() == QEvent.MouseButtonRelease and e.button() == Qt.LeftButton and getattr(self, "press", None):
            idx, pos, sel = self.press
            self.press = None
            moved = (e.position().toPoint() - pos).manhattanLength() >= QApplication.startDragDistance()
            if not moved and self.view.indexAt(e.position().toPoint()) == idx:
                def after():
                    sm = self.view.selectionModel()
                    sm.select(sel, QItemSelectionModel.ClearAndSelect)
                    sm.select(idx, QItemSelectionModel.Deselect)
                    sm.setCurrentIndex(idx, QItemSelectionModel.NoUpdate)
                QTimer.singleShot(0, after)
        return False


def phone_pixmap(kind: str, color: str, h: int = 46, dpr: float = 1.0) -> QPixmap:
    """Силуэт передней панели: корпус, вырез экрана и «чёлка» / Dynamic Island / кнопка «Домой»."""
    w = h * (0.70 if kind == "pad" else 0.5)
    pm = QPixmap(int((w + 2) * dpr), int((h + 2) * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    col = QColor(color)
    body = QRectF(1, 1, w, h)
    home = kind in ("home", "pad")
    p.setBrush(col)
    p.drawRoundedRect(body, w * (0.16 if home else 0.22), w * (0.16 if home else 0.22))
    b = w * 0.07                                   # рамка вокруг экрана
    top = bot = h * 0.13 if kind == "home" else (h * 0.06 if kind == "pad" else b)
    scr = body.adjusted(b, top, -b, -bot)
    p.setCompositionMode(QPainter.CompositionMode_Clear)
    p.drawRoundedRect(scr, 0 if home else w * 0.15, 0 if home else w * 0.15)
    if kind == "home":                             # кнопка «Домой» — кольцо
        c = QPointF(body.center().x(), body.bottom() - top / 2)
        p.drawEllipse(c, top * 0.32, top * 0.32)
        p.drawRoundedRect(QRectF(body.center().x() - w * 0.12, body.top() + top * 0.42, w * 0.24, top * 0.16), 1, 1)
    p.setCompositionMode(QPainter.CompositionMode_SourceOver)
    p.setBrush(col)
    if kind == "home":
        p.drawEllipse(c, top * 0.2, top * 0.2)
    elif kind == "notch":
        p.drawRoundedRect(QRectF(body.center().x() - w * 0.24, scr.top() - 1, w * 0.48, h * 0.045), w * 0.06, w * 0.06)
    elif kind == "island":
        p.drawRoundedRect(QRectF(body.center().x() - w * 0.16, scr.top() + h * 0.02, w * 0.32, h * 0.045), h * 0.0225, h * 0.0225)
    p.end()
    return pm


def remove_soon(path: str, tries: int = 40) -> None:
    """Удалить файл; если он ещё занят (Проводник дописывает) — повторять каждые 0,25 с до 10 с."""
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError:
        if tries > 0:
            QTimer.singleShot(250, lambda: remove_soon(path, tries - 1))


def cleanup_temp() -> None:
    """Временные копии кнопки «Открыть» и забытые метки перетаскивания."""
    root = os.path.join(tempfile.gettempdir(), "iPhoneImport")
    for d in (root, os.path.join(root, "drop")):
        for n in (os.listdir(d) if os.path.isdir(d) else []):
            path = os.path.join(d, n)
            if os.path.isfile(path):
                try:
                    os.remove(path)
                except OSError:       # открыт в просмотрщике — удалим при следующем запуске
                    pass


# ---------------- окно ----------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("iPhoneImport", SETTINGS_APP)
        self.device = Device()
        self.bridge = Bridge()
        self.pool = ThreadPoolExecutor(2)
        self.frame_pool = ThreadPoolExecutor(1)     # кадры видео: один поток, устаревшие запросы пропускаются
        self.frame_req = None
        self.frames = None                          # (ключ файла, VideoFrames) — только в frame_pool
        self.frame_cache: dict[int, tuple] = {}     # шаг → кадр текущего видео
        self.assets: list[Asset] = []
        self.manifest: Manifest | None = None
        self.dest = self.settings.value("dest", os.path.join(os.path.expanduser("~"), "Pictures", "iPhone"))
        self.cell = int(self.settings.value("cell", 150))
        self.state = "idle"            # idle | connecting | loading | ready
        self.cancel_export = False
        self.exporting = False
        self.rot: dict[str, int] = {}        # ключ файла → четверти по часовой; применяется к копии
        self.autostart_fixed = ensure_apple_autostart()   # служба Apple должна стартовать с Windows
        cleanup_temp()
        self.preview_token = 0
        self.month = None
        dark = QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        self.colors = DARK if dark else LIGHT

        self.setWindowTitle(APP)
        self.setMinimumHeight(560)       # минимальную ширину Qt считает по панелям — кнопки не сжимаются
        geo = self.settings.value("geometry")
        if not (geo and self.restoreGeometry(geo)):
            area = QGuiApplication.primaryScreen().availableGeometry()
            w, h = min(1360, int(area.width() * 0.85)), min(860, int(area.height() * 0.85))
            self.setGeometry(area.x() + (area.width() - w) // 2, area.y() + (area.height() - h) // 2, w, h)
        self._build()
        self._wire()
        self.apply_style()
        self.show_empty("Подключение к iPhone…")
        self.timer = QTimer(self, interval=2500, timeout=self.tick)
        self.timer.start()
        QTimer.singleShot(50, self.tick)

    # ----- построение интерфейса -----
    def _build(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # боковая панель
        side = QFrame(objectName="side")
        side.setFixedWidth(272)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 16, 14, 14)
        sl.setSpacing(8)
        card = QFrame(objectName="card")
        cl = QHBoxLayout(card)
        cl.setContentsMargins(12, 10, 12, 10)
        self.dev_icon = QLabel(objectName="devIcon")
        self.set_dev_icon("island", False)
        cl.addWidget(self.dev_icon)
        box = QVBoxLayout()
        box.setSpacing(0)
        self.dev_name = QLabel("Нет устройства", objectName="devName")
        self.dev_sub = QLabel("", objectName="sub", wordWrap=True)
        box.addWidget(self.dev_name)
        box.addWidget(self.dev_sub)
        cl.addLayout(box, 1)
        sl.addWidget(card)
        sl.addSpacing(6)
        sl.addWidget(QLabel("МЕДИАТЕКА", objectName="section"))
        self.months = QListWidget(objectName="months")
        self.months.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.months.setItemDelegate(MonthDelegate(self))
        sl.addWidget(self.months, 1)
        outer.addWidget(side)

        # центр
        center = QWidget()
        vl = QVBoxLayout(center)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)

        top = QFrame(objectName="toolbar")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(16, 10, 16, 10)
        heads = QVBoxLayout()
        heads.setSpacing(0)
        self.title = QLabel("Все фото и видео", objectName="title")
        self.count = QLabel("", objectName="sub")
        heads.addWidget(self.title)
        heads.addWidget(self.count)
        tl.addLayout(heads, 1)
        self.kind = QButtonGroup(self)
        seg = QFrame(objectName="seg")
        sgl = QHBoxLayout(seg)
        sgl.setContentsMargins(2, 2, 2, 2)
        sgl.setSpacing(0)
        for i, text in enumerate(("Все", "Фото", "Видео")):
            b = QPushButton(text, checkable=True, objectName="segBtn")
            b.setChecked(i == 0)
            self.kind.addButton(b, i)
            sgl.addWidget(b)
        tl.addWidget(seg)
        self.btn_all = QPushButton("Выбрать все", objectName="flat")
        self.btn_none = QPushButton("Снять", objectName="flat")
        tl.addWidget(self.btn_all)
        tl.addWidget(self.btn_none)
        tl.addSpacing(6)
        self.only_new = QCheckBox("Только новые")
        self.only_new.setChecked(self.settings.value("only_new", "false") == "true")
        tl.addWidget(self.only_new)
        tl.addSpacing(10)
        self.zoom = QSlider(Qt.Horizontal, minimum=90, maximum=280, value=self.cell)
        self.zoom.setFixedWidth(90)
        self.zoom.setToolTip("Размер миниатюр")
        tl.addWidget(self.zoom)
        self.btn_refresh = QPushButton("⟳", objectName="flat")
        self.btn_refresh.setToolTip("Обновить список с iPhone")
        tl.addWidget(self.btn_refresh)
        vl.addWidget(top)

        self.split = QSplitter(Qt.Horizontal)
        self.grid = GridView(self)
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        # setMovement(Static) в Qt выключает перетаскивание — включаем обратно (наружу, в Проводник)
        self.grid.setDragEnabled(True)
        self.grid.setDragDropMode(QAbstractItemView.DragOnly)
        self.grid.setUniformItemSizes(True)
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.grid.verticalScrollBar().setSingleStep(40)
        self.grid.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)   # ширина не прыгает при появлении полосы
        self.grid.setSpacing(0)
        self.grid.setLayoutMode(QListView.Batched)
        self.grid.setBatchSize(400)
        self.model = AssetModel(self)
        self.grid.setModel(self.model)
        self.grid.setItemDelegate(ThumbDelegate(self))
        self.grid.setGridSize(QSize(self.cell, self.cell))
        self.checks = CheckClicks(self.grid)

        self.empty = QLabel("", objectName="empty", alignment=Qt.AlignCenter, wordWrap=True)
        stack = QWidget()
        stl = QVBoxLayout(stack)
        stl.setContentsMargins(8, 8, 0, 0)
        stl.addWidget(self.grid)
        stl.addWidget(self.empty)
        self.split.addWidget(stack)

        # просмотр
        pv = QFrame(objectName="preview")
        pl = QVBoxLayout(pv)
        pl.setContentsMargins(16, 16, 16, 16)
        pl.setSpacing(8)
        self.pv_img = QLabel(alignment=Qt.AlignCenter, objectName="pvImg")
        self.pv_img.setMinimumSize(220, 220)
        pv.setMaximumWidth(380)
        pl.addWidget(self.pv_img, 1)
        self.pv_seek = QSlider(Qt.Horizontal, minimum=0, maximum=STEPS, pageStep=1)
        self.pv_seek.setToolTip("Кадры видео — чтобы понять ориентацию")
        pl.addWidget(self.pv_seek)
        self.pv_name = QLabel("", objectName="pvName", wordWrap=True)
        self.pv_info = QLabel("", objectName="sub", wordWrap=True)
        self.pv_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        pl.addWidget(self.pv_name)
        pl.addWidget(self.pv_info)
        row = QHBoxLayout()
        self.btn_open = QPushButton("Открыть", objectName="flat")
        self.btn_open.setToolTip("Скачать во временную папку и открыть в программе по умолчанию")
        row.addWidget(self.btn_open)
        self.btn_rot_l = QPushButton("↶", objectName="flat", toolTip="Повернуть влево (Ctrl+Shift+R) — применится к копии")
        self.btn_rot_r = QPushButton("↷", objectName="flat", toolTip="Повернуть вправо (Ctrl+R) — применится к копии")
        for b in (self.btn_rot_l, self.btn_rot_r):
            b.setStyleSheet("font-size:17pt; padding:0px 6px;")   # общий стиль кнопок задаёт мелкий шрифт
            b.setFixedWidth(44)
            row.addWidget(b)
        row.addStretch(1)
        pl.addLayout(row)
        self.split.addWidget(pv)
        self.split.setStretchFactor(0, 1)
        self.split.setSizes([980, 340])
        vl.addWidget(self.split, 1)

        # нижняя панель
        bottom = QFrame(objectName="bottom")
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(16, 10, 16, 10)
        self.sel_label = QLabel("", objectName="selInfo")
        bl.addWidget(self.sel_label, 1)
        self.progress = QProgressBar(textVisible=True, minimumWidth=280, maximumWidth=440, fixedHeight=20, format="%p%")
        self.progress.hide()
        bl.addWidget(self.progress)
        self.btn_cancel = QPushButton("Отмена", objectName="flat")
        self.btn_cancel.hide()
        bl.addWidget(self.btn_cancel)
        self.btn_export_new = QPushButton("Экспорт новых", objectName="flat")
        self.btn_export = QPushButton("Экспорт выбранных", objectName="primary")
        bl.addWidget(self.btn_export_new)
        bl.addWidget(self.btn_export)
        vl.addWidget(bottom)
        outer.addWidget(center, 1)

        # при узком окне сжимаются надписи, а не кнопки
        for b in top.findChildren(QPushButton) + bottom.findChildren(QPushButton) + [self.only_new, seg]:
            b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        for lab in (self.title, self.count, self.sel_label):
            lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            lab.setMinimumWidth(40)
        # строка статуса во всю ширину окна: папка назначения всегда видна, справа — сообщения
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(10, 2, 6, 2)
        rl.setSpacing(6)
        rl.addWidget(QLabel("📁 Папка:", objectName="sub"))
        self.dest_label = QLabel("", objectName="dest")
        self.dest_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.dest_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        rl.addWidget(self.dest_label, 1)
        self.btn_dest = QPushButton("Изменить…", objectName="link")
        self.btn_show = QPushButton("Открыть папку", objectName="link")
        rl.addWidget(self.btn_dest)
        rl.addWidget(self.btn_show)
        sb.addWidget(row, 1)
        self.msg = QLabel("", objectName="sub")
        sb.addPermanentWidget(self.msg)
        self.status = StatusText(self.msg)
        self.update_dest_label()
        self.update_selection()
        self.show_preview(None)

    def _wire(self):
        b = self.bridge
        b.connected.connect(self.on_connected)
        b.connect_failed.connect(self.on_connect_failed)
        b.assets_loaded.connect(self.on_assets)
        b.list_progress.connect(lambda d, t: self.show_empty(f"Читаю список файлов… {d} из {t}"))
        b.thumb.connect(self.on_thumb)
        b.preview.connect(self.on_preview_image)
        b.frame.connect(self.on_frame)
        self.pv_seek.valueChanged.connect(self.seek_frame)
        b.export_progress.connect(self.on_export_progress)
        b.export_done.connect(self.on_export_done)
        b.opened.connect(lambda path: (self.status.showMessage(""), os.startfile(path)))
        b.lost.connect(self.on_lost)
        self.months.currentRowChanged.connect(self.on_month)
        self.kind.idClicked.connect(lambda _: self.refresh_view())
        self.only_new.toggled.connect(self.on_only_new)
        self.zoom.valueChanged.connect(self.on_zoom)
        self.btn_refresh.clicked.connect(self.reload)
        self.btn_all.clicked.connect(self.grid.selectAll)
        self.btn_none.clicked.connect(self.grid.clearSelection)
        self.grid.selectionModel().selectionChanged.connect(lambda *_: self.update_selection())
        self.grid.selectionModel().currentChanged.connect(lambda cur, _: self.show_preview(cur.data(Qt.UserRole)))
        self.grid.doubleClicked.connect(lambda idx: self.open_asset(idx.data(Qt.UserRole)))
        self.btn_open.clicked.connect(lambda: self.open_asset(self.current_asset()))
        self.btn_dest.clicked.connect(self.choose_dest)
        self.btn_show.clicked.connect(self.show_dest)
        self.btn_export.clicked.connect(lambda: self.export(self.selected_assets()))
        self.btn_export_new.clicked.connect(lambda: self.export([a for a in self.assets if not a.done]))
        self.btn_cancel.clicked.connect(self.on_cancel)
        sel_all = QAction(self, shortcut=QKeySequence.SelectAll, triggered=self.grid.selectAll)
        copy = QAction("Копировать — затем Ctrl+V в папку Проводника", self, shortcut=QKeySequence.Copy,
                       triggered=self.copy_to_clipboard)
        export_sel = QAction("Экспорт выбранных в папку назначения", self,
                             triggered=lambda: self.export(self.assets_for_transfer()))
        rot_r = QAction("Повернуть вправо", self, shortcut=QKeySequence("Ctrl+R"), triggered=lambda: self.rotate_selected(1))
        rot_l = QAction("Повернуть влево", self, shortcut=QKeySequence("Ctrl+Shift+R"), triggered=lambda: self.rotate_selected(3))
        sep = QAction(self)
        sep.setSeparator(True)
        self.btn_rot_r.clicked.connect(rot_r.trigger)
        self.btn_rot_l.clicked.connect(rot_l.trigger)
        self.addActions([sel_all, copy, rot_r, rot_l])
        self.grid.setContextMenuPolicy(Qt.ActionsContextMenu)
        self.grid.addActions([copy, export_sel, sep, rot_l, rot_r])
        self._clip = None
        self._clip_timer = QTimer(self, timeout=self._clip_tick)
        QApplication.clipboard().dataChanged.connect(self._clip_changed)

    def apply_style(self):
        c = self.colors
        pal = QApplication.palette()
        pal.setColor(QPalette.Highlight, QColor(c["accent"]))
        pal.setColor(QPalette.Accent, QColor(c["accent"]))
        QApplication.setPalette(pal)
        self.setStyleSheet(f"""
            QWidget#root, QMainWindow {{ background:{c['bg']}; color:{c['text']}; }}
            QWidget {{ font-family:'Segoe UI Variable Text','Segoe UI'; font-size:10pt; color:{c['text']}; }}
            QFrame#side {{ background:{c['side']}; border-right:1px solid {c['line']}; }}
            QFrame#card {{ background:{c['panel']}; border-radius:10px; }}
            
            QLabel#devName {{ font-weight:600; font-size:11pt; }}
            QLabel#sub {{ color:{c['sub']}; }}
            QLabel#section {{ color:{c['sub']}; font-size:8.5pt; font-weight:600; padding-left:4px; }}
            QLabel#title {{ font-size:15pt; font-weight:600; }}
            QLabel#empty {{ color:{c['sub']}; font-size:13pt; }}
            QLabel#pvName {{ font-weight:600; font-size:11pt; }}
            QLabel#dest {{ color:{c['text']}; }}
            QFrame#toolbar, QFrame#bottom {{ background:{c['panel']}; }}
            QFrame#toolbar {{ border-bottom:1px solid {c['line']}; }}
            QFrame#bottom {{ border-top:1px solid {c['line']}; }}
            QFrame#preview {{ background:{c['panel']}; border-left:1px solid {c['line']}; }}
            QListView#grid {{ background:{c['bg']}; border:none; }}
            QListWidget#months {{ background:transparent; border:none; outline:0; }}
            QListWidget#months::item {{ padding:7px 8px; border-radius:6px; }}
            QListWidget#months::item:hover {{ background:{c['hover']}; }}
            QListWidget#months::item:selected {{ background:{c['accent']}; color:white; }}
            QFrame#seg {{ background:{c['cell']}; border-radius:7px; }}
            QPushButton#segBtn {{ border:none; padding:4px 14px; border-radius:6px; background:transparent; }}
            QPushButton#segBtn:checked {{ background:{c['panel']}; font-weight:600; }}
            QPushButton#flat {{ border:1px solid {c['line']}; border-radius:7px; padding:5px 12px; background:{c['panel']}; }}
            QPushButton#flat:hover {{ background:{c['hover']}; }}
            QPushButton#primary {{ border:none; border-radius:7px; padding:6px 16px; background:{c['accent']}; color:white; font-weight:600; }}
            QPushButton#primary:disabled, QPushButton#flat:disabled {{ background:{c['cell']}; color:{c['sub']}; }}
            QProgressBar {{ background:{c['cell']}; border:none; border-radius:10px; color:{c['text']}; font-weight:600; text-align:center; }}
            QProgressBar::chunk {{ background:{c['accent']}; border-radius:10px; }}
            QSplitter::handle {{ background:{c['line']}; width:1px; }}
            QStatusBar {{ background:{c['side']}; color:{c['sub']}; border-top:1px solid {c['line']}; min-height:28px; }}
            QStatusBar::item {{ border:none; }}
            QPushButton#link {{ border:none; background:transparent; color:{c['accent']}; padding:2px 6px; }}
            QPushButton#link:hover {{ text-decoration:underline; }}
            QLabel#selInfo {{ color:{c['text']}; }}
            QScrollBar:vertical {{ background:transparent; width:10px; }}
            QScrollBar::handle:vertical {{ background:{c['line']}; border-radius:5px; min-height:30px; }}
            QScrollBar::add-line, QScrollBar::sub-line {{ height:0; }}
        """)

    # ----- подключение -----
    def tick(self):
        if self.state == "idle":
            self.state = "connecting"
            fut = self.device.submit(self.device.connect())
            fut.add_done_callback(lambda f: self.bridge.connect_failed.emit(friendly_error(f.exception()))
                                  if f.exception() else self.bridge.connected.emit(f.result()))
        elif self.state == "ready" and not self.exporting:
            self.device.submit(self._check_alive())

    async def _check_alive(self):
        from pymobiledevice3 import usbmux
        try:
            devices = await usbmux.list_devices()
            if not any(d.serial == self.device.info.get("udid") for d in devices):
                self.bridge.lost.emit("iPhone отключён.")
        except Exception as e:
            self.bridge.lost.emit(friendly_error(e))

    def on_connect_failed(self, msg):
        self.state = "idle"
        if not usbmuxd_up():
            msg = ("Служба Apple не запущена. Она стартует при входе в Windows — выйдите из системы и войдите снова "
                   "(или откройте «Устройства Apple»).")
            if self.autostart_fixed:
                msg = "Автозапуск службы Apple был выключен — включил. " + msg
        self.dev_name.setText("Нет устройства")
        self.set_dev_icon("island", False)
        self.dev_sub.setText(msg)
        self.show_empty(msg)

    def set_dev_icon(self, kind, on):
        self.dev_icon.setPixmap(phone_pixmap(kind, self.colors["text" if on else "line"], 46,
                                             self.devicePixelRatioF()))

    def on_connected(self, info):
        self.state = "loading"
        name, kind = model_info(info["model"])
        self.set_dev_icon(kind, True)
        self.dev_name.setText(name)
        self.dev_sub.setText(f"{info['name']} · iOS {info['ios']}")
        self.reload()

    def on_lost(self, msg):
        if self.state != "ready":
            return
        self.state = "idle"
        self.device.submit(self.device.disconnect())
        self.assets = []
        self.model.set_items([])
        self.model.thumbs.clear()
        self.model.pending.clear()
        self.months.clear()
        self.dev_name.setText("Нет устройства")
        self.set_dev_icon("island", False)
        self.dev_sub.setText(msg)
        self.show_preview(None)
        self.show_empty(msg)

    def reload(self):
        if self.device.afc is None or self.exporting:
            return
        self.state = "loading"
        self.show_empty("Читаю список файлов…")
        fut = self.device.submit(self.device.list_assets(progress=lambda d, t: self.bridge.list_progress.emit(d, t)))

        def done(f):
            if f.exception():
                self.bridge.connect_failed.emit(friendly_error(f.exception()))
            else:
                self.bridge.assets_loaded.emit(f.result())
        fut.add_done_callback(done)

    def on_assets(self, assets):
        self.state = "ready"
        self.assets = assets
        self.load_manifest()
        self.fill_months()
        self.apply_filter()

    # ----- фильтры и месяцы -----
    def load_manifest(self):
        self.manifest = Manifest(self.dest)
        for a in self.assets:
            a.done = a.key in self.manifest

    def base_assets(self) -> list[Asset]:
        """Файлы с учётом фильтров «Все/Фото/Видео» и «Только новые», но без выбора месяца."""
        kind = self.kind.checkedId()
        only_new = self.only_new.isChecked()
        return [a for a in self.assets
                if (kind == 0 or (kind == 2) == a.is_video) and (not only_new or not a.done)]

    @staticmethod
    def counts_text(photos: int, videos: int) -> str:
        parts = ([f"{photos} фото"] if photos else []) + ([f"{videos} видео"] if videos else [])
        return " · ".join(parts) or "0"

    def fill_months(self):
        """Месяцы с числом фото/видео по текущему фильтру; пустые месяцы и годы скрываются."""
        keep = self.month
        base = self.base_assets()
        per: dict[str, list[int]] = {}
        for a in base:
            pv = per.setdefault(a.month, [0, 0])
            pv[1 if a.is_video else 0] += 1
        self.months.blockSignals(True)
        self.months.clear()
        kind = self.kind.checkedId()
        head = ("Все фото и видео", "Все фото", "Все видео")[kind] + (" (новые)" if self.only_new.isChecked() else "")
        photos = sum(p for p, _ in per.values())
        it = QListWidgetItem(f"{head}\n{self.counts_text(photos, len(base) - photos)}")
        it.setData(Qt.UserRole, None)
        self.months.addItem(it)
        year = None
        for m in sorted(per, reverse=True):
            y = m[:4]
            if y != year and m != "без даты":
                year = y
                hdr = QListWidgetItem(y)
                hdr.setFlags(Qt.NoItemFlags)
                f = hdr.font()
                f.setBold(True)
                hdr.setFont(f)
                self.months.addItem(hdr)
            it = QListWidgetItem(month_label(m).split(" ")[0])
            it.setData(Qt.UserRole, m)
            it.setData(Qt.UserRole + 1, tuple(per[m]))          # числа рисует MonthDelegate колонками
            it.setToolTip(f"{month_label(m)}: {self.counts_text(*per[m])}")
            self.months.addItem(it)
        row = 0
        if keep is not None:
            for i in range(self.months.count()):
                if self.months.item(i).data(Qt.UserRole) == keep:
                    row = i
        self.month = self.months.item(row).data(Qt.UserRole)   # месяц пропал из фильтра — показываем все
        self.months.setCurrentRow(row)
        self.months.blockSignals(False)

    def on_month(self, row):
        it = self.months.item(row)
        self.month = it.data(Qt.UserRole) if it else None
        self.apply_filter()

    def on_only_new(self, on):
        self.settings.setValue("only_new", "true" if on else "false")
        self.refresh_view()

    def refresh_view(self):
        self.fill_months()
        self.apply_filter()

    def apply_filter(self):
        items = [a for a in self.base_assets() if self.month is None or a.month == self.month]
        self.model.set_items(items)
        self.title.setText(month_label(self.month) if self.month else "Все фото и видео")
        photos = sum(1 for a in items if not a.is_video)
        self.count.setText(f"{photos} фото · {len(items) - photos} видео · {fmt_size(sum(a.size for a in items))}")
        if not self.assets:
            self.show_empty("На iPhone нет фото и видео.")
        elif not items:
            self.show_empty("Здесь пусто. Измените фильтр.")
        else:
            self.empty.hide()
            self.grid.show()
        self.update_selection()
        if items:
            self.grid.setCurrentIndex(self.model.index(0))
            self.grid.clearSelection()
        else:
            self.show_preview(None)

    def on_zoom(self, v):
        self.settings.setValue("cell", v)
        self.fit_cells()

    def fit_cells(self):
        """Плитки растягиваются так, чтобы целое число колонок заполняло ширину без пустоты справа.
        Ползунок задаёт желаемый размер, реальный подбирается под ширину."""
        width = self.grid.viewport().width() - 1
        if width <= 0:
            return
        cols = max(1, round(width / self.zoom.value()))
        cell = width // cols
        if cell != self.cell or self.grid.gridSize().width() != cell:
            self.cell = cell
            self.grid.setGridSize(QSize(cell, cell))
            self.grid.doItemsLayout()

    def show_empty(self, text):
        self.empty.setText(text)
        self.empty.show()
        self.grid.hide()

    # ----- миниатюры и просмотр -----
    def on_thumb_bytes(self, asset: Asset, data: bytes | None):
        """Вызывается в потоке устройства: только передаём байты, ничего из Qt здесь не создаём."""
        self.bridge.thumb.emit(asset.key, data)

    def on_thumb(self, key: str, data):
        """GUI-поток: готовые миниатюры iPhone (JPEG) декодирует Qt, остальное — Pillow в пуле."""
        if isinstance(data, bytes):
            img = QImage.fromData(data)
            if img.isNull():
                self._submit(lambda: self.bridge.thumb.emit(key, decode_pil(data, 400)))
                return
        else:
            img = rgba_to_qimage(data)
        self.model.put_thumb(key, img)

    def current_asset(self) -> Asset | None:
        return self.grid.currentIndex().data(Qt.UserRole)

    def show_preview(self, a: Asset | None):
        self.preview_token += 1
        self.frame_req = None
        self.frame_cache.clear()
        self.pv_seek.blockSignals(True)
        self.pv_seek.setValue(0)
        self.pv_seek.blockSignals(False)
        self.pv_seek.setVisible(a is not None and a.is_video)
        self.btn_open.setEnabled(a is not None)
        for b in (self.btn_rot_l, self.btn_rot_r):
            b.setEnabled(a is not None and can_rotate(a.name))
        if a is None:
            self.pv_img.setPixmap(QPixmap())
            self.pv_img.setText("Выберите фото")
            self.pv_name.setText("")
            self.pv_info.setText("")
            return
        self.pv_name.setText(a.name)
        info = [f"{a.date:%d.%m.%Y %H:%M}", fmt_size(a.size)]
        self.pv_info.setText("\n".join(info))
        pm = self.model.thumbs.get(a.key)
        self.pv_img.setText("" if pm else "…")
        self._set_preview_pixmap(pm)
        if self.device.afc is not None:
            token = self.preview_token
            # фото — оригинал; видео — его миниатюра с iPhone
            fut = self.device.submit(self.device.read(a.thumb_path if a.is_video else a.path))
            fut.add_done_callback(lambda f: None if f.exception() else self._submit(self._decode_preview, token, f.result()))

    def _submit(self, fn, *args):
        try:
            self.pool.submit(fn, *args)
        except RuntimeError:      # пул уже остановлен при закрытии окна
            pass

    def _decode_preview(self, token, data):
        if token == self.preview_token:
            self.bridge.preview.emit(token, decode_pil(data, 2400))

    def on_preview_image(self, token, t):
        if token == self.preview_token and t and self.frame_req is None:     # обложка не затирает выбранный кадр
            self._set_preview_pixmap(QPixmap.fromImage(rgba_to_qimage(t)))

    def seek_frame(self, step: int):
        """Ничего не грузим, пока ползунок не тронули; быстрые движения оставляют только последний запрос."""
        a = self.current_asset()
        if a is None or not a.is_video or self.device.afc is None:
            return
        self.frame_req = req = (self.preview_token, step, a)
        if step in self.frame_cache:
            self.on_frame(self.preview_token, step, self.frame_cache[step])
            return
        try:
            self.frame_pool.submit(self._load_frame, req)
        except RuntimeError:
            pass

    def _load_frame(self, req):
        token, step, a = req
        if req is not self.frame_req:
            return
        t = None
        try:
            if self.frames is None or self.frames[0] != a.key:
                if self.frames:
                    self.frames[1].close()
                self.frames = None
                self.frames = (a.key, VideoFrames(
                    lambda off, n: self.device.submit(self.device.read_range(a.path, off, n)).result(8), a.size))
            t = self.frames[1].at(step)
        except Exception as e:
            self.frames = None                      # после обрыва связи открыть заново
            dlog(f"кадр {a.name} {step}: {type(e).__name__} {e}")
        self.bridge.frame.emit(token, step, t)

    def on_frame(self, token, step, t):
        if token != self.preview_token:
            return
        if t:
            self.frame_cache[step] = t
        if self.frame_req and self.frame_req[1] == step:
            if t:
                self._set_preview_pixmap(QPixmap.fromImage(rgba_to_qimage(t)))
            else:
                self.status.showMessage("Не удалось показать кадр этого видео", 4000)

    def _set_preview_pixmap(self, pm):
        self._pv_pm = pm
        if pm:
            a = self.current_asset()
            q = self.rot.get(a.key) if a else None
            if q:
                pm = pm.transformed(QTransform().rotate(90 * q))
            self.pv_img.setPixmap(pm.scaled(self.pv_img.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self.update_dest_label)
        if getattr(self, "_pv_pm", None):
            QTimer.singleShot(0, lambda: self._set_preview_pixmap(self._pv_pm))

    def open_asset(self, a: Asset | None):
        if a is None or self.device.afc is None:
            return
        path = os.path.join(tempfile.gettempdir(), "iPhoneImport", a.name)
        if os.path.exists(path) and os.path.getsize(path) == a.size:
            os.startfile(path)
            return
        self.status.showMessage(f"Загружаю {a.name} ({fmt_size(a.size)})…")
        fut = self.device.submit(self.device.copy_file(a, path, lambda n: None, lambda: False))
        fut.add_done_callback(lambda f: self.bridge.opened.emit(path) if not f.exception() else None)

    def rotate_selected(self, q: int):
        assets = self.assets_for_transfer()
        ok = [a for a in assets if can_rotate(a.name)]
        for a in ok:
            v = (self.rot.get(a.key, 0) + q) % 4
            if v:
                self.rot[a.key] = v
            else:
                self.rot.pop(a.key, None)
            self.model.refresh_row(a.key)
        if getattr(self, "_pv_pm", None):
            self._set_preview_pixmap(self._pv_pm)
        if ok:
            self.status.showMessage(f"Повёрнуто: {len(ok)} — применится к копии, на iPhone файл не меняется", 6000)
        if len(ok) < len(assets):
            self.status.showMessage(f"Этот формат повернуть нельзя: {len(assets) - len(ok)} файл(ов)", 6000)

    # ----- выбор и экспорт -----
    def selected_assets(self) -> list[Asset]:
        rows = sorted(i.row() for i in self.grid.selectionModel().selectedIndexes())
        return [self.model.items[r] for r in rows]

    def update_selection(self):
        sel = self.selected_assets() if self.model.items else []
        new = [a for a in self.assets if not a.done]
        self.sel_label.setText(f"Выбрано: {len(sel)} · {fmt_size(sum(a.size for a in sel))}" if sel else
                               "Отметьте кружком на фото или Ctrl/Shift + клик")
        busy = self.exporting or self.state != "ready"
        self.btn_export.setEnabled(bool(sel) and not busy)
        self.btn_export_new.setEnabled(bool(new) and not busy)
        self.btn_export_new.setText(f"Экспорт новых ({len(new)})" if new else "Экспорт новых")

    def update_dest_label(self):
        fm = self.dest_label.fontMetrics()
        width = self.dest_label.width() if self.dest_label.width() > 100 else 500
        self.dest_label.setText(fm.elidedText(self.dest, Qt.ElideMiddle, width))
        self.dest_label.setToolTip(self.dest)

    def choose_dest(self):
        d = QFileDialog.getExistingDirectory(self, "Папка для фото с iPhone", self.dest)
        if d:
            self.dest = os.path.normpath(d)
            self.settings.setValue("dest", self.dest)
            self.update_dest_label()
            if self.assets:
                self.load_manifest()
                self.fill_months()
                self.apply_filter()

    def show_dest(self):
        os.makedirs(self.dest, exist_ok=True)
        os.startfile(self.dest)

    # ----- перетаскивание и Ctrl+C/Ctrl+V в Проводник -----
    def assets_for_transfer(self) -> list[Asset]:
        assets = self.selected_assets()
        cur = self.current_asset()
        if not assets and cur is not None:
            assets = [cur]
        return assets

    @staticmethod
    def make_marker(n: int) -> tuple[str, str]:
        """В Проводник уходит файл-метка; по тому, где он появился, узнаём папку назначения."""
        name = f"iPhone - {n} файл(ов) {int(time.time() * 1000) % 10**8}.iphonedrop"
        tmp = os.path.join(tempfile.gettempdir(), "iPhoneImport", "drop")
        os.makedirs(tmp, exist_ok=True)
        marker = os.path.join(tmp, name)
        with open(marker, "w", encoding="utf-8") as f:
            f.write("Копирование фото с iPhone. Файл удалится сам.\n")
        return name, marker

    @staticmethod
    def marker_mime(marker: str) -> QMimeData:
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(marker)])
        # Preferred DropEffect = COPY: Проводник вставит копию, а не переместит
        mime.setData('application/x-qt-windows-mime;value="Preferred DropEffect"', b"\x01\x00\x00\x00")
        return mime

    def copy_to_clipboard(self):
        assets = self.assets_for_transfer()
        if not assets or self.state != "ready":
            return
        self.stop_clip_watch()
        name, marker = self.make_marker(len(assets))
        self._clip = {"name": name, "marker": marker, "assets": assets, "until": time.time() + 600}
        QApplication.clipboard().setMimeData(self.marker_mime(marker))
        self._clip_timer.start(700)
        dlog(f"clipboard: {len(assets)} файлов, метка {marker}")
        self.status.showMessage(f"В буфере {len(assets)} файл(ов) с iPhone — вставьте в папку Проводника (Ctrl+V)", 15000)

    def _clip_tick(self):
        c = getattr(self, "_clip", None)
        if not c or time.time() > c["until"]:
            self.stop_clip_watch()
            return
        if self.exporting:
            return
        folder = find_marker(c["name"])
        if folder:
            dlog(f"вставка из буфера в {folder}")
            remove_soon(os.path.join(folder, c["name"]))
            c["pasted"] = True
            self._clip_timer.stop()
            self.status.showMessage(f"Копирую в {folder}", 5000)
            self.export(c["assets"], folder, by_month=False)

    def _clip_changed(self):
        # Windows сообщает об изменении буфера с задержкой — в том числе о нашей же записи,
        # поэтому сравниваем содержимое, а не полагаемся на момент события
        c = getattr(self, "_clip", None)
        if not c:
            return
        if not self._clipboard_is_ours(c):
            dlog("буфер изменён другим приложением — ожидание вставки остановлено")
            self.stop_clip_watch()

    @staticmethod
    def _clipboard_is_ours(c) -> bool:
        mime = QApplication.clipboard().mimeData()
        return mime is not None and any(os.path.normcase(u.toLocalFile()) == os.path.normcase(c["marker"])
                                        for u in mime.urls())

    def stop_clip_watch(self):
        self._clip_timer.stop()
        c = getattr(self, "_clip", None)
        self._clip = None
        if c:
            remove_soon(c["marker"])

    def start_drag(self):
        assets = self.assets_for_transfer()
        cur = self.current_asset()
        if cur is not None and cur not in assets:
            assets = [cur]
        if not assets or self.exporting or self.state != "ready":
            return
        name, marker = self.make_marker(len(assets))
        mime = self.marker_mime(marker)
        drag = QDrag(self.grid)
        drag.setMimeData(mime)
        drag.setPixmap(self.drag_pixmap(assets))
        dlog(f"drag start: {len(assets)} файлов, метка {marker}")
        result = drag.exec(Qt.CopyAction | Qt.MoveAction, Qt.CopyAction)
        dlog(f"drag result: {result}, метка на месте: {os.path.exists(marker)}")
        if result == Qt.IgnoreAction:
            os.remove(marker)
            return
        self.status.showMessage("Определяю папку…")
        self._wait_marker(name, marker, assets, time.time())

    def _wait_marker(self, name, marker, assets, t0):
        folder = find_marker(name)
        if folder or time.time() - t0 >= 5:
            dlog(f"поиск метки: {folder!r}; окна: {explorer_folders()}")
        if folder:
            for p in (os.path.join(folder, name), marker):
                remove_soon(p)
            self.status.showMessage(f"Копирую в {folder}", 5000)
            self.export(assets, folder, by_month=False)
        elif time.time() - t0 < 5:
            QTimer.singleShot(200, lambda: self._wait_marker(name, marker, assets, t0))
        else:
            try:
                os.remove(marker)
            except OSError:
                pass
            QMessageBox.information(self, APP, "Не удалось определить папку, куда перетащили файлы.\n"
                                               "Перетащите в открытое окно Проводника или на рабочий стол.")

    def drag_pixmap(self, assets) -> QPixmap:
        size = 96
        pm = QPixmap(size + 16, size + 16)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        thumbs = [self.model.thumbs.get(a.key) for a in assets[:3]]
        for i, t in reversed(list(enumerate(thumbs))):
            r = QRectF(8 - i * 3 + i * 6, 8 - i * 3 + i * 6, size - i * 6, size - i * 6)
            path = QPainterPath()
            path.addRoundedRect(r, 6, 6)
            p.setClipPath(path)
            p.fillRect(r, QColor(self.colors["cell"]))
            if t:
                p.drawPixmap(r.toRect(), t)
            p.setClipping(False)
            p.setPen(QPen(Qt.white, 2))
            p.drawRoundedRect(r, 6, 6)
        badge = QRectF(size - 14, 0, 30, 22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.colors["accent"]))
        p.drawRoundedRect(badge, 11, 11)
        p.setPen(Qt.white)
        f = p.font()
        f.setBold(True)
        p.setFont(f)
        p.drawText(badge, Qt.AlignCenter, str(len(assets)))
        p.end()
        return pm

    def export(self, assets: list[Asset], dest: str | None = None, by_month: bool = True):
        if not assets or self.exporting:
            return
        dest = dest or self.dest
        total = sum(a.size for a in assets)
        try:
            os.makedirs(dest, exist_ok=True)
            free = __import__("shutil").disk_usage(dest).free
        except OSError as e:
            QMessageBox.warning(self, APP, f"Папка недоступна:\n{e}")
            return
        if total > free:
            QMessageBox.warning(self, APP, f"Не хватает места: нужно {fmt_size(total)}, свободно {fmt_size(free)}.")
            return
        self.exporting = True
        self.cancel_export = False
        self.rot_failed = []
        self.export_total = total
        self.export_started = time.time()
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.show()
        self.btn_cancel.show()
        self.update_selection()
        self.device.submit(self._export(list(reversed(assets)), dest, by_month))

    async def _export(self, assets, dest, by_month=True):
        # журнал «уже скопировано» ведётся только для основной папки
        manifest = Manifest(dest) if by_month else None
        done_bytes = 0.0
        copied = 0
        err = ""
        for i, a in enumerate(assets):
            if self.cancel_export:
                err = "Остановлено."
                break
            self.bridge.export_progress.emit(i, len(assets), None, done_bytes)
            try:
                dst, exists = target_path(dest, a, by_month)
                if not exists:
                    def on_bytes(n, i=i):
                        nonlocal done_bytes
                        done_bytes += n
                        self.bridge.export_progress.emit(i, len(assets), None, done_bytes)
                    await self.device.copy_file(a, dst, on_bytes, lambda: self.cancel_export)
                    q = self.rot.get(a.key)
                    if q:
                        try:
                            await asyncio.to_thread(rotate_file, dst, q)
                        except Exception as e:      # копия цела, просто не повёрнута
                            self.rot_failed.append(f"{a.name} ({e})")
                else:
                    done_bytes += a.size
                if manifest is not None:
                    manifest.add(a.key)
                copied += 1
                self.bridge.export_progress.emit(i + 1, len(assets), a if manifest is not None else None, done_bytes)
            except Cancelled:
                err = "Остановлено."
                break
            except Exception as e:
                err = f"Ошибка на {a.name}: {friendly_error(e)}"
                break
        self.bridge.export_done.emit(copied, err)

    def on_export_progress(self, i, n, asset, done_bytes):
        if asset is not None:
            asset.done = True
            self.model.refresh_row(asset.key)
        frac = done_bytes / self.export_total if self.export_total else 1
        self.progress.setValue(int(frac * 1000))
        el = time.time() - self.export_started
        speed = done_bytes / el if el > 0.5 else 0
        left = (self.export_total - done_bytes) / speed if speed else 0
        eta = f" · осталось ~{int(left // 60)} мин {int(left % 60)} с" if speed and left > 3 else ""
        self.sel_label.setText(f"Копирую {min(i + 1, n)} из {n} · {fmt_size(speed)}/с{eta}")

    def on_export_done(self, copied, err):
        self.exporting = False
        self.progress.hide()
        self.btn_cancel.hide()
        el = max(time.time() - self.export_started, 0.01)
        msg = f"Скопировано файлов: {copied} за {el:.0f} с."
        if self.rot_failed:
            msg += f" Не удалось повернуть: {', '.join(self.rot_failed[:3])}"
        c = getattr(self, "_clip", None)
        if c and c.get("pasted"):        # вставка из буфера выполнена — метка больше не нужна
            if self._clipboard_is_ours(c):
                QApplication.clipboard().clear()
            self.stop_clip_watch()
        self.status.showMessage(msg + (" " + err if err else ""), 15000)
        if err and err != "Остановлено.":
            QMessageBox.warning(self, APP, f"{msg}\n\n{err}\n\nЗапустите экспорт снова — уже скопированное не повторится.")
        self.fill_months()
        self.apply_filter()

    def on_cancel(self):
        self.cancel_export = True
        self.sel_label.setText("Останавливаю…")

    def closeEvent(self, e):
        if self.exporting and QMessageBox.question(self, APP, "Идёт копирование. Прервать и выйти?") != QMessageBox.Yes:
            e.ignore()
            return
        self.cancel_export = True
        if self._clip:           # метка из буфера без приложения бесполезна — очищаем буфер
            QApplication.clipboard().clear()
            self.stop_clip_watch()
        self.settings.setValue("dest", self.dest)
        self.settings.setValue("geometry", self.saveGeometry())
        cleanup_temp()
        e.accept()


def selftest(out_file: str) -> None:
    """iPhoneFoto.exe --selftest <файл>: подключиться, прочитать список, записать итог (для диагностики)."""
    try:
        import av                       # декодер кадров видео вошёл в сборку
        video = f"video {av.__version__}"
    except Exception as e:
        video = f"video FAIL {e}"
    d = Device()
    try:
        info = d.submit(d.connect()).result(30)
        assets = d.submit(d.list_assets()).result(300)
        thumb = d.submit(d.read(assets[0].thumb_path)).result(30) if assets else b""
        t = decode_pil(thumb) if thumb else None
        size = f"{t[0]}x{t[1]}" if t else "-"
        msg = f"OK {info['name']} iOS {info['ios']}: {len(assets)} files, thumb {len(thumb)} bytes {size}"
    except Exception as e:
        msg = f"FAIL {friendly_error(e)}"
    with open(out_file, "w", encoding="utf-8") as f:
        f.write(f"{msg}; {video}; {update.VERSION}\n")


def start_watchdog(window: QMainWindow, limit: float = 2.0) -> None:
    """Если окно не отвечает дольше limit секунд — пишем стеки всех потоков в hang.log."""
    import threading
    import traceback
    log = os.path.join(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()), "iPhoneImport", "hang.log")
    os.makedirs(os.path.dirname(log), exist_ok=True)
    beat = {"t": time.monotonic()}
    window._beat = QTimer(window, interval=200, timeout=lambda: beat.__setitem__("t", time.monotonic()))
    window._beat.start()

    def watch():
        reported = False
        while True:
            time.sleep(0.5)
            stall = time.monotonic() - beat["t"]
            if stall > limit and not reported:
                reported = True
                with open(log, "a", encoding="utf-8") as f:
                    f.write(f"\n=== {time.ctime()} окно не отвечает {stall:.1f} с ===\n")
                    for tid, frame in sys._current_frames().items():
                        f.write(f"--- thread {tid}\n" + "".join(traceback.format_stack(frame)))
            elif stall < limit:
                reported = False
    threading.Thread(target=watch, daemon=True).start()


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--selftest":
        app = QApplication(sys.argv)
        selftest(sys.argv[2])
        os._exit(0)
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("iPhotoDrop.App")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName(APP)
    app.setWindowIcon(QIcon(ICON))
    # одна копия: вторая будит первую и выходит
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    key = f"iPhotoDrop-{os.environ.get('USERNAME', '')}"
    sock = QLocalSocket()
    sock.connectToServer(key)
    if sock.waitForConnected(500):
        if sys.platform == "win32":
            ctypes.windll.user32.AllowSetForegroundWindow(-1)   # разрешить первой копии выйти на передний план
        sock.write(b"show")
        sock.waitForBytesWritten(500)
        sys.exit(0)
    QLocalServer.removeServer(key)                              # остаток после аварийного выхода
    server = QLocalServer()
    server.listen(key)
    w = MainWindow()

    def wake():
        server.nextPendingConnection()
        w.setWindowState(w.windowState() & ~Qt.WindowMinimized)
        w.show()
        w.raise_()
        w.activateWindow()
    server.newConnection.connect(wake)
    start_watchdog(w)
    w.show()
    if update.installed():
        update.attach(w)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
