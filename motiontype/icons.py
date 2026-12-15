"""Small vector marks painted at twice logical size."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap

PATHS = {
    "folder": [[(2, 19), (2, 5), (9, 5), (12, 8), (22, 8), (22, 19), (2, 19)]],
    "openfile": [
        [(4, 11), (4, 3), (13, 3), (19, 9), (19, 21), (4, 21), (4, 18)],
        [(13, 3), (13, 9), (19, 9)],
        [(2, 14), (12, 14)],
        [(9, 11), (12, 14), (9, 17)],
    ],
    "pointer": [[(5, 3), (20, 13), (13, 14), (10, 21), (5, 3)], [(13, 14), (18, 21)]],
    "trim": [
        [(11, 3), (11, 21)],
        [(14, 3), (14, 21)],
        [(8, 8), (4, 12), (8, 16)],
        [(17, 8), (21, 12), (17, 16)],
    ],
    "blade": [
        [(3, 14), (14, 3), (21, 10), (10, 21), (3, 14)],
        [(9, 15), (15, 9)],
        [(3, 21), (5, 19)],
        [(19, 5), (21, 3)],
    ],
    "trash": [
        [(4, 6), (20, 6)],
        [(7, 6), (8, 20), (16, 20), (17, 6)],
        [(9, 6), (9, 3), (15, 3), (15, 6)],
        [(10, 10), (10, 16)],
        [(14, 10), (14, 16)],
    ],
    "scissors": [[(7, 7), (20, 19)], [(7, 17), (20, 5)]],
    "merge": [
        [(3, 6), (7, 6), (13, 12), (21, 12)],
        [(3, 18), (7, 18), (13, 12)],
        [(17, 8), (21, 12), (17, 16)],
    ],
    "waveform": [
        [(3, 10), (3, 14)],
        [(7, 6), (7, 18)],
        [(11, 3), (11, 21)],
        [(15, 8), (15, 16)],
        [(19, 5), (19, 19)],
        [(22, 11), (22, 13)],
    ],
    "snap": [
        [
            (4, 5),
            (4, 14),
            (6, 18),
            (10, 20),
            (14, 20),
            (18, 18),
            (20, 14),
            (20, 5),
            (15, 5),
            (15, 14),
            (13, 15),
            (11, 15),
            (9, 14),
            (9, 5),
            (4, 5),
        ],
        [(4, 9), (9, 9)],
        [(15, 9), (20, 9)],
    ],
    "focus": [
        [(2, 4), (6, 4), (6, 20), (2, 20)],
        [(22, 4), (18, 4), (18, 20), (22, 20)],
        [(9, 12), (15, 12)],
    ],
    "tiles": [
        [(3, 3), (10, 3), (10, 10), (3, 10), (3, 3)],
        [(14, 3), (21, 3), (21, 10), (14, 10), (14, 3)],
        [(3, 14), (10, 14), (10, 21), (3, 21), (3, 14)],
        [(14, 14), (21, 14), (21, 21), (14, 21), (14, 14)],
    ],
    "caption": [
        [(3, 4), (21, 4), (21, 20), (3, 20), (3, 4)],
        [(7, 11), (12, 11)],
        [(15, 11), (17, 11)],
        [(7, 15), (9, 15)],
        [(12, 15), (17, 15)],
    ],
    "film": [
        [(3, 4), (21, 4), (21, 20), (3, 20), (3, 4)],
        [(3, 8), (21, 8)],
        [(8, 4), (10, 8)],
        [(14, 4), (16, 8)],
        [(10, 11), (15, 14), (10, 17), (10, 11)],
    ],
    "undo": [
        [(9, 5), (4, 10), (9, 15)],
        [(4, 10), (14, 10), (17, 11), (19, 13), (19, 16), (17, 19), (14, 19)],
    ],
    "redo": [
        [(15, 5), (20, 10), (15, 15)],
        [(20, 10), (10, 10), (7, 11), (5, 13), (5, 16), (7, 19), (10, 19)],
    ],
    "paste": [
        [(8, 6), (5, 6), (5, 21), (19, 21), (19, 6), (16, 6)],
        [(8, 4), (16, 4), (16, 8), (8, 8), (8, 4)],
        [(9, 12), (15, 12)],
        [(9, 16), (13, 16)],
    ],
    "copy": [
        [(9, 9), (20, 9), (20, 20), (9, 20), (9, 9)],
        [(6, 15), (4, 15), (4, 4), (15, 4), (15, 6)],
    ],
    "link": [
        [(8, 14), (6, 14), (4, 12), (4, 8), (7, 5), (11, 5), (13, 7)],
        [(11, 17), (13, 19), (17, 19), (20, 16), (20, 12), (18, 10), (16, 10)],
        [(9, 9), (15, 15)],
    ],
    "save": [
        [(4, 4), (16, 4), (20, 8), (20, 20), (4, 20), (4, 4)],
        [(8, 4), (8, 9), (15, 9), (15, 4)],
        [(8, 20), (8, 14), (16, 14), (16, 20)],
    ],
    "export": [
        [(12, 15), (12, 3)],
        [(7, 8), (12, 3), (17, 8)],
        [(4, 14), (4, 20), (20, 20), (20, 14)],
    ],
    "grid": [
        [(3, 3), (21, 3), (21, 21), (3, 21), (3, 3)],
        [(9, 3), (9, 21)],
        [(15, 3), (15, 21)],
        [(3, 9), (21, 9)],
        [(3, 15), (21, 15)],
    ],
    "mountain": [[(2, 19), (9, 6), (14, 14), (17, 10), (22, 19), (2, 19)]],
    "camera": [
        [(3, 7), (7, 7), (9, 4), (15, 4), (17, 7), (21, 7), (21, 20), (3, 20), (3, 7)]
    ],
    "photo": [
        [(3, 5), (21, 5), (21, 19), (3, 19), (3, 5)],
        [(3, 17), (8, 12), (12, 15), (16, 10), (21, 15)],
    ],
    "start": [[(5, 6), (5, 18)], [(18, 6), (9, 12), (18, 18), (18, 6)]],
    "back": [[(14, 6), (8, 12), (14, 18)]],
    "next": [[(10, 6), (16, 12), (10, 18)]],
    "globe": [[(3, 12), (21, 12)]],
    "plus": [[(5, 12), (19, 12)], [(12, 5), (12, 19)]],
    "minus": [[(5, 12), (19, 12)]],
    "fit": [
        [(3, 9), (3, 4), (8, 4)],
        [(16, 4), (21, 4), (21, 9)],
        [(21, 15), (21, 20), (16, 20)],
        [(8, 20), (3, 20), (3, 15)],
    ],
    "find": [[(15, 15), (21, 21)]],
    "play": [[(7, 5), (18, 12), (7, 19), (7, 5)]],
    "pause": [[(8, 6), (8, 18)], [(16, 6), (16, 18)]],
}


def mark(name, ink="#c8d5e6"):
    pic = QPixmap(48, 48)
    pic.fill(Qt.transparent)
    p = QPainter(pic)
    p.scale(2, 2)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(
        QPen(
            QColor(ink),
            3.6 if name == "pause" else 1.85,
            Qt.SolidLine,
            Qt.RoundCap,
            Qt.RoundJoin,
        )
    )
    if name == "play":
        p.setBrush(QColor(ink))
    for points in PATHS[name]:
        path = QPainterPath(QPointF(*points[0]))
        for point in points[1:]:
            path.lineTo(*point)
        p.drawPath(path)
    if name == "scissors":
        p.drawEllipse(QRectF(2, 3, 6, 6))
        p.drawEllipse(QRectF(2, 15, 6, 6))
    if name == "mountain":
        p.drawEllipse(QRectF(14, 3, 4, 4))
    if name == "camera":
        p.drawEllipse(QRectF(8, 9, 8, 8))
    if name == "photo":
        p.drawEllipse(QRectF(7, 8, 2, 2))
    if name == "find":
        p.drawEllipse(QRectF(4, 4, 13, 13))
    if name == "globe":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        p.drawEllipse(QRectF(8, 3, 8, 18))
    p.end()
    pic.setDevicePixelRatio(2)
    return QIcon(pic)


def sample(style):
    effect = style["effect"]
    pix = QPixmap(88, 44)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#10141c"))
    p.drawRoundedRect(0, 0, 88, 44, 9, 9)
    c = (
        style["background"]
        if effect == "box"
        else style["active"]
        if effect in ("viral", "pulse", "karaoke", "underline", "wave")
        else style["color"]
    )
    if effect == "box":
        p.setBrush(QColor(c))
        p.drawRoundedRect(15, 6, 58, 32, 7, 7)
        p.setPen(QColor("#10231f"))
    else:
        p.setPen(QColor(c))
    f = QFont(style["font"])
    f.setPixelSize(29 if effect == "pop" else 25)
    f.setWeight(QFont.Normal if effect == "cinematic" else QFont.Bold)
    p.setFont(f)
    if effect == "kinetic":
        p.translate(8, 0)
        p.shear(-0.25, 0)
    if style["depth"]:
        p.setPen(QColor(style["side_color"]))
        p.drawText(pix.rect().translated(4, 5), Qt.AlignCenter, "Aa")
        p.setPen(QColor(c))
    if effect == "underline":
        p.drawLine(26, 38, 64, 38)
    p.drawText(pix.rect(), Qt.AlignCenter, "Aa")
    p.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)
