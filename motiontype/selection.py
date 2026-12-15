"""Shared caption selection for the list, timeline, inspector and preset gallery."""

from dataclasses import replace
from zlib import crc32

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QSignalBlocker, Qt
from PySide6.QtWidgets import QListWidget

TRACK, SINGLE, GROUP, ALL = range(4)
PLACEMENT = ("x", "y", "margin", "align")
SWATCHES = (
    "#c7a0ff",
    "#78cbff",
    "#ffa995",
    "#ef86c9",
    "#f6cf72",
    "#7fe3d8",
    "#96e583",
    "#adacff",
    "#f59e70",
    "#80c3f5",
)


def tint(style):
    return SWATCHES[crc32(style["name"].encode()) % len(SWATCHES)]


def targets(t, total, amount, index=None):
    return [
        t("Track"),
        t("This cue") + (f"  #{index + 1}" if index is not None and amount else ""),
        t("Selection") + f" · {amount}",
        t("All captions") + f" · {total}",
    ]


class CaptionList(QListWidget):
    def __init__(self, e):
        super().__init__()
        self.e = e
        self.setSelectionMode(QListWidget.ExtendedSelection)
        self.setMouseTracking(True)
        self.picking = None
        self.setToolTip(e.trx("Pick captions"))

    def mousePressEvent(self, event):
        self.picking = None
        it = self.itemAt(event.position().toPoint())
        if not it:
            return
        i = self.row(it)
        self.setFocus()
        if event.button() == Qt.LeftButton:
            self.picking = i
            self.e.choose_caption(i, event.modifiers())
        elif event.button() == Qt.RightButton and i not in self.e.picked:
            self.e.choose_caption(i)
        event.accept()

    def mouseMoveEvent(self, event):
        if self.picking is not None and event.buttons() & Qt.LeftButton:
            point = event.position().toPoint()
            v = self.verticalScrollBar()
            if point.y() < 0:
                v.setValue(v.value() - 25)
            if point.y() >= self.viewport().height():
                v.setValue(v.value() + 25)
            point.setY(max(0, min(self.viewport().height() - 1, point.y())))
            it = self.itemAt(point)
            if it and self.picking != self.row(it):
                self.picking = self.row(it)
                self.e.choose_caption(
                    self.picking,
                    Qt.ShiftModifier | (event.modifiers() & Qt.ControlModifier),
                )
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.picking = None
        event.accept()

    def mouseDoubleClickEvent(self, event):
        it = self.itemAt(event.position().toPoint())
        if it and event.button() == Qt.LeftButton:
            if event.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
                self.e.choose_caption(self.row(it), event.modifiers())
                event.accept()
                return
            self.e.choose_caption(self.row(it), seek=True)
            self.e.timeline_action("Edit")
        event.accept()

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Home, Qt.Key_End):
            n = self.count() - 1
            i = {
                Qt.Key_Up: max(0, self.e.index - 1),
                Qt.Key_Down: min(n, self.e.index + 1),
                Qt.Key_Home: 0,
                Qt.Key_End: n,
            }[key]
            self.e.choose_caption(i, event.modifiers())
        elif key == Qt.Key_Delete:
            self.e.remove_cue()
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            self.e.timeline_action("Edit")
        elif key == Qt.Key_Escape:
            self.e.single_caption()
        else:
            super().keyPressEvent(event)
            return
        event.accept()


