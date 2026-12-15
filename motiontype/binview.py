"""An editable shot list, plus one independent narration channel."""

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from .cues import stamp
from .media import FILTER
from .scrub import ScrubSpin
from .sequence import inspect_clip, length, ordered, positions
from .widgets import button, label, row


class ShotList(QDialog):
    def __init__(self, editor, current=0):
        super().__init__(editor)
        self.e = editor
        self.t = t = editor.trx
        self.setWindowTitle(t("Clips"))
        self.resize(710, 510)
        self.clips = list(editor.clips)
        self.index = -1
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        self.stats = label("", "mint")
        layout.addLayout(
            row(
                label(t("Clips"), "section"),
                None,
                self.stats,
                button("＋  " + t("Add"), self.add, "browse"),
            )
        )
        self.list = QListWidget()
        self.list.setMinimumHeight(160)
        self.list.setLayoutDirection(Qt.LeftToRight)
        self.list.currentRowChanged.connect(self.select)
        layout.addWidget(self.list, 1)
        self.up = button("↑", lambda: self.move(-1), "icon", t("Previous"))
        self.down = button("↓", lambda: self.move(1), "icon", t("Next"))
        self.dup = button(t("Duplicate"), self.duplicate)
        self.swap = button(t("Replace"), self.swap_file)
        self.remove = button(t("Delete"), self.delete)
        layout.addLayout(
            row(self.up, self.down, self.dup, None, self.swap, self.remove)
        )
        self.trim_in = ScrubSpin(t, 10)
        self.span = ScrubSpin(t, 10)
        for field in (self.trim_in, self.span):
            field.setKeyboardTracking(False)
            field.setSuffix(" ms")
            field.setSingleStep(100)
            field.setMinimumWidth(122)
            field.setLayoutDirection(Qt.LeftToRight)
        self.trim_in.valueChanged.connect(self.edit)
        self.span.valueChanged.connect(self.edit)
        self.gap = ScrubSpin(t, 10)
        self.gain = ScrubSpin(t)
        self.gap.setRange(0, 359999998)
        self.gap.setSuffix(" ms")
        self.gain.setRange(0, 300)
        self.gain.setSuffix(" %")
        for control in (self.gap, self.gain):
            control.setKeyboardTracking(False)
            control.valueChanged.connect(self.edit)
        layout.addLayout(
            row(
                label(t("Start"), "muted"),
                self.trim_in,
                None,
                label(t("Duration"), "muted"),
                self.span,
            )
        )
        layout.addLayout(
            row(
                label(t("Gap"), "muted"),
                self.gap,
                None,
                label(t("Volume"), "muted"),
                self.gain,
            )
        )
        self.message = label("", "muted")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.apply_btn = button(t("Apply"), self.apply, "primary")
        layout.addLayout(
            row(None, button(t("Cancel"), self.reject, "quiet"), self.apply_btn)
        )
        self.refresh(current)

    def refresh(self, index):
        with QSignalBlocker(self.list):
            self.list.clear()
            for _ in self.clips:
                item = QListWidgetItem("")
                item.setSizeHint(QSize(10, 38))
                self.list.addItem(item)
            index = min(max(0, index), len(self.clips) - 1)
            self.list.setCurrentRow(index)
        self.select(index)

    def text(self):
        for i, c, start, _ in positions(self.clips):
            item = self.list.item(i)
            lane = {"voice": "A1   ♫", "video": "V1   ▶", "photo": "V1   ▧"}[c.kind]
            item.setText(
                f"  {lane}      {stamp(start)}    +  {c.duration / 1000:.3f} s      {'⚠  ' if not c.online else ''}{c.title}"
            )
            item.setToolTip(str(c.path or self.t("Replace")))
        self.stats.setText(f"{len(self.clips)}    ·    {stamp(length(self.clips))}")
        self.message.setText(
            self.t("Voice priority")
            if any(c.kind == "voice" for c in self.clips)
            else self.t("Arrange clips")
        )
        self.apply_btn.setEnabled(True)

    def select(self, i):
        self.index = i
        c = self.clips[i] if i >= 0 else None
        self.up.setEnabled(
            bool(
                c
                and i > 0
                and (c.kind == "voice") == (self.clips[i - 1].kind == "voice")
            )
        )
        self.down.setEnabled(
            bool(
                c
                and i + 1 < len(self.clips)
                and (c.kind == "voice") == (self.clips[i + 1].kind == "voice")
            )
        )
        self.dup.setEnabled(bool(c))
        self.gap.setEnabled(bool(c))
        self.gain.setEnabled(bool(c and c.audio))
        for control in (self.span, self.remove, self.swap):
            control.setEnabled(bool(c))
        self.trim_in.setEnabled(bool(c and c.kind != "photo"))
        if c:
            with (
                QSignalBlocker(self.trim_in),
                QSignalBlocker(self.span),
                QSignalBlocker(self.gap),
                QSignalBlocker(self.gain),
            ):
                self.gap.setValue(c.gap)
                self.gain.setValue(c.gain)
                self.trim_in.setRange(0, max(0, c.source - 100))
                self.trim_in.setValue(c.start)
                self.span.setRange(min(100, c.source - c.start), c.source - c.start)
                self.span.setValue(c.duration)
        self.text()

    def edit(self):
        if self.index < 0:
            return
        c = self.clips[self.index]
        start = self.trim_in.value()
        with QSignalBlocker(self.span):
            self.span.setMaximum(c.source - start)
        self.clips[self.index] = replace(
            c,
            start=start,
            duration=self.span.value(),
            gap=self.gap.value(),
            gain=self.gain.value(),
        )
        self.text()

    def move(self, delta):
        i = self.index
        j = i + delta
        if (
            i >= 0
            and 0 <= j < len(self.clips)
            and (self.clips[i].kind == "voice") == (self.clips[j].kind == "voice")
        ):
            self.clips[i], self.clips[j] = self.clips[j], self.clips[i]
            self.refresh(j)

    def duplicate(self):
        i = self.index
        if i >= 0:
            self.clips.insert(i + 1, replace(self.clips[i].duplicate(), gap=0))
            self.refresh(i + 1)

    def delete(self):
        if self.index >= 0:
            self.clips.pop(self.index)
            self.refresh(self.index)

    def add(self):
        files, _ = QFileDialog.getOpenFileNames(self, self.t("Media"), "", FILTER)
        if not files:
            return
        try:
            extra = [inspect_clip(p) for p in files]
            self.clips = list(ordered(self.clips + extra))
            self.refresh(self.clips.index(extra[0]))
        except (OSError, ValueError, RuntimeError) as exc:
            self.message.setText(str(exc))

    def swap_file(self):
        path, _ = QFileDialog.getOpenFileName(self, self.t("Replace"), "", FILTER)
        if not path or self.index < 0:
            return
        try:
            old = self.clips[self.index]
            new = inspect_clip(Path(path))
            if new.kind == old.kind and new.source >= old.start + old.duration:
                new = replace(
                    new,
                    start=old.start,
                    duration=old.duration,
                    gap=old.gap,
                    gain=old.gain,
                )
            clips = self.clips.copy()
            clips[self.index] = new
            self.clips = list(ordered(clips))
            self.refresh(self.clips.index(new))
        except (OSError, ValueError, RuntimeError) as exc:
            self.message.setText(str(exc))

    def apply(self):
        try:
            self.e.set_clips(ordered(self.clips))
        except (OSError, RuntimeError, ValueError) as exc:
            self.message.setText(str(exc))
            return
        self.accept()
