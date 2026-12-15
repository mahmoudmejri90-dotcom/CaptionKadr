"""Manual word boundaries on the source clock, isolated until Apply."""

from dataclasses import replace
from time import perf_counter

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import QDialog, QVBoxLayout, QWidget

from .cues import stamp
from .render import Renderer
from .widgets import Monitor, button, label, row


def move_onset(words, index, ms, end, ripple=False):
    """Moving a shared cut trims the preceding word. Preserve intentional gaps."""
    original = words[index]
    floor = words[index - 1].start + 1 if index else 0
    limit = end - (len(words) - index) if ripple else original.end - 1
    start = max(floor, min(round(ms), limit))
    if start > limit or start == original.start:
        return words
    result = list(words)
    if index:
        prev = result[index - 1]
        if prev.end == original.start or prev.end > start:
            result[index - 1] = replace(prev, end=start)
    if start >= original.end:
        # Late live taps may pass estimated cut points. Redistribute only
        # the unmarked suffix so the operator can continue to the next word.
        count = len(words) - index
        times = [start + (end - start) * n // count for n in range(count + 1)]
        for n in range(count):
            result[index + n] = replace(
                words[index + n], start=times[n], end=times[n + 1]
            )
    else:
        result[index] = replace(original, start=start)
    return tuple(result)


class Boundaries(QWidget):
    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.setMinimumHeight(126)
        self.setLayoutDirection(Qt.LeftToRight)
        self.setMouseTracking(True)
        self.drag = None
        self.recorded = False

    def x(self, ms):
        c = self.panel.cue
        return 10 + (ms - c.start) * (self.width() - 20) / (c.end - c.start)

    def near(self, x):
        dist, i = min(
            (abs(x - self.x(w.start)), j) for j, w in enumerate(self.panel.words)
        )
        return i if dist <= 8 else None

    def ms(self, x):
        c = self.panel.cue
        return min(
            c.end - 1,
            max(
                c.start,
                round(c.start + (x - 10) * (c.end - c.start) / (self.width() - 20)),
            ),
        )

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        d = self.panel
        d.stop()
        x = event.position().x()
        self.drag = self.near(x)
        self.recorded = False
        pos = self.ms(x)
        if self.drag is not None:
            d.index = self.drag
            pos = d.words[self.drag].start
        else:
            d.index = max([i for i, w in enumerate(d.words) if w.start <= pos] or [0])
        d.seek(pos)

    def mouseMoveEvent(self, event):
        x = event.position().x()
        self.setCursor(
            Qt.SizeHorCursor
            if self.drag is not None or self.near(x) is not None
            else Qt.PointingHandCursor
        )
        if self.drag is not None:
            self.panel.adjust(self.drag, self.ms(x))

    def mouseReleaseEvent(self, event):
        self.drag = None

    def paintEvent(self, event):
        d = self.panel
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#10151e"))
        w = self.width() - 20
        h = self.height()
        p.setPen(QColor("#5c89ae"))
        peaks = d.media.peaks
        if peaks:
            for col in range(10, w + 10, 2):
                a, b = self.ms(col) // 20, self.ms(col + 2) // 20
                height = 1 + int(26 * (max(peaks[a : b + 1], default=0) / 255) ** 0.6)
                p.drawLine(col, 45 - height, col, 45 + height)
        else:
            p.drawLine(10, 45, w + 10, 45)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
        for i, word in enumerate(d.words):
            x = self.x(word.start)
            width = self.x(word.end) - x
            area = QRectF(x + 1, 78, max(0, width - 2), h - 86)
            selected = d.index == i
            active = word.start <= d.pos < word.end
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#235447" if active else "#253244"))
            p.drawRoundedRect(area, 6, 6)
            if width > 15:
                p.setPen(QColor("#adffe4" if active else "#e1ebfc"))
                p.drawText(
                    area,
                    Qt.AlignCenter,
                    p.fontMetrics().elidedText(
                        word.text, Qt.ElideRight, int(width - 10)
                    ),
                )
            color = QColor("#ffc78f" if selected else "#75efd1")
            p.setPen(QPen(color, 2 if selected else 1))
            p.drawLine(QPointF(x, 10), QPointF(x, h - 9))
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(x - 4, 6, 8, 12), 3, 3)
        p.setPen(QPen(QColor("#fcfbff"), 2))
        p.drawLine(QPointF(self.x(d.pos), 1), QPointF(self.x(d.pos), h - 2))
        p.end()