class Selection:
    def remember_pick(self):
        t = self.timeline
        return (
            self.picked,
            self.pick_anchor,
            self.scope.currentIndex(),
            t.offset,
            t.manual,
            t.clip_ids,
            t.clip_id,
            t.word_key,
            self.inspecting,
        )

    def restore_pick(self, context):
        if not context:
            return
        chosen, anchor, scope, offset, manual, ids, active, word, inspecting = context
        t = self.timeline
        t.set_view(offset)
        if chosen and (self.index not in chosen or max(chosen) >= len(self.cues)):
            return
        self.picked, self.pick_anchor = chosen, anchor
        t.manual = manual
        t.select_media(ids, active)
        t.word_key = (
            word
            if word
            and word[0] == self.index
            and word[1] < len(self.cues[self.index].words())
            else None
        )
        self.sync_pick(scope)
        self.sync_style()
        self.tool_state()
        if inspecting:
            self.preview_selection()

    def sync_pick(self, scope):
        t = self.trx
        n = len(self.picked)
        total = len(self.cues)
        multi = n > 1
        every = n == total and scope == ALL
        for field in (self.edit, self.start, self.duration, self.timing, self.tabs):
            field.setEnabled(bool(n))
        self.timeline.picked = self.picked
        self.timeline.selected = self.index
        self.timeline.update()
        with QSignalBlocker(self.list):
            model = self.list.model()
            ranges = QItemSelection()
            first = last = None
            for k in sorted(self.picked):
                if first is None:
                    first = k
                elif k != last + 1:
                    ranges.select(model.index(first, 0), model.index(last, 0))
                    first = k
                last = k
            if first is not None:
                ranges.select(model.index(first, 0), model.index(last, 0))
            self.list.selectionModel().select(
                ranges, QItemSelectionModel.ClearAndSelect
            )
            self.list.setCurrentRow(
                self.index if n else -1, QItemSelectionModel.NoUpdate
            )
        if n:
            self.list.scrollToItem(self.list.item(self.index))
        self.counter.setText(
            f"✓ {n} / {total}" if multi or not n else f"{self.index + 1} / {total}"
        )
        self.counter.setToolTip(t("Pick captions"))
        self.all_button.setChecked(every)
        self.all_button.setText(("✓  " if every else "") + t("Select all"))
        self.all_button.setToolTip(t("Select all") + "   Ctrl+A\n" + t("Pick captions"))
        self.batch_count.setText(("Esc" if multi else "Ctrl / Shift"))
        self.batch_count.setToolTip(t("Pick captions"))
        with QSignalBlocker(self.scope):
            for k, txt in enumerate(targets(t, total, n, self.index)):
                self.scope.setItemText(k, txt)
            self.scope.model().item(GROUP).setEnabled(multi)
            self.scope.setCurrentIndex(scope)
        self.scope.setToolTip(self.scope.currentText() + "\n" + t("Pick captions"))
        self.browser.hint.setText(
            ("✓  " + t("Selection") + f"   {n} / {total}   ·   Esc")
            if multi
            else f"{self.scope.currentText()}    ·    {self.cues[self.index].text[:30]}"
            if n
            else t("Pick captions")
        )
        self.browser.hint.setToolTip(t("Style hint") + "\n" + t("Pick captions"))
        if self.browser.hint.objectName() != ("mint" if multi else "muted"):
            self.browser.hint.setObjectName("mint" if multi else "muted")
            self.browser.hint.style().unpolish(self.browser.hint)
            self.browser.hint.style().polish(self.browser.hint)

    def pick_set(self, chosen, i, *, anchor=None, seek=False, scope=None):
        if not chosen:
            return
        self.finish_audition()
        self.stop()
        self.timeline.clip_id = self.timeline.word_key = None
        self.timeline.manual = True
        self.picked = frozenset(chosen)
        self.pick_anchor = i if anchor is None else anchor
        if scope is None:
            scope = SINGLE if len(chosen) == 1 else GROUP
        self.show_cue(i, scope)
        if seek:
            self.seek(self.cue_frame(i), reveal=True)
        elif scope != TRACK:
            self.preview_selection()
        if len(chosen) > 1:
            self.note(
                self.trx("Selection") + f"   {len(chosen)} / {len(self.cues)}   ·   Esc"
            )

    def clear_picks(self):
        self.finish_audition()
        self.timeline.clip_id = self.timeline.word_key = None
        self.timeline.manual = True
        self.picked = frozenset()
        self.group = None
        self.sync_pick(SINGLE)
        self.sync_style()
        self.tool_state()
        if self.inspecting:
            self.inspecting = False
            self.render_caption()

    def choose_caption(self, i, mods=Qt.NoModifier, seek=False):
        if self.loading or not 0 <= i < len(self.cues):
            return
        ctrl = bool(mods & Qt.ControlModifier)
        if mods & Qt.ShiftModifier and self.picked:
            a = self.pick_anchor
            chosen = set(range(min(a, i), max(a, i) + 1))
            if ctrl:
                chosen.update(self.picked)
            self.pick_set(chosen, i, anchor=a, seek=seek)
        elif ctrl:
            chosen = self.picked ^ {i}
            if not chosen:
                self.clear_picks()
                return
            focus = (
                i
                if i in chosen
                else self.index
                if self.index in chosen
                else min(chosen, key=lambda k: abs(k - i))
            )
            self.pick_set(chosen, focus, seek=seek)
        else:
            self.pick_set({i}, i, seek=seek)

    def single_caption(self):
        self.pick_set({self.index}, self.index, seek=False)

    def select_all_captions(self):
        self.pick_set(range(len(self.cues)), self.index, seek=False, scope=ALL)

    def toggle_all(self):
        if len(self.picked) == len(self.cues) and self.scope.currentIndex() == ALL:
            self.single_caption()
        else:
            self.select_all_captions()

    def select_same(self):
        source = self.cues[self.index].look or self.global_style
        matches = {
            k
            for k, c in enumerate(self.cues)
            if (c.look or self.global_style) == source
        }
        self.pick_set(matches, self.index, seek=False)

    def style_everywhere(self):
        chosen = (self.cues[self.index].look or self.global_style).copy()
        self.select_all_captions()
        self.apply_preset(chosen, ALL)

    def cycle_presets(self, order, all_rows=False, keep=False):
        if not order:
            return
        rows = range(len(self.cues)) if all_rows else sorted(self.picked)
        updates = {}
        for i in rows:
            c = self.cues[i]
            if not c.text.strip():
                continue
            look = self.presets[order[len(updates) % len(order)]].copy()
            if keep:
                look.update({k: (c.look or self.global_style)[k] for k in PLACEMENT})
            updates[i] = look
        if not updates or all(self.cues[k].look == v for k, v in updates.items()):
            return
        self.remember("Cycle styles")
        if all_rows:
            self.select_all_captions()
        self.apply_rows(updates)
        self.sync_style()
        self.note(
            self.trx("Cycle styles")
            + f"   {len(order)} → {len(updates)} CC   ·   Ctrl+Z"
        )

    def style_targets(self):
        scope = self.scope.currentIndex()
        if scope == ALL:
            return range(len(self.cues))
        if scope == GROUP:
            return self.picked
        return (self.index,)

    def mark_item(self, i):
        it = self.list.item(i)
        style = self.cues[i].look
        it.setText(self.caption(i))
        it.setData(Qt.UserRole, tint(style) if style else None)
        it.setData(Qt.UserRole + 1, (style or self.global_style)["name"])
        it.setToolTip(
            (style or self.global_style)["name"] + "\n" + self.trx("Pick captions")
        )

    def apply_rows(self, proposed):
        with QSignalBlocker(self.list):
            for i, style in proposed.items():
                if self.cues[i].look == style:
                    if not style and not self.list.item(i).toolTip().startswith(
                        self.global_style["name"] + "\n"
                    ):
                        self.mark_item(i)
                    continue
                self.cues[i] = replace(self.cues[i], look=style)
                self.mark_item(i)
        self.detach_btn.setEnabled(any(self.cues[k].look for k in self.style_targets()))
        self.redraw()

    def set_style(self, style, *, fields=None, keep=False):
        scope = self.scope.currentIndex()
        if scope == TRACK:
            changed_name = self.global_style["name"] != style["name"]
            self.global_style = style.copy()
            if changed_name:
                for i, c in enumerate(self.cues):
                    if not c.look:
                        self.mark_item(i)
            self.redraw()
            return
        if scope == SINGLE:
            if self.picked != {self.index}:
                return
            local = style.copy()
            if keep:
                original = self.cues[self.index].look or self.global_style
                local.update({k: original[k] for k in PLACEMENT})
            self.inspecting = not self.timer.isActive()
            self.apply_rows({self.index: local})
            return
        # A property edit updates just those keys. A full preset replaces the look.
        # Preserve a local placement for every caption when Keep position is on.
        old = self.global_style
        if scope == ALL:
            self.global_style = (
                (old | {k: style[k] for k in fields}) if fields else style.copy()
            )
            if keep:
                self.global_style.update({k: old[k] for k in PLACEMENT})
        proposed = {}
        for i in self.style_targets():
            original = self.cues[i].look or old
            new = original | {k: style[k] for k in fields} if fields else style.copy()
            if keep:
                new.update({k: original[k] for k in PLACEMENT})
            proposed[i] = None if scope == ALL and new == self.global_style else new
        self.apply_rows(proposed)

    def begin_number(self):
        self.stop()
        self.finish_audition()
        self.group = None
        self.number_edit = (
            self.snapshot(),
            self.remember_pick(),
            list(self.undo_stack),
            list(self.redo_stack),
            self.dirty,
        )

    def end_number(self, cancel):
        if self.number_edit is None:
            return
        before, context, undo, redo, dirty = self.number_edit
        self.number_edit = None
        self.group = None
        if cancel or self.snapshot() == before:
            if self.snapshot() != before:
                self.restore(before)
                self.restore_pick(context)
            self.undo_stack, self.redo_stack = undo, redo
            self.dirty = dirty
            self.update_history()
            self.saved_state("Saving" if dirty else "Saved")
        elif len(self.picked) > 1:
            self.note(self.scope.currentText() + "   ·   Ctrl+Z")
