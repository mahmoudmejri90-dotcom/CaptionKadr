from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from .timeline import Timeline as Timeline


def label(text, role=""):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(role)
    return w


def button(text, callback, role="", hint=""):
    w = QPushButton(text)
    w.setObjectName(role)
    w.setCursor(Qt.PointingHandCursor)
    w.clicked.connect(callback)
    if hint:
        w.setToolTip(hint)
        w.setAccessibleName(hint)
    return w


class CaptionDelegate(QStyledItemDelegate):
    """Keep the clock and the active caption legible on both sides of an RTL layout."""

    def sizeHint(self, option, index):
        return QSize(90, 48)

    def paint(self, painter, option, index):
        data = index.data().lstrip("\u200e")
        local = data.startswith("◆ ")
        time, _, text = data.removeprefix("◆ ").partition("   ")
        rtl = option.direction == Qt.RightToLeft
        active = option.state & QStyle.State_Selected
        lead = self.parent().currentRow() == index.row()
        hover = option.state & QStyle.State_MouseOver
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = option.rect.adjusted(1, 1, -1, -1)
        painter.setPen(Qt.NoPen)
        painter.setBrush(
            QColor(
                "#20544f"
                if active and lead
                else "#1c3a3e"
                if active
                else "#29354a"
                if hover
                else "#192130"
            )
        )
        painter.drawRoundedRect(rect, 7, 7)
        if active:
            painter.fillRect(
                rect.right() - 3 if rtl else rect.left() + 1,
                rect.y() + 6,
                3,
                rect.height() - 12,
                QColor("#63e6c1"),
            )
        top = rect.adjusted(10, 1, -10, -24)
        bottom = rect.adjusted(10, 18, -10, -2)
        painter.setPen(QColor("#82e4cb" if active else "#9caac0"))
        f = QFont("Consolas")
        f.setPixelSize(12)
        painter.setFont(f)
        align = Qt.AlignVCenter | (Qt.AlignRight if rtl else Qt.AlignLeft)
        stamp = f"{index.row() + 1:02}   ·   {time}"
        painter.drawText(top, align, stamp)
        space = top.width() - painter.fontMetrics().horizontalAdvance(stamp) - 12
        if space > 12:
            name = index.data(Qt.UserRole + 1) or ""
            painter.setPen(QColor(index.data(Qt.UserRole) or "#a1afc6"))
            f = QFont("Segoe UI")
            f.setPixelSize(11)
            painter.setFont(f)
            title = ("◆ " if local else "") + name
            painter.drawText(
                top,
                Qt.AlignVCenter | (Qt.AlignLeft if rtl else Qt.AlignRight),
                painter.fontMetrics().elidedText(title, Qt.ElideRight, space),
            )
        f = QFont("Segoe UI")
        f.setPixelSize(14)
        f.setWeight(QFont.DemiBold if active else QFont.Normal)
        painter.setFont(f)
        painter.setPen(
            QColor(
                "#ffc27b"
                if text.startswith("⚠")
                else "#e4fff8"
                if active
                else "#dce4ef"
            )
        )
        painter.drawText(
            bottom,
            align,
            painter.fontMetrics().elidedText(text, Qt.ElideRight, bottom.width()),
        )
        painter.restore()


class ResolutionPicker(QComboBox):
    """Keep pixel dimensions in the popup when only the aspect ratio fits."""

    def __init__(self, sizes):
        super().__init__()
        self.addItems(list(sizes))
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.currentTextChanged.connect(self.setToolTip)
        self.setToolTip(self.currentText())

    def initStyleOption(self, option):
        super().initStyleOption(option)
        if option.fontMetrics.horizontalAdvance(option.currentText) + 40 > self.width():
            option.currentText = option.currentText.split("·")[0].strip()


def combo(items):
    c = QComboBox()
    c.addItems(list(items))
    c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    return c


def row(*items):
    r = QHBoxLayout()
    r.setSpacing(7)
    for item in items:
        if item is None:
            r.addStretch()
        else:
            r.addWidget(item)
    return r


def panel(name="panel", margin=14):
    frame = QFrame()
    frame.setObjectName(name)
    v = QVBoxLayout(frame)
    v.setContentsMargins(margin, margin, margin, margin)
    v.setSpacing(10)
    return frame, v


def scroll(child):
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(child)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return area


