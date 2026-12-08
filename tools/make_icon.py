"""Рисует варианты значка iPhotoDrop: python tools/make_icon.py <вариант|all> [выходная папка]"""
import os
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QPolygonF

S = 512


def rr(p, rect, r, fill=None, pen=None):
    p.setPen(pen or Qt.NoPen)
    p.setBrush(QColor(fill) if fill else Qt.NoBrush)
    p.drawRoundedRect(rect, r, r)


def photo(p, screen, sky, sun, hill1, hill2):
    clip = QPainterPath()
    clip.addRoundedRect(screen, 26, 26)
    p.save()
    p.setClipPath(clip)
    p.fillRect(screen, QColor(sky))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(sun))
    p.drawEllipse(QPointF(screen.right() - 52, screen.top() + 92), 24, 24)
    x, y, w, h = screen.x(), screen.y(), screen.width(), screen.height()
    p.setBrush(QColor(hill1))
    p.drawPolygon(QPolygonF([QPointF(x - 10, y + h * 0.78), QPointF(x + w * 0.38, y + h * 0.46),
                             QPointF(x + w * 0.72, y + h * 0.80), QPointF(x - 10, y + h + 10)]))
    p.setBrush(QColor(hill2))
    p.drawPolygon(QPolygonF([QPointF(x + w * 0.30, y + h + 10), QPointF(x + w * 0.70, y + h * 0.58),
                             QPointF(x + w + 10, y + h * 0.82), QPointF(x + w + 10, y + h + 10)]))
    p.restore()


def phone(p, frame, body, island):
    body_r = QRectF(150, 52, 212, 408)
    rr(p, body_r, 46, fill=frame)
    screen = body_r.adjusted(12, 12, -12, -12)
    return body_r, screen


def drop_badge(p, c, r, fill, arrow="#ffffff", ring=None):
    p.setPen(QPen(QColor(ring), 14) if ring else Qt.NoPen)
    p.setBrush(QColor(fill))
    p.drawEllipse(c, r, r)
    pen = QPen(QColor(arrow), r * 0.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawLine(QPointF(c.x(), c.y() - r * 0.45), QPointF(c.x(), c.y() + r * 0.35))
    path = QPainterPath(QPointF(c.x() - r * 0.38, c.y() - r * 0.02))
    path.lineTo(QPointF(c.x(), c.y() + r * 0.38))
    path.lineTo(QPointF(c.x() + r * 0.38, c.y() - r * 0.02))
    p.drawPath(path)


def variant(name) -> QImage:
    img = QImage(S, S, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    bg = QRectF(16, 16, S - 32, S - 32)
    if name == "blue":        # синий фон, белый телефон с фото, бейдж-стрелка
        rr(p, bg, 112, fill="#0A84FF")
        body, screen = phone(p, "#FFFFFF", None, None)
        photo(p, screen.adjusted(4, 4, -4, -4), "#BFE3FF", "#FFC233", "#34C759", "#1E9E4A")
        rr(p, QRectF(222, 76, 68, 20), 10, fill="#111111")
        drop_badge(p, QPointF(366, 374), 74, "#FF9F0A", ring="#0A84FF")
    elif name == "dark":      # тёмный фон, чёрный телефон с ярким экраном
        rr(p, bg, 112, fill="#1C1C1E")
        body, screen = phone(p, "#3A3A3C", None, None)
        photo(p, screen, "#5AC8FA", "#FFD60A", "#FF9F0A", "#FF375F")
        rr(p, QRectF(222, 76, 68, 20), 10, fill="#000000")
        drop_badge(p, QPointF(366, 374), 74, "#30D158", ring="#1C1C1E")
    elif name == "final":     # вариант 3 на тёмном фоне, телефон обведён белой рамкой
        rr(p, bg, 112, fill="#1C1C1E")
        rr(p, QRectF(150, 52, 212, 408).adjusted(-9, -9, 9, 9), 54, fill="#FFFFFF")
        body, screen = phone(p, "#1C1C1E", None, None)
        photo(p, screen, "#9ED8FF", "#FFCC00", "#5AC75A", "#2E8B57")
        rr(p, QRectF(222, 76, 68, 20), 10, fill="#000000")
        drop_badge(p, QPointF(366, 374), 74, "#0A84FF", ring="#FFFFFF")
    elif name == "light":     # светлый фон, графитовый телефон, синяя капля
        rr(p, bg, 112, fill="#F2F2F7")
        body, screen = phone(p, "#1C1C1E", None, None)
        photo(p, screen, "#9ED8FF", "#FFCC00", "#5AC75A", "#2E8B57")
        rr(p, QRectF(222, 76, 68, 20), 10, fill="#000000")
        drop_badge(p, QPointF(366, 374), 74, "#0A84FF", ring="#F2F2F7")
    p.end()
    return img


def save_ico(img: QImage, path: str):
    from io import BytesIO
    from PIL import Image
    from PySide6.QtCore import QBuffer, QIODevice
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    Image.open(BytesIO(bytes(buf.data()))).save(path, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    out = sys.argv[2] if len(sys.argv) > 2 else "assets"
    os.makedirs(out, exist_ok=True)
    names = ["blue", "dark", "light"] if which == "all" else [which]
    if which == "sheet":  # лист с итоговым значком на светлом и тёмном фоне
        names = ["final", "final"]
    if which in ("all", "sheet"):    # общий лист сравнения: 256 и 32 пикселя
        sheet = QImage(len(names) * 300, 340, QImage.Format_ARGB32)
        sheet.fill(QColor("#FFFFFF"))
        p = QPainter(sheet)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        for i, n in enumerate(names):
            v = variant(n)
            if which == "sheet" and i == 1:
                p.fillRect(QRectF(300, 0, 300, 340), QColor("#202020"))
            p.drawImage(QRectF(i * 300 + 22, 10, 256, 256), v)
            p.drawImage(QRectF(i * 300 + 134, 280, 32, 32), v)
            p.drawText(QRectF(i * 300, 316, 300, 20), Qt.AlignCenter, f"{i + 1}. {n}")
        p.end()
        sheet.save(os.path.join(out, "icon-final-preview.png" if which == "sheet" else "icon-variants.png"))
    else:
        v = variant(which)
        v.save(os.path.join(out, "icon.png"))
        save_ico(v, os.path.join(out, "icon.ico"))
    print("ok")
