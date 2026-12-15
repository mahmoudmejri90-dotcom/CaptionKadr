"""Numeric input with horizontal scrubbing, including the editable part of a spin box."""

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import QSpinBox, QStyle, QStyleOptionSpinBox


class ScrubSpin(QSpinBox):
    started = Signal()
    ended = Signal(bool)

    def __init__(self, t, factor=1):
        super().__init__()
        self.factor = factor
        self._origin = None
        self._moving = False
        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.setInterval(190)
        self._hold.timeout.connect(self.arm)
        self.lineEdit().installEventFilter(self)
        self.lineEdit().setMouseTracking(True)
        self.lineEdit().setCursor(Qt.SizeHorCursor)
        self.setToolTip(t("Drag number"))
        self.setAccessibleDescription(t("Drag number"))
        self.limit_value = None

    def arm(self):
        if self._origin is not None:
            self.lineEdit().setCursor(Qt.SizeHorCursor)
            self.setCursor(Qt.SizeHorCursor)

    def begin(self, event):
        if event.button() != Qt.LeftButton or self.isReadOnly() or not self.isEnabled():
            return
        self._origin = event.globalPosition().x()
        self._last_x = self._origin
        self._base = self.value()
        self._pending = float(self._base)
        self._moving = False
        self._hold.start()

    def move_value(self, event):
        if self._origin is None:
            return False
        x = event.globalPosition().x()
        if not self._moving:
            if abs(x - self._origin) < (4 if self._hold.isActive() else 1):
                return False
            self._moving = True
            self._hold.stop()
            self.arm()
            self.started.emit()
        strength = self.factor
        if event.modifiers() & Qt.ShiftModifier:
            strength = min(1.0, strength / 5)
        elif event.modifiers() & Qt.ControlModifier:
            strength *= 5
        # Clamp the accumulator too so reversing at a boundary is immediate.
        limit = (
            self.maximum()
            if not self.limit_value
            else min(self.maximum(), self.limit_value())
        )
        self._pending = max(
            self.minimum(), min(limit, self._pending + (x - self._last_x) * strength)
        )
        self._last_x = x
        self.setValue(round(self._pending))
        self.lineEdit().deselect()
        return True

    def finish(self, cancel=False):
        if self._origin is None:
            return False
        self._hold.stop()
        self._origin = None
        changed = self._moving
        self._moving = False
        self.unsetCursor()
        self.lineEdit().setCursor(Qt.SizeHorCursor)
        if changed:
            if cancel:
                self.setValue(self._base)
            self.ended.emit(cancel)
        return changed

    def eventFilter(self, obj, event):
        if obj is self.lineEdit():
            kind = event.type()
            if kind == QEvent.MouseButtonPress:
                self.begin(event)
            elif (
                kind == QEvent.MouseMove
                and self._origin is not None
                and event.buttons() & Qt.LeftButton
            ):
                if self.move_value(event):
                    return True
            elif kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                self.move_value(event)
                if self.finish():
                    return True
            elif kind == QEvent.MouseButtonDblClick:
                self.finish()
                self.selectAll()
                return True
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event):
        opt = QStyleOptionSpinBox()
        self.initStyleOption(opt)
        hit = self.style().hitTestComplexControl(
            QStyle.CC_SpinBox, opt, event.position().toPoint(), self
        )
        if hit not in (QStyle.SC_SpinBoxUp, QStyle.SC_SpinBoxDown):
            self.begin(event)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton and self.move_value(event):
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.move_value(event)
            if self.finish():
                return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.finish(True):
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event):
        self.finish()
        super().focusOutEvent(event)