class Monitor(QWidget):
    """Monitor overlays stay out of the render buffer."""

    moved = Signal(int, int)
    moveStart = Signal()
    moveEnd = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(164, 110)
        self.image = None
        self.caption_hint = ""
        self.plate = None
        self.video = None
        self.landscape = False
        self.art = None
        self.guide = "Safe"
        self.checker = True
        self.margin = 8
        self.canvas = "#161b29"
        self.area = QRectF()
        self.anchor = None
        self.setCursor(Qt.OpenHandCursor)
        tile = QPixmap(26, 26)
        tile.fill(QColor("#23272e"))
        p = QPainter(tile)
        for x in (0, 13):
            p.fillRect(x, x, 13, 13, QColor("#292e36"))
        p.end()
        self.brush = QBrush(tile)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.area.contains(e.position()):
            self.anchor = e.position()
            self.setCursor(Qt.ClosedHandCursor)
            self.moveStart.emit()

    def mouseMoveEvent(self, e):
        if self.anchor is not None and self.image:
            diff = e.position() - self.anchor
            self.moved.emit(
                round(diff.x() * self.image.width() / self.area.width()),
                round(diff.y() * 100 / self.area.height()),
            )

    def mouseReleaseEvent(self, e):
        if self.anchor is not None:
            self.anchor = None
            self.setCursor(Qt.OpenHandCursor)
            self.moveEnd.emit()

    def paintEvent(self, event):
        if self.image is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect().adjusted(4, 4, -4, -4))
        r.setSize(
            self.image.size().scaled(r.size().toSize(), Qt.KeepAspectRatio).toSizeF()
        )
        r.moveCenter(self.rect().toRectF().center())
        self.area = r
        p.fillRect(r, self.brush if self.checker else QBrush(QColor(self.canvas)))
        if self.video is not None:
            if not self.video.isNull():
                area = QRectF(self.video.rect())
                area.setSize(area.size().scaled(r.size(), Qt.KeepAspectRatio))
                area.moveCenter(r.center())
                p.fillRect(r, QColor("#000000"))
                p.drawImage(area, self.video)
        elif self.plate is not None:
            source = QRectF(self.plate.rect())
            ratio = r.width() / r.height()
            crop = QRectF(source)
            if source.width() > source.height() * ratio:
                crop.setWidth(source.height() * ratio)
            else:
                crop.setHeight(source.width() / ratio)
            crop.moveCenter(source.center())
            p.drawImage(r, self.plate, crop)
        elif self.landscape and not self.checker:
            from .scene import landscape

            if not self.art or self.art.size() != r.size().toSize():
                self.art = landscape(r.size().toSize())
            p.drawPixmap(r, self.art, QRectF(self.art.rect()))
        p.drawImage(r, self.image)
        if self.guide != "Off":
            social = self.guide in ("Reels", "TikTok")
            x, y, right, bottom = {
                "Reels": (0.065, 0.14, 0.14, 0.35),
                "TikTok": (0.065, 0.12, 0.18, 0.26),
            }.get(self.guide, (self.margin / 100,) * 4)
            safe = r.adjusted(
                r.width() * x, r.height() * y, -r.width() * right, -r.height() * bottom
            )
            if social:
                path = QPainterPath()
                path.addRect(r)
                path.addRect(safe)
                p.fillPath(path, QColor(5, 8, 14, 125))
                p.setPen(QColor("#efbe79"))
                p.drawText(
                    r.adjusted(8, 6, -8, -5), Qt.AlignTop | Qt.AlignLeft, self.guide
                )
            p.setPen(
                QPen(
                    QColor(244, 193, 110, 195) if social else QColor(222, 235, 252, 95),
                    1,
                    Qt.DashLine,
                )
            )
            p.drawRect(safe)
        if self.caption_hint:
            font = QFont("Segoe UI")
            font.setPixelSize(11)
            font.setWeight(QFont.DemiBold)
            p.setFont(font)
            title = p.fontMetrics().elidedText(
                self.caption_hint, Qt.ElideRight, max(0, int(r.width() - 28))
            )
            label = QRectF(
                r.left() + 7,
                r.top() + 7,
                p.fontMetrics().horizontalAdvance(title) + 14,
                21,
            )
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(13, 24, 36, 222))
            p.drawRoundedRect(label, 5, 5)
            p.setPen(QColor("#97f3d5"))
            p.drawText(label, Qt.AlignCenter, title)
        p.end()
