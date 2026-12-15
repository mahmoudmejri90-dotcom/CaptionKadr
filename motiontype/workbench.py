"""Timeline commands shared by keyboard, toolbar, pointer gestures and context menus."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QInputDialog

from .cues import Cue
from .editing import divide
from .groups import copy_block, insert_block, remove_group
from .render import frame_count
from .sequence import positions, split_clip
from .syncops import revise_word


class Workbench:
    def tool_state(self):
        if not hasattr(self, "word_btn"):
            return
        tl = self.timeline
        for mode, btn in self.mode_buttons.items():
            btn.setChecked(mode == tl.mode)
        self.delete_btn.setEnabled(bool(self.picked or tl.clip_ids or tl.word_key))
        self.word_btn.setChecked("word" in tl.lanes)
        self.expand_btn.setEnabled(bool(tl.media_ms))
        self.snap_btn.setChecked(tl.snap)
        self.expand_btn.setChecked(tl.expanded)
        scope = (
            "Clips"
            if tl.clip_index() is not None
            else "Words"
            if tl.word_key
            else "Cue"
        )
        self.delete_btn.setToolTip(
            self.trx("Delete")
            + "  ·  "
            + self.trx(scope)
            + "    Backspace"
            + "\n"
            + self.trx("Ripple")
            + "    Del"
        )
        if self.lane_ids:
            for lane, label in self.lane_ids.items():
                label.setVisible(lane in tl.lanes)
                if lane in tl.lanes:
                    y, h = tl.lanes[lane]
                    label.setGeometry(0, y + 1, 37, h - 2)

    def toggle_snap(self):
        self.timeline.snap = not self.timeline.snap
        self.tool_state()

    def toggle_waveform(self):
        self.timeline.expanded = not self.timeline.expanded
        self.timeline.adjust_lanes()

    def toggle_words(self):
        self.timeline.word_mode = "word" not in self.timeline.lanes
        self.timeline.adjust_lanes()

    def zoom_cue(self):
        c = self.cues[self.index]
        self.zoom(
            max(
                1,
                min(
                    256,
                    round(self.timeline.length / max(500, 1.55 * (c.end - c.start))),
                ),
            )
        )
        self.timeline.set_view((c.start + c.end - self.timeline.span) / 2)

    def edit_timing(self, rows, i, j, action):
        if rows == self.cues:
            return
        keep = self.remember_pick() if action == "Move selection" else None
        if keep:
            action = "Shift timing"
        self.remember(action)
        self.cues = list(rows)
        self.refresh(self.index if keep else i, frame=self.frame)
        self.restore_pick(keep)
        self.timeline.word_key = (i, j) if j >= 0 else None
        self.timeline.clip_id = None
        self.timeline.setFocus()
        self.tool_state()
        self.note(self.trx(action) + "   ·   Ctrl+Z")

    def pick_timeline(self, i, mods):
        tl = self.timeline
        ids, active = tl.clip_ids, tl.clip_id
        self.choose_caption(i, mods, seek=False)
        if mods & Qt.ControlModifier:
            tl.select_media(ids, active)
            self.tool_state()
        tl.setFocus()

    def choose_set(self, rows, ids, focus=None, active=None):
        if rows:
            i = (
                focus
                if focus in rows
                else self.index
                if self.index in rows
                else min(rows)
            )
            self.pick_set(rows, i)
        else:
            self.clear_picks()
        tl = self.timeline
        tl.select_media(ids, active)
        tl.setFocus()
        self.tool_state()
        tl.update()
        if ids:
            self.note(
                self.trx("Selection")
                + f"   {len(rows)} CC    ·    {len(ids)} "
                + self.trx("Clips")
            )

    def commit_group(self, rows, clips, delete=False):
        if rows == self.cues and clips == self.clips:
            return
        tl = self.timeline
        frame, offset = self.frame, tl.offset
        context = self.remember_pick()
        i = min(self.picked, default=self.index) if delete else self.index
        if clips != self.clips:
            self.set_clips(clips)
        else:
            self.remember("Delete" if delete else "Shift timing")
        self.cues = list(rows) or [Cue(0, 3000, "")]
        self.refresh(min(i, len(self.cues) - 1), frame=frame)
        if delete:
            self.clear_picks()
        else:
            self.restore_pick(context)
        tl.set_view(offset)
        tl.setFocus()
        self.note(self.trx("Delete" if delete else "Shift timing") + "   ·   Ctrl+Z")

    def copy_selection(self):
        tl = self.timeline
        if tl.word_key:
            return None
        return copy_block(self.cues, self.clips, self.picked, tl.clip_ids)

    def duplicate_at(self, ms):
        self.paste_block(self.copy_selection(), ms)

    def paste_block(self, block, ms):
        if not block:
            return
        try:
            rows, clips, picked, ids = insert_block(self.cues, self.clips, block, ms)
        except ValueError as exc:
            self.note(str(exc))
            return
        frame, offset = self.frame, self.timeline.offset
        if clips != self.clips:
            self.set_clips(clips)
        else:
            self.remember("Paste")
        self.cues = rows
        self.refresh(min(picked, default=self.index), frame=frame)
        self.choose_set(picked, ids)
        self.timeline.set_view(offset)
        self.note(self.trx("Paste") + "   ·   Ctrl+Z")

    def ruler_seek(self, fraction):
        self.finish_audition()
        self.stop()
        self.seek(
            round(fraction * self.timeline.length * self.fps / 1000), reveal=False
        )

    def toggle_fit(self):
        tl = self.timeline
        if tl.zoom > 1:
            tl.fit_view = (tl.zoom, tl.offset)
            self.zoom(1)
        elif tl.fit_view:
            z, x = tl.fit_view
            self.zoom(z)
            tl.set_view(x)
        else:
            self.zoom_cue()
        tl.setFocus()

    def edit_jump(self, key):
        if key in ("Home", "End"):
            frame = 0 if key == "Home" else self.frames - 1
        elif key in ("Frame back", "Frame forward"):
            frame = self.frame + (1 if key == "Frame forward" else -1)
        else:
            cuts = {
                frame_count(n, self.fps) for c in self.cues for n in (c.start, c.end)
            }
            cuts.update(
                frame_count(n, self.fps)
                for _, _, a, b in positions(self.clips)
                for n in (a, b)
            )
            frame = (
                max((f for f in cuts if f < self.frame), default=0)
                if key == "Previous edit"
                else min((f for f in cuts if f > self.frame), default=self.frames - 1)
            )
        self.seek(frame, reveal=True)
        if key in ("Home", "End", "Previous edit", "Next edit"):
            self.follow(navigate=True)

    def blade_cut(self, lane, i, ms):
        self.stop()
        self.finish_audition()
        tl = self.timeline
        if lane in ("audio", "video"):
            clips = list(self.clips)
            c = clips[i]
            left = list(positions(clips))[i][2]
            at = round(ms * self.fps / 1000) * 1000 / self.fps
            offset = round(at) - left
            if min(offset, c.duration - offset) < round(1000 / self.fps):
                self.note(self.trx("Split") + "   ·   " + self.trx("Position") + " ?")
                return
            clips[i : i + 1] = split_clip(c, offset)
            self.edit_clips(clips)
            self.choose_set(set(), {clips[i + 1].uid})
        else:
            try:
                pair = divide(self.cues[i], ms)
            except ValueError:
                self.note(self.trx("Split") + "   ·   " + self.trx("Words") + " ≥ 2")
                return
            self.remember("Split")
            self.cues[i : i + 1] = pair
            self.refresh(i + 1, frame=self.frame)
            self.choose_caption(i + 1)
        tl.setFocus()

    def blade_playhead(self):
        """Split intersecting selected tracks as one edit, or all when cleared."""
        tl = self.timeline
        ms = tl.ms
        any_track = not tl.clip_ids and not self.picked
        cue = tl.cue_at(ms)
        rows = list(self.cues)
        clips = []
        ids = set()
        picked = set()
        if cue is not None and (any_track or not tl.clip_ids or cue in self.picked):
            try:
                pair = divide(rows[cue], ms)
            except ValueError:
                pass
            else:
                rows[cue : cue + 1] = pair
                picked.add(cue + 1)
        for _, c, a, b in positions(self.clips):
            if (
                (any_track or c.uid in tl.clip_ids)
                and a < ms < b
                and min(round(ms) - a, b - round(ms)) >= round(1000 / self.fps)
            ):
                left, right = split_clip(c, round(ms) - a)
                clips.extend([left, right])
                ids.add(right.uid)
            else:
                clips.append(c)
        if not picked and not ids:
            self.note(self.trx("Split") + "   ·   " + self.trx("Position") + " ?")
            return
        frame, offset = self.frame, tl.offset
        if ids:
            self.set_clips(clips)
        else:
            self.remember("Split")
        self.cues = rows
        self.refresh(min(picked, default=self.index), frame=frame)
        self.choose_set(picked, ids)
        tl.set_view(offset)
        self.note(self.trx("Split") + "    ·    Ctrl+Z")

    def drop_look(self, i, n):
        if not 0 <= n < len(self.presets) or not 0 <= i < len(self.cues):
            return
        if len(self.picked) > 1 and i in self.picked:
            self.apply_preset(self.presets[n])
            return
        self.choose_caption(i)
        self.apply_preset(self.presets[n], 1)
        self.note(self.trx("This cue") + f"  #{i + 1}   ·   " + self.presets[n]["name"])

    def edit_clips(self, clips):
        if clips == self.clips:
            return
        try:
            self.set_clips(clips)
            self.timeline.setFocus()
            self.tool_state()
        except ValueError as exc:
            self.note(str(exc))

    def timeline_action(self, key):
        tl = self.timeline
        if key == "Clear selection":
            self.clear_picks()
            return
        if key == "Snap":
            self.toggle_snap()
            return
        if key == "Toggle fit":
            self.toggle_fit()
            return
        if key in ("Reverse", "Forward"):
            self.shuttle(-1 if key == "Reverse" else 1)
            return
        if key == "Play":
            self.play()
            return
        self.finish_audition()
        self.stop()
        if key == "Stop":
            return
        if key in ("Copy", "Cut selection"):
            block = self.copy_selection()
            if not block:
                return
            self.clipboard_edit = block
            if key == "Copy":
                self.note(
                    self.trx("Copy")
                    + f"   ·   {len(block.captions) + len(block.media)}"
                )
                return
            key = "Delete"
        elif key == "Paste":
            self.paste_block(self.clipboard_edit, tl.ms)
            return
        if key in (
            "Home",
            "End",
            "Frame back",
            "Frame forward",
            "Previous edit",
            "Next edit",
        ):
            self.edit_jump(key)
            return
        if key == "Blade at playhead":
            self.blade_playhead()
            return
        if key in ("Delete", "Ripple"):
            if tl.word_key:
                key = "Delete"
            elif self.picked or tl.clip_ids:
                self.commit_group(
                    *remove_group(
                        self.cues, self.clips, self.picked, tl.clip_ids, key == "Ripple"
                    ),
                    delete=True,
                )
                return
            else:
                return
        k = tl.clip_index()
        if key == "Split":
            if k is not None:
                self.blade_cut(
                    "audio" if self.clips[k].kind == "voice" else "video", k, tl.ms
                )
            else:
                self.blade_playhead()
            return
        if k is not None and key in ("Clips", "Edit"):
            self.clip_dialog(k)
            return
        if key == "Duplicate" and (tl.clip_ids or len(self.picked) > 1):
            block = self.copy_selection()
            if block:
                end = max(
                    [c.end for c in block.captions]
                    + [a + c.duration for a, c in block.media]
                )
                self.paste_block(block, end)
            return
        if tl.word_key and key in ("Edit", "Add", "Delete"):
            i, j = tl.word_key
            if i >= len(self.cues) or j >= len(self.cues[i].words()):
                return
            c = self.cues[i]
            if key == "Delete":
                if len(c.words()) == 1:
                    tl.word_key = None
                    self.remove_cue()
                    return
                word = ""
            else:
                word, ok = QInputDialog.getText(
                    self,
                    self.trx(key),
                    self.trx("Text"),
                    text=c.words()[j].text if key == "Edit" else "",
                )
                if not ok or not word.strip():
                    return
            try:
                changed = revise_word(c, j, word, key == "Add")
            except ValueError:
                self.note(self.trx("Words") + "  ·  1")
                return
            if changed != c:
                revised = self.cues.copy()
                revised[i] = changed
                self.edit_timing(
                    revised, i, min(len(changed.words()) - 1, j + (key == "Add")), key
                )
            return
        if not self.picked and key in (
            "Edit",
            "Merge",
            "Duplicate",
            "Copy style",
            "Paste style",
            "Word timing",
        ):
            return
        if key == "Edit":
            self.library_tabs.setCurrentIndex(0)
            self.edit.setFocus()
            self.edit.selectAll()
            return
        if key == "Add at playhead":
            self.library_tabs.setCurrentIndex(0)
            tl.clip_id = tl.word_key = None
        actions = {
            "Select all": self.select_all_captions,
            "Select same style": self.select_same,
            "Style all": self.style_everywhere,
            "Merge": self.join_next,
            "Add at playhead": self.add_here,
            "Duplicate": self.duplicate,
            "Word timing": self.word_timing,
            "Copy style": self.copy_style,
            "Paste style": self.paste_style,
            "Clips": self.clip_dialog,
            "Fit": lambda: self.zoom(1),
            "Media": self.open_media,
        }
        if key in actions:
            actions[key]()