class Rhythm(QDialog):
    def __init__(self, editor):
        super().__init__(editor)
        self.e = editor
        self.media = editor.media
        self.cue = editor.cues[editor.index]
        self.original = self.words = self.cue.words()
        self.index = 0
        self.undo_stack = []
        self.redo_stack = []
        self.pos = self.cue.start
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.tick)
        self.t = t = editor.trx
        self.setWindowTitle(t("Word timing"))
        self.resize(800, 555)
        self.setMinimumSize(610, 460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 15)
        layout.setSpacing(11)
        self.clock = label("", "mint")
        self.clock.setLayoutDirection(Qt.LeftToRight)
        layout.addLayout(row(label(t("Word timing"), "section"), None, self.clock))
        self.screen = Monitor()
        self.screen.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.screen.guide = "Off"
        for key in ("plate", "checker", "landscape", "canvas"):
            setattr(self.screen, key, getattr(editor.monitor, key))
        layout.addWidget(self.screen, 1)
        self.track = Boundaries(self)
        self.hint = label(t("Drag or tap"), "muted")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        layout.addWidget(self.track)
        self.player = button(t("Play"), self.play, "browse")
        self.tap_btn = button("", self.tap, "primary")
        self.tap_btn.setMinimumWidth(145)
        self.left = button("−10 ms", lambda: self.nudge(-10))
        self.right = button("+10 ms", lambda: self.nudge(10))
        layout.addLayout(row(self.player, self.tap_btn, None, self.left, self.right))
        self.readout = label("", "muted")
        self.readout.setLayoutDirection(Qt.LeftToRight)
        self.apply_btn = button(t("Apply"), self.apply, "primary")
        layout.addLayout(
            row(
                self.readout,
                None,
                button(t("Reset"), self.reset),
                button(t("Cancel"), self.reject),
                self.apply_btn,
            )
        )
        for action in self.findChildren(type(self.player)):
            action.setAutoDefault(False)
        for key, fn in [
            ("Space", self.tap),
            ("Ctrl+Z", lambda: self.history(self.undo_stack, self.redo_stack)),
            ("Ctrl+Y", lambda: self.history(self.redo_stack, self.undo_stack)),
            ("Ctrl+Return", self.play),
            ("Left", lambda: self.nudge(-10)),
            ("Right", lambda: self.nudge(10)),
        ]:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(fn)
            shortcut.setAutoRepeat(False)
        self.media.frameReady.connect(self.frame)
        self.media.changed.connect(self.track.update)
        self.render()
        self.seek(self.pos)

    def render(self):
        self.preview = Renderer(
            [replace(self.cue, exact=self.words)],
            self.e.global_style,
            self.e.resolution,
        )

    def frame(self):
        self.screen.video = (
            self.media.picture if self.pos < self.media.duration else None
        )
        self.screen.update()

    def seek(self, pos):
        self.pos = round(max(self.cue.start, min(pos, self.cue.end - 1)))
        if self.media.ready and not self.timer.isActive():
            self.media.seek(self.pos)
        self.clock.setText(stamp(self.pos) + "    /    " + stamp(self.cue.end))
        self.screen.image = self.preview.frame(self.pos, draft=True)
        self.frame()
        self.track.update()
        i = min(self.index, len(self.words) - 1)
        word = self.words[i]
        self.tap_btn.setEnabled(self.index < len(self.words))
        self.tap_btn.setText(
            "✓"
            if self.index >= len(self.words)
            else self.t("Tap")
            + "    "
            + self.fontMetrics()
            .elidedText(word.text, Qt.ElideRight, 164)
            .replace("&", "&&")
        )
        self.readout.setText(
            f"{i + 1} / {len(self.words)}     ·     {stamp(word.start)}  –  {stamp(word.end)}"
        )

    def nudge(self, delta):
        self.stop()
        i = min(self.index, len(self.words) - 1)
        self.index = i
        self.adjust(i, self.words[i].start + delta)

    def history(self, source, target):
        if source:
            self.stop()
            target.append((self.words, self.index))
            self.words, self.index = source.pop()
            self.render()
            self.seek(self.words[min(self.index, len(self.words) - 1)].start)

    def remember(self):
        self.undo_stack.append((self.words, self.index))
        self.undo_stack = self.undo_stack[-100:]
        self.redo_stack.clear()

    def adjust(self, i, pos, live=False):
        changed = move_onset(
            self.words, i, max(self.cue.start, pos), self.cue.end, live
        )
        if changed != self.words or live:
            if self.track.drag is None or not self.track.recorded:
                self.remember()
                self.track.recorded = True
            self.words = changed
            self.render()
        if not live:
            self.seek(self.words[i].start)

    def tap(self):
        if self.index >= len(self.words):
            return
        if self.timer.isActive():
            self.tick()
        if self.index and self.pos <= self.words[self.index - 1].start:
            return
        self.adjust(self.index, self.pos, True)
        self.index += 1
        self.seek(self.pos)

    def reset(self):
        self.stop()
        self.remember()
        self.words = self.original
        self.index = 0
        self.render()
        self.seek(self.cue.start)

    def play(self):
        if self.timer.isActive():
            self.stop()
            return
        if self.pos >= self.cue.end - 1 or self.index >= len(self.words):
            self.pos = self.cue.start
            self.index = 0
        self.origin = perf_counter() - self.pos / 1000
        if self.media.ready and self.pos < self.media.duration:
            self.media.play(self.pos)
        self.timer.start()
        self.player.setText(self.t("Pause"))

    def tick(self):
        m = self.media
        if m.start_when_ready and m.ready:
            pos = m.player.position()
            if m.player.mediaStatus() == m.player.MediaStatus.EndOfMedia:
                m.pause()
                self.origin = perf_counter() - m.duration / 1000
                pos = m.duration
        else:
            pos = round((perf_counter() - self.origin) * 1000)
        if pos >= self.cue.end:
            self.stop()
        self.seek(pos)

    def stop(self):
        self.timer.stop()
        self.media.pause()
        self.player.setText(self.t("Play"))

    def apply(self):
        self.stop()
        if self.words != self.original or not self.cue.exact:
            self.e.update_cue(replace(self.cue, exact=self.words, automatic=False))
        self.accept()

    def done(self, result):
        self.stop()
        self.media.frameReady.disconnect(self.frame)
        self.media.changed.disconnect(self.track.update)
        self.media.seek(self.e.timeline.ms)
        super().done(result)
