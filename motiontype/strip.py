"""Interactive word timing strip, kept in speech order even for RTL."""

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QToolTip, QWidget

from .cues import stamp


class WordStrip(QWidget):
    jump = Signal(int)
    accent = Signal(str)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(40)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Word timing · click to seek, right-click to emphasize")
        self.words = ()
        self.labels = ("Position", "Emphasis")
        self.ms = 0
        self.selected = []
        self.regions = []
        self.setMinimumWidth(120)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
        self.regions = []
        widths = [
            min(165, p.fontMetrics().horizontalAdvance(w.text) + 24) for w in self.words
        ]
        gap = 5
        total = sum(widths) + gap * (len(widths) - 1)
        x = (self.width() - total) / 2
        if total > self.width():
            active = max(
                [i for i, w in enumerate(self.words) if w.start <= self.ms] or [0]
            )
            before = sum(widths[:active]) + active * gap
            x = min(
                0,
                max(
                    self.width() - total, self.width() / 2 - before - widths[active] / 2
                ),
            )
        for w, width in zip(self.words, widths):
            r = QRectF(x, 3, width, 32)
            self.regions.append((r, w))
            on = w.start <= self.ms < w.end
            emphasis = w.text.casefold() in self.selected
            p.setPen(QColor("#70e7c3") if emphasis else Qt.NoPen)
            p.setBrush(QColor("#26574e" if on else "#22262d"))
            p.drawRoundedRect(r, 6, 6)
            if on:
                p.fillRect(
                    QRectF(
                        x + 5,
                        33,
                        (width - 10) * (self.ms - w.start) / (w.end - w.start),
                        2,
                    ),
                    QColor("#73edcc"),
                )
            p.setPen(QColor("#a2f9dd" if on or emphasis else "#c1cad7"))
            p.drawText(
                r,
                Qt.AlignCenter,
                p.fontMetrics().elidedText(w.text, Qt.ElideRight, width - 8),
            )
            x += width + gap
        p.end()

    def mouseMoveEvent(self, e):
        for r, w in self.regions:
            if r.contains(e.position()):
                QToolTip.showText(
                    e.globalPosition().toPoint(),
                    stamp(w.start)
                    + " – "
                    + stamp(w.end)
                    + "\n"
                    + self.labels[0]
                    + "  ·  RMB  "
                    + self.labels[1],
                    self,
                )
                break
        else:
            QToolTip.hideText()

    def mousePressEvent(self, e):
        for r, w in self.regions:
            if r.contains(e.position()):
                if e.button() == Qt.RightButton:
                    self.accent.emit(w.text)
                else:
                    self.jump.emit((w.start + w.end) // 2)
                break
