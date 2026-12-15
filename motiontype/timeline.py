"""Interactive caption, word, picture and sound lanes with one undo point per gesture."""

from bisect import bisect_right
from math import ceil
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import QApplication, QMenu, QToolTip, QWidget

from .cues import stamp
from .editing import trim
from .groups import move_group
from .media import MEDIA, STILLS
from .sequence import positions, relocate_clip, trim_clip
from .syncops import move_cue, move_selection, word_edit
from .trimtools import operation, smart_trim

LOOK = "application/x-motiontype-style-index"


def pretty_font(size, heavy=False, fixed=False):
    f = QFont("Consolas" if fixed else "Segoe UI")
    f.setPixelSize(size)
    if heavy:
        f.setWeight(QFont.DemiBold)
    return f


class Timeline(QWidget):
    scrub = Signal(float)
    scrubFinished = Signal()
    pick = Signal(int, object)
    chooseSet = Signal(object, object, object, object)
    cut = Signal(str, int, int)
    groupEdited = Signal(object, object)
    duplicateAt = Signal(int)
    zoomRequest = Signal(int, float)
    viewChanged = Signal()
    trimming = Signal()
    arrange = Signal(int)
    reorder = Signal(int, int)
    edited = Signal(object, int, int, str)
    clipsEdited = Signal(object)
    command = Signal(str)
    placed = Signal(object, int)
    lookDrop = Signal(int, int)
    changed = Signal()

    def __init__(self, t=lambda x: x):
        super().__init__()
        self.t = t
        self.media_ms = 0
        self.clips = ()
        self.peaks = ()
        self.cues = []
        self.ms = 0
        self.zoom = 1
        self.offset = 0.0
        self.fps = 30
        self.issues = set()
        self.selected = 0
        self.picked = frozenset({0})
        self.deferred_pick = None
        self.manual = False
        self.mode = "A"
        self.fit_view = None
        self.scrubbing = False
        self.box_origin = self.box = self.pending_set = None
        self.blade = None
        self.slop = max(6, min(10, QApplication.startDragDistance()))
        self.clip_id = self.word_key = None
        self.pan = self.drag = self.trial = None
        self.hint = self.drop = None
        self.hover = None
        self.bypass = False
        self.snap = True
        self.expanded = False
        self.word_mode = None
        self.pulse = QTimer(self)
        self.pulse.setInterval(36)
        self.pulse.timeout.connect(self.advance)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.setLayoutDirection(Qt.LeftToRight)
        self.setAccessibleName(t("Timeline"))
        self.adjust_lanes()

    @property
    def length(self):
        return max(self.media_ms, self.cues[-1].end if self.cues else 1)

    @property
    def span(self):
        return self.length / self.zoom

    @property
    def rate(self):
        return self.span / max(1, self.width() - 18)

    def x(self, ms):
        return 9 + (ms - self.offset) / self.rate

    def time(self, x):
        return round(max(0, min(self.length, self.offset + (x - 9) * self.rate)))

    def adjust_lanes(self):
        show = (
            self.word_mode
            if self.word_mode is not None
            else any(c.exact for c in self.cues)
        )
        y = 72
        lanes = {"cue": (29, 39)}
        if any(c.kind != "voice" for c in self.clips):
            lanes["video"] = (y, 30)
            y += 34
        if show:
            lanes["word"] = (y, 30)
            y += 34
        if self.media_ms:
            h = 84 if self.expanded else 32 if "video" in lanes else 47
            lanes["audio"] = (y, h)
            y += h + 4
        self.lanes = lanes
        self.setFixedHeight(y + 2)
        if not show:
            self.word_key = None
        self.changed.emit()
        self.update()

    def set_view(self, ms):
        if not self.cues:
            return
        self.offset = max(0.0, min(ms, self.length - self.span))
        self.viewChanged.emit()
        self.update()

    def set_zoom(self, zoom, anchor=None):
        part = (
            max(0, min(1, (self.ms - self.offset) / self.span))
            if anchor is None
            else anchor
        )
        ms = self.offset + part * self.span
        self.zoom = min(256, max(1, zoom))
        self.set_view(ms - part * self.span)

    def follow(self):
        if self.drag is None and not self.offset <= self.ms <= self.offset + self.span:
            self.set_view(self.ms - 0.18 * self.span)
        self.update()

    def fraction(self, x):
        return max(0, min(1, (x - 9) / max(1, self.width() - 18)))

    def cue_at(self, ms):
        i = bisect_right(self.cues, ms, key=lambda c: c.start) - 1
        return i if i >= 0 and ms < self.cues[i].end else None

    @property
    def clip_id(self):
        return self._clip_id

    @clip_id.setter
    def clip_id(self, uid):
        self._clip_id = uid
        self.clip_ids = frozenset({uid}) if uid else frozenset()

    def select_media(self, ids, active=None):
        self.clip_ids = frozenset(c.uid for c in self.clips if c.uid in ids)
        self._clip_id = (
            active
            if active in self.clip_ids
            else next((c.uid for c in self.clips if c.uid in self.clip_ids), None)
        )

    def clip_index(self):
        return next(
            (i for i, c in enumerate(self.clips) if c.uid == self.clip_id), None
        )

    def hit(self, pos):
        x = pos.x()
        at = self.time(x)
        lane = next(
            (key for key, (y, h) in self.lanes.items() if y <= pos.y() <= y + h), None
        )
        i = self.cue_at(at)
        word = None
        if lane in ("cue", "word") and i is not None:
            c = self.cues[i]
            if lane == "word":
                word = next(
                    (j for j, w in enumerate(c.words()) if w.start <= at < w.end), None
                )
                if word is None:
                    return None
                c = c.words()[word]
            a, b = c.start, c.end
        elif lane in ("audio", "video"):
            item = next(
                (
                    (j, x0, x1)
                    for j, c, x0, x1 in positions(self.clips)
                    if (c.kind == "voice") == (lane == "audio") and x0 <= at < x1
                ),
                None,
            )
            if not item:
                return None
            i, a, b = item
        else:
            return None
        dx = (b - a) / self.rate
        zone = min(7, dx / 4) if dx >= 13 else 0
        edge = (
            "left"
            if x - self.x(a) < zone
            else "right"
            if self.x(b) - x <= zone and zone
            else None
        )
        if self.mode == "T":
            if lane in ("video", "audio"):
                y, h = self.lanes[lane]
                edge = operation(
                    self.clips, i, a, b, at, self.rate, pos.y() < y + h / 2
                )
            else:
                edge = "left" if at < (a + b) / 2 else "right"
        return lane, i, word, a, b, edge

    def hit_shot(self, pos):
        hit = self.hit(pos)
        return hit[1] if hit and hit[0] in ("video", "audio") else None

    def choose(self, hit, mods=Qt.NoModifier):
        lane, i, j = hit[:3]
        ctrl = bool(mods & Qt.ControlModifier)
        shift = bool(mods & Qt.ShiftModifier)
        if lane == "cue":
            self.pick.emit(i, mods)
        elif lane == "word":
            self.pick.emit(i, Qt.NoModifier)
            self.word_key = (i, j)
        else:
            uid = self.clips[i].uid
            ids = {uid}
            if shift and self.clip_index() is not None:
                first, last = sorted((self.clip_index(), i))
                ids = {
                    c.uid
                    for c in self.clips[first : last + 1]
                    if (c.kind == "voice") == (lane == "audio")
                }
                if ctrl:
                    ids.update(self.clip_ids)
            elif ctrl:
                ids = self.clip_ids ^ ids
            self.chooseSet.emit(self.picked if ctrl else frozenset(), ids, None, uid)
        self.changed.emit()
        self.update()

    @property
    def busy(self):
        return bool(
            self.drag or self.pan or self.scrubbing or self.box_origin is not None
        )

    def abandon(self):
        self.drag = self.trial = self.pan = self.drop = self.hint = None
        self.scrubbing = False
        self.deferred_pick = self.box_origin = self.box = self.pending_set = None
        self.blade = self.hover = None
        self.pulse.stop()
        self.setCursor(Qt.CrossCursor if self.mode == "B" else Qt.ArrowCursor)
        self.update()

    def set_mode(self, mode):
        self.abandon()
        self.mode = mode
        self.setCursor(Qt.CrossCursor if mode == "B" else Qt.ArrowCursor)
        self.setFocus()
        self.changed.emit()
        self.update()

    def keyPressEvent(self, e):
        key, mods = e.key(), e.modifiers()
        basic = {
            Qt.Key_Space: "Play",
            Qt.Key_Insert: "Add at playhead",
            Qt.Key_N: "Snap",
            Qt.Key_Up: "Previous edit",
            Qt.Key_Down: "Next edit",
            Qt.Key_Home: "Home",
            Qt.Key_End: "End",
            Qt.Key_Left: "Frame back",
            Qt.Key_Right: "Frame forward",
            Qt.Key_J: "Reverse",
            Qt.Key_K: "Stop",
            Qt.Key_L: "Forward",
            Qt.Key_Return: "Edit",
            Qt.Key_Enter: "Edit",
        }
        if key == Qt.Key_Escape:
            editing = self.busy
            if self.drag:
                self.set_view(self.view_start)
            self.abandon()
            if not editing:
                if self.mode != "A":
                    self.set_mode("A")
                else:
                    self.command.emit("Clear selection")
        elif self.busy:
            super().keyPressEvent(e)
            return
        elif not mods and key in (Qt.Key_A, Qt.Key_T, Qt.Key_B):
            self.set_mode({Qt.Key_A: "A", Qt.Key_T: "T", Qt.Key_B: "B"}[key])
        elif mods == Qt.ControlModifier and key in (Qt.Key_C, Qt.Key_V, Qt.Key_X):
            self.command.emit(
                {Qt.Key_C: "Copy", Qt.Key_V: "Paste", Qt.Key_X: "Cut selection"}[key]
            )
        elif mods == Qt.ControlModifier and key == Qt.Key_B:
            self.command.emit("Blade at playhead")
        elif mods == Qt.ShiftModifier and key == Qt.Key_Z:
            self.command.emit("Toggle fit")
        elif mods in (Qt.NoModifier, Qt.ShiftModifier) and key in (
            Qt.Key_Delete,
            Qt.Key_Backspace,
        ):
            self.command.emit("Ripple" if mods or key == Qt.Key_Delete else "Delete")
        elif mods in (Qt.NoModifier, Qt.ShiftModifier) and key in (
            Qt.Key_Comma,
            Qt.Key_Period,
            Qt.Key_Less,
            Qt.Key_Greater,
        ):
            sign = -1 if key in (Qt.Key_Comma, Qt.Key_Less) else 1
            self.nudge(sign * round((5000 if mods else 1000) / self.fps))
        elif key in (Qt.Key_Left, Qt.Key_Right) and mods in (
            Qt.ControlModifier,
            Qt.ShiftModifier,
        ):
            self.nudge(
                (1 if key == Qt.Key_Right else -1)
                * (1 if mods == Qt.ControlModifier else 10)
            )
        elif not mods and key in basic:
            self.command.emit(basic[key])
        else:
            super().keyPressEvent(e)
            return
        e.accept()

    def nudge(self, delta):
        self.trimming.emit()
        k = self.clip_index()
        if self.clip_ids and (len(self.clip_ids) > 1 or self.picked):
            self.groupEdited.emit(
                *move_group(self.cues, self.clips, self.picked, self.clip_ids, delta)
            )
        elif k is not None:
            a = list(positions(self.clips))[k][2]
            self.clipsEdited.emit(relocate_clip(self.clips, k, a + delta))
        elif self.word_key:
            i, j = self.word_key
            result = word_edit(self.cues, i, j, delta)
            self.edited.emit(result, i, j, "Word timing")
        elif self.picked:
            if len(self.picked) > 1:
                rows, i = move_selection(self.cues, self.picked, delta), self.selected
            else:
                rows, i = move_cue(self.cues, self.selected, delta)
            self.edited.emit(
                rows,
                i,
                -1,
                "Move selection" if len(self.picked) > 1 else "Shift timing",
            )

    def mouseDoubleClickEvent(self, e):
        if e.button() != Qt.LeftButton or self.mode == "B":
            return
        if e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
            self.mousePressEvent(e)
            return
        self.abandon()
        hit = self.hit(e.position())
        if hit:
            self.choose(hit)
            if hit[0] in ("audio", "video"):
                self.arrange.emit(hit[1])
            else:
                self.scrub.emit(
                    (ceil(hit[3] * self.fps / 1000) * 1000 / self.fps) / self.length
                )
                self.command.emit("Edit")
        elif 29 <= e.position().y() <= 68:
            self.scrub.emit(self.time(e.position().x()) / self.length)
            self.command.emit("Add at playhead")
        elif e.position().y() > 68:
            self.command.emit("Media")

    def is_selected(self, hit):
        if hit[0] == "cue":
            return hit[1] in self.picked and not self.word_key
        if hit[0] == "word":
            return self.word_key == (hit[1], hit[2])
        return self.clips[hit[1]].uid in self.clip_ids

    def menu(self, e, hit):
        self.abandon()
        if hit and not self.is_selected(hit):
            self.choose(hit)
        m = QMenu(self)
        if hit and hit[0] in ("video", "audio"):
            actions = ["Clips", "Split", "Duplicate", "Delete", "Media"]
        elif hit and hit[0] == "word":
            actions = ["Edit", "Add", "Delete", "Word timing"]
        elif hit:
            actions = [
                "Edit",
                "Select all",
                "Select same style",
                "Style all",
                "Add at playhead",
                "Duplicate",
                "Split",
                "Merge",
                "Word timing",
                "Copy style",
                "Paste style",
                "Delete",
            ]
        else:
            actions = ["Add at playhead", "Media", "Clips", "Fit"]
        if hit and hit[0] != "word":
            actions.insert(actions.index("Delete") + 1, "Ripple")
            actions[1:1] = ["Copy", "Cut selection", "Paste"]
        elif not hit:
            actions.insert(0, "Paste")
        for a in actions:
            m.addAction(self.t(a)).triggered.connect(
                lambda _, k=a: self.command.emit(k)
            )
        m.setAttribute(Qt.WA_DeleteOnClose)
        m.popup(e.globalPosition().toPoint())

    def mousePressEvent(self, e):
        if not self.cues:
            return
        QToolTip.hideText()
        self.setFocus()
        self.abandon()
        x = e.position().x()
        hit = self.hit(e.position())
        if e.button() == Qt.RightButton:
            self.menu(e, hit)
            return
        if e.button() == Qt.MiddleButton:
            self.pan = (x, self.offset)
            self.setCursor(Qt.ClosedHandCursor)
            return
        if e.button() != Qt.LeftButton:
            return
        mods = e.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier)
        self.trimming.emit()
        if e.position().y() < 27:
            if not mods:
                self.scrubbing = True
                self.scrub.emit(self.time(x) / self.length)
            return
        if self.mode == "B" and not mods:
            if hit:
                self.cut.emit(hit[0], hit[1], self.time(x))
            return
        if not hit:
            self.box_origin = e.position()
            self.box_mods = mods
            self.setCursor(Qt.CrossCursor)
            return
        self.anchor_ms = self.ms
        if mods or (
            self.is_selected(hit)
            and len(self.picked) + len(self.clip_ids) > 1
            and not hit[5]
        ):
            self.deferred_pick = (hit, mods)
        else:
            self.choose(hit)
        self.drag = hit
        self.origin = self.pointer = x
        self.view_start = self.offset
        self.make_copy = (
            bool(e.modifiers() & Qt.AltModifier) and not hit[5] and hit[0] != "word"
        )
        self.roll = self.mode == "T" or bool(e.modifiers() & Qt.AltModifier)
        self.ripple = bool(e.modifiers() & Qt.ShiftModifier)
        self.setCursor(Qt.SizeHorCursor if hit[5] else Qt.ClosedHandCursor)

    def box_preview(self, point):
        """Calculate from the initial state, so reversing a drag undoes the preview."""
        anchor = self.box_origin
        if self.box is None and (point - anchor).manhattanLength() < self.slop:
            return
        box = QRectF(anchor, point).normalized()
        if box.height() < 6:
            box.adjust(0, -3, 0, 3)
        if box.width() < 2:
            box.adjust(-1, 0, 1, 0)
        self.box = box
        a, b = self.time(box.left()), self.time(box.right())
        lanes = {
            k
            for k, (y, h) in self.lanes.items()
            if box.top() <= y + h and box.bottom() >= y
        }
        rows, ids = set(), set()
        if "cue" in lanes:
            i = bisect_right(self.cues, a, key=lambda c: c.end)
            while i < len(self.cues) and self.cues[i].start < b:
                rows.add(i)
                i += 1
        for _, c, left, right in positions(self.clips):
            if (
                ("audio" if c.kind == "voice" else "video") in lanes
                and left < b
                and right > a
            ):
                ids.add(c.uid)
        if self.box_mods & Qt.ControlModifier:
            rows.symmetric_difference_update(self.picked)
            ids.symmetric_difference_update(self.clip_ids)
        elif self.box_mods & Qt.ShiftModifier:
            rows.update(self.picked)
            ids.update(self.clip_ids)
        self.pending_set = (rows, ids)
        self.update()

    def group_drag(self):
        return (
            self.drag
            and self.drag[0] != "word"
            and not self.drag[5]
            and not self.ripple
            and self.is_selected(self.drag)
            and len(self.picked) + len(self.clip_ids) > 1
        )

    def advance(self):
        speed = (
            -1 if self.pointer < 14 else 1 if self.pointer > self.width() - 14 else 0
        )
        if self.drag and speed:
            self.set_view(self.offset + speed * self.span * 0.018)
            self.preview(self.pointer)
        else:
            self.pulse.stop()

    def snap_delta(self, delta):
        self.magnet = None
        if not self.snap or self.bypass:
            return delta
        lane, i, j, a, b, edge = self.drag
        group = self.group_drag()
        real = [self.anchor_ms, 0, self.media_ms]
        for n in range(max(0, i - 3) if lane in ("cue", "word") else 0, len(self.cues)):
            c = self.cues[n]
            if c.start > max(b + delta, self.offset + self.span) + self.rate * 10:
                break
            if group and n in self.picked:
                continue
            if n != i or lane not in ("cue", "word"):
                real.extend((c.start, c.end))
        for k, c, left, right in positions(self.clips):
            if group and c.uid in self.clip_ids:
                continue
            if lane in ("cue", "word") or k != i:
                real.extend((left, right))
        if edge == "slip":
            return delta
        side = (edge or "").split("-")[-1]
        probes = [a] if side == "left" else [b] if side == "right" else [a, b]
        if self.peaks and lane in ("cue", "word") and edge != "right":
            p = round((a + delta) / 20)
            for k in range(max(2, p - 3), min(len(self.peaks), p + 4)):
                if self.peaks[k] >= 30 and max(self.peaks[k - 2 : k]) < 18:
                    real.append(k * 20)
        gap, mark = min(
            (
                (point - (value + delta), point)
                for value in probes
                for point in real
                if point is not None
            ),
            key=lambda v: abs(v[0]),
        )
        if abs(gap) <= min(self.rate * 6, 85):
            self.magnet = mark
            return round(delta + gap)
        return delta

    def preview(self, x):
        lane, i, j, a, b, edge = self.drag
        delta = self.snap_delta(
            round((x - self.origin) * self.rate + self.offset - self.view_start)
        )
        self.trial = None
        try:
            if self.make_copy:
                first = min(
                    [self.cues[k].start for k in self.picked]
                    + [
                        x0
                        for _, c, x0, _ in positions(self.clips)
                        if c.uid in self.clip_ids
                    ]
                )
                value = max(0, first + delta)
                self.trial = ("copy", value, i, j)
                self.hint = (value, value - first)
                self.update()
                return
            if self.group_drag() and self.clip_ids:
                rows, media = move_group(
                    self.cues, self.clips, self.picked, self.clip_ids, delta
                )
                start = rows[i].start if lane == "cue" else list(positions(media))[i][2]
                self.trial = ("group", (rows, media), i, j)
                self.hint = (start, start - a)
                self.update()
                return
            if lane == "cue":
                if edge:
                    result = trim(
                        self.cues,
                        i,
                        edge == "left",
                        (a if edge == "left" else b) + delta,
                        self.roll,
                    )
                else:
                    if i in self.picked and len(self.picked) > 1 and not self.ripple:
                        result = move_selection(self.cues, self.picked, delta)
                    else:
                        result, i = move_cue(self.cues, i, delta, self.ripple)
                unit = result[i]
            elif lane == "word":
                result = word_edit(self.cues, i, j, delta, edge)
                unit = result[i].words()[j]
            else:
                minimum = ceil(1000 / self.fps)
                if self.mode == "T":
                    result = smart_trim(self.clips, i, edge, delta, minimum)
                elif edge:
                    result = trim_clip(self.clips, i, edge == "left", delta, minimum)
                else:
                    result = relocate_clip(self.clips, i, a + delta)
                uid = self.clips[i].uid
                i = next(k for k, c in enumerate(result) if c.uid == uid)
                start, end = list(positions(result))[i][2:]
            if lane in ("cue", "word"):
                start, end = unit.start, unit.end
            self.trial = (lane, result, i, j)
            if edge == "slip":
                change = result[i].start - self.clips[i].start
                self.hint = (max(a, min(b, self.time(x))), change)
            elif edge == "ripple-left":
                self.hint = (start, b - end)
            else:
                right = (edge or "").endswith("right")
                value = end if right else start
                self.hint = (value, value - (b if right else a))
        except ValueError:
            self.hint = None
        self.update()

    def mouseMoveEvent(self, e):
        x = e.position().x()
        if self.drag:
            self.pointer = x
            self.bypass = bool(e.modifiers() & Qt.ControlModifier)
            if abs(x - self.origin) >= self.slop or self.trial:
                if self.deferred_pick and not self.is_selected(self.drag):
                    self.choose(self.drag)
                    self.deferred_pick = None
                self.preview(x)
                if x < 14 or x > self.width() - 14:
                    self.pulse.start()
        elif self.pan:
            self.set_view(self.pan[1] + (self.pan[0] - x) * self.rate)
        elif self.scrubbing:
            self.scrub.emit(self.time(x) / self.length)
        elif self.box_origin is not None:
            self.box_preview(e.position())
        else:
            h = self.hit(e.position())
            if self.mode == "B":
                self.blade = (x, h[0]) if h else None
                self.setCursor(Qt.CrossCursor if h else Qt.ArrowCursor)
                self.update()
                self.setToolTip(
                    self.t("Blade") + "   B    ·    " + self.t("Selection") + "   A"
                )
                return
            if not h:
                ruler = e.position().y() < 27
                self.setCursor(Qt.PointingHandCursor if ruler else Qt.ArrowCursor)
                self.setToolTip(self.t("Ruler hint" if ruler else "Box hint"))
            if h != self.hover:
                self.hover = h
                self.update()
                self.setCursor(
                    Qt.SplitHCursor
                    if h and h[5] == "slip"
                    else Qt.SizeAllCursor
                    if h and h[5] == "slide"
                    else Qt.SizeHorCursor
                    if h and h[5]
                    else Qt.OpenHandCursor
                    if h
                    else Qt.PointingHandCursor
                    if e.position().y() < 27
                    else Qt.ArrowCursor
                )
                if h:
                    lane, i, j, a, b, edge = h
                    title = (
                        self.clips[i].title
                        if lane in ("video", "audio")
                        else self.cues[i].words()[j].text
                        if j is not None
                        else self.cues[i].text or self.t("Empty")
                    )
                    self.setToolTip(
                        f"{title[:140]}\n{stamp(a)}  –  {stamp(b)}\n"
                        + (
                            (
                                self.cues[i].look["name"] + "   ·   "
                                if self.cues[i].look
                                else ""
                            )
                            + self.t("Pick captions")
                            + "\n"
                            if lane == "cue"
                            else ""
                        )
                        + (
                            self.t(edge.split("-")[0].title() + " tool")
                            if self.mode == "T" and lane in ("video", "audio")
                            else self.t("Drag hint")
                        )
                    )

    def leaveEvent(self, e):
        self.hover = self.blade = None
        self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MiddleButton and self.pan:
            self.mouseMoveEvent(e)
            self.abandon()
        if e.button() != Qt.LeftButton:
            return
        if self.scrubbing:
            self.scrub.emit(self.time(e.position().x()) / self.length)
            self.abandon()
            self.scrubFinished.emit()
        elif self.box_origin is not None:
            self.box_preview(e.position())
            pending = self.pending_set
            mods = self.box_mods
            self.abandon()
            if pending is not None:
                self.chooseSet.emit(*pending, None, None)
            elif not mods:
                self.command.emit("Clear selection")
        elif self.drag:
            self.mouseMoveEvent(e)
            trial = self.trial
            edge = self.drag[5]
            pending = self.deferred_pick
            multi = self.group_drag()
            self.abandon()
            if not trial and pending:
                self.choose(*pending)
            if trial:
                lane, result, i, j = trial
                if lane == "copy":
                    self.duplicateAt.emit(result)
                elif lane == "group":
                    self.groupEdited.emit(*result)
                elif lane in ("video", "audio"):
                    self.clipsEdited.emit(result)
                else:
                    self.edited.emit(
                        result,
                        i,
                        j if j is not None else -1,
                        "Word timing"
                        if j is not None
                        else "Duration"
                        if edge
                        else "Move selection"
                        if multi
                        else "Shift timing",
                    )

    def wheelEvent(self, e):
        if not self.busy:
            delta = e.angleDelta().y() or e.angleDelta().x()
            if delta and e.modifiers() & Qt.AltModifier:
                self.zoomRequest.emit(
                    self.zoom * 2 if delta > 0 else self.zoom // 2,
                    self.fraction(e.position().x()),
                )
            elif delta:
                self.set_view(self.offset - delta * self.span / 1200)
        e.accept()

    def dragEnterEvent(self, e):
        data = e.mimeData()
        if data.hasFormat(LOOK) or (
            data.hasUrls()
            and all(
                u.isLocalFile()
                and Path(u.toLocalFile()).suffix.lower() in MEDIA + STILLS
                for u in data.urls()
            )
        ):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        ms = self.time(e.position().x())
        if e.mimeData().hasFormat(LOOK) and self.cue_at(ms) is None:
            self.drop = None
            e.ignore()
        else:
            self.drop = ms
            e.acceptProposedAction()
        self.update()

    def dragLeaveEvent(self, e):
        self.drop = None
        self.update()

    def dropEvent(self, e):
        self.drop = None
        self.update()
        data = e.mimeData()
        ms = self.time(e.position().x())
        if data.hasFormat(LOOK):
            i = self.cue_at(ms)
            if i is None:
                return
            try:
                n = int(bytes(data.data(LOOK)))
            except (ValueError, OverflowError):
                return
            if not 0 <= n < 100000:
                return
            self.lookDrop.emit(i, n)
        elif data.hasUrls():
            paths = [Path(u.toLocalFile()) for u in data.urls() if u.isLocalFile()]
            if not paths or any(p.suffix.lower() not in MEDIA + STILLS for p in paths):
                return
            self.placed.emit(paths, ms)
        else:
            return
        self.setFocus()
        e.setDropAction(Qt.CopyAction)
        e.accept()

    def paintEvent(self, event):
        from .lanes import draw_lanes

        if not self.cues:
            return
        p = QPainter(self)
        try:
            draw_lanes(self, p)
        finally:
            p.end()
