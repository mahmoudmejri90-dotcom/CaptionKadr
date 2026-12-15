"""Editor history and automatic checkpoints. No widget or credential serialization."""

from dataclasses import replace
from time import monotonic

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QSpinBox

from . import APP_NAME, __version__
from .project import EXT, GUIDES, OUTPUTS, RATES, Project


class Session:
    def init_session(self, library):
        self.library = library
        self.title = "Untitled"
        self.undo_stack = []
        self.redo_stack = []
        self.group = None
        self.last_edit = 0.0
        self.dirty = False
        self.saving = False
        self.recovery_timer = QTimer(self)
        self.recovery_timer.setSingleShot(True)
        self.recovery_timer.setInterval(950)
        self.recovery_timer.timeout.connect(self.checkpoint)
        self.autosave = QTimer(self)
        self.autosave.setInterval(30000)
        self.autosave.setTimerType(Qt.PreciseTimer)
        self.autosave.timeout.connect(self.auto_commit)
        self.autosave.start()

    def start_session(self, initial=None):
        if self.library:
            state = initial if initial is not None else self.library.restore()
            if state:
                self.restore(state)
                self.restore_reference(state.frame)
                self.dirty = self.library.recovered
                if self.library.recovered:
                    self.note(self.trx("Recovered") + "  ·  " + self.display_name())
                    self.saved_state("Recovered")
                else:
                    self.saved_state("Saved")
            elif self.library.warning:
                self.note(self.trx("Error") + " · " + self.trx("Autosave"))
        self.update_history()
        self.update_title()
        QApplication.instance().installEventFilter(self)

    def display_name(self):
        return self.trx("Untitled") if self.title == "Untitled" else self.title

    def update_title(self):
        title = self.display_name()
        self.setWindowTitle(f"{title}    —    {APP_NAME}   {__version__}")
        self.project_button.setText(
            self.project_button.fontMetrics().elidedText(title, Qt.ElideMiddle, 145)
        )
        self.project_button.setToolTip(
            str(self.library.path) if self.library and self.library.path else title
        )

    def saved_state(self, key):
        self.saved_key = key
        self.save_label.setText(("●  " if key != "Saving" else "◌  ") + self.trx(key))
        color = {"Saving": "#afbbce", "Error": "#ff9e82", "Recovered": "#f5bd72"}.get(
            key, "#70dabb"
        )
        self.save_label.setStyleSheet(f"color:{color}")
        self.save_label.setToolTip(self.trx("Autosave") + "  ·  30 s")

    def snapshot(self):
        return Project(
            tuple(self.cues),
            self.global_style.copy(),
            self.index,
            self.frame,
            self.ratio_index,
            self.rate_value,
            OUTPUTS[self.format.currentIndex()],
            GUIDES[self.guides.currentIndex()],
            self.alpha.isChecked(),
            self.loop.isChecked(),
            self.timeline.zoom,
            self.scope.currentIndex() == 1
            or (
                self.scope.currentIndex() >= 2
                and self.cues[self.index].look is not None
            ),
            self.pristine,
            self.title,
            self.scenery.isChecked(),
            self.clips,
            self.assets,
        )

    def restore(self, state):
        self.finish_audition()
        self.stop()
        self.loading = True
        self.title = state.title
        self.cues = list(state.cues)
        self.index = state.index
        self.pristine = state.pristine
        self.global_style = state.style.copy()
        self.ratio_index = state.ratio
        self.rate_value = state.fps
        self.ratio.setCurrentIndex(state.ratio)
        self.rate.setCurrentIndex(RATES.index(state.fps))
        self.format.setCurrentIndex(OUTPUTS.index(state.output))
        self.guides.setCurrentIndex(GUIDES.index(state.guide))
        self.alpha.setChecked(state.grid)
        self.scenery.setChecked(state.scene)
        self.loop.setChecked(state.loop)
        self.timeline.zoom = state.zoom
        self.loading = False
        self.restore_assets(state.assets)
        self.restore_clips(state.clips, state.frame)
        self.refresh(state.index, frame=state.frame)
        # The old local flag represented the inspector, never the saved look.
        # Always open safely on the focused caption. History restores explicit ranges.
        self.monitor_options()
        self.timeline.set_view(self.timeline.ms - self.timeline.span * 0.4)
        self.update_title()

    def update_history(self):
        for button, stack, key, shortcut in [
            (self.undo_btn, self.undo_stack, "Undo", "Ctrl+Z"),
            (self.redo_btn, self.redo_stack, "Redo", "Ctrl+Y"),
        ]:
            button.setEnabled(bool(stack))
            action = ("  ·  " + self.trx(stack[-1][1])) if stack else ""
            button.setToolTip(self.trx(key) + action + "    " + shortcut)
        self.undo_action.setEnabled(bool(self.undo_stack))
        self.redo_action.setEnabled(bool(self.redo_stack))

    def mark_changed(self):
        self.dirty = True
        self.saved_state("Saving")
        # Keep the first edit's deadline so continuous typing cannot starve recovery.
        if self.library and not self.recovery_timer.isActive():
            self.recovery_timer.start()

    def remember(self, label="Edit", group=None):
        self.finish_audition()
        now = monotonic()
        if not group or self.group != group or now - self.last_edit > 0.72:
            self.undo_stack.append((self.snapshot(), label, self.remember_pick()))
            self.undo_stack = self.undo_stack[-100:]
        self.last_edit = now
        self.group = group
        self.redo_stack.clear()
        self.pristine = False
        self.mark_changed()
        self.update_history()

    def traverse(self, undo):
        src, dst = (
            (self.undo_stack, self.redo_stack)
            if undo
            else (self.redo_stack, self.undo_stack)
        )
        if not src:
            return
        self.group = None
        state, action, context = src.pop()
        dst.append((self.snapshot(), action, self.remember_pick()))
        self.restore(replace(state, title=self.title))
        self.restore_pick(context)
        self.update_history()
        self.mark_changed()
        self.note(self.trx("Undo" if undo else "Redo") + "  ·  " + self.trx(action))
        if action == "Text":
            cursor = self.edit.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            self.edit.setTextCursor(cursor)

    def undo(self):
        self.traverse(True)

    def redo(self):
        self.traverse(False)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress):
            if hasattr(obj, "window") and obj.window() is self:
                ctrl = event.modifiers() in (
                    Qt.ControlModifier,
                    Qt.ControlModifier | Qt.ShiftModifier,
                )
                if (
                    event.modifiers() == Qt.ControlModifier
                    and event.key() == Qt.Key_A
                    and obj in (self.list, self.list.viewport(), self.timeline, self)
                ):
                    event.accept()
                    if event.type() == QEvent.KeyPress and not event.isAutoRepeat():
                        self.select_all_captions()
                    return True
                if (
                    event.key() == Qt.Key_Escape
                    and not self.focus_mode
                    and self.number_edit is None
                    and obj is not self.timeline
                    and len(self.picked) > 1
                ):
                    event.accept()
                    if event.type() == QEvent.KeyPress:
                        self.single_caption()
                    return True
                if ctrl and event.key() in (Qt.Key_Z, Qt.Key_Y):
                    event.accept()
                    if event.type() == QEvent.KeyPress:
                        if (
                            event.key() == Qt.Key_Z
                            and event.modifiers() == Qt.ControlModifier
                        ):
                            self.undo()
                        else:
                            self.redo()
                    return True
        if (
            event.type() == QEvent.Leave
            and hasattr(self, "effects")
            and obj is self.effects.viewport()
        ):
            self.finish_audition()
        return super().eventFilter(obj, event)

    def checkpoint(self):
        if self.library and self.dirty and not self.saving:
            try:
                self.library.checkpoint(self.snapshot())
            except (OSError, ValueError) as exc:
                self.note(str(exc))
                self.saved_state("Error")

    def flush_field(self):
        field = self.focusWidget()
        if isinstance(field, QSpinBox):
            field.interpretText()
        if field is self.start or field is self.duration:
            self.change_time()

    def commit(self, chosen=None, clean=False, alert=True):
        if self.saving:
            return False
        if not self.library:
            return True
        if alert:
            self.flush_field()
        self.saving = True
        self.recovery_timer.stop()
        old = self.title
        try:
            if chosen:
                self.title = chosen.stem
            state = self.snapshot()
            self.library.save(state, chosen)
            self.remember_reference()
            self.library.checkpoint(state, clean=clean)
        except (OSError, ValueError) as exc:
            self.title = old
            self.saved_state("Error")
            self.note(str(exc))
            self.dirty = True
            self.recovery_timer.start()
            if alert:
                self.error(f"{self.trx('Save a copy')}  ·  Ctrl+Shift+S\n{exc}")
            return False
        finally:
            self.saving = False
        self.group = None
        self.dirty = False
        self.saved_state("Saved")
        self.update_title()
        self.recent_menu()
        return True

    def auto_commit(self):
        if self.dirty and not self.loading:
            self.commit(alert=False)

    def save_project(self):
        self.commit()

    def save_as(self):
        path = self.pick_path(self.trx("Save as"), EXT[1:])
        if path:
            self.commit(path)

    def choose_project(self, new=False):
        if not self.library:
            return self.new_cut() if new else self.open_dialog()
        from .launcher import Launcher, NewProject
        from .library import Choice

        if self.job:
            self.note(self.trx("Export"))
            return
        self.stop()
        self.finish_audition()
        self.flush_field()
        current = Choice(self.library.path, self.snapshot(), self.library.digest)
        dialog = (
            NewProject(self.library, self)
            if new
            else Launcher(self.library, current, self)
        )
        accepted = dialog.exec()
        chosen = dialog.choice
        dialog.deleteLater()
        if accepted and chosen and chosen is not current:
            self.load_path(chosen.path)

    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.trx("Open"), "", self.trx("Project") + " (*.motiontype)"
        )
        if path:
            self.load_path(path)

    def recent_menu(self):
        self.recents.clear()
        if not self.library:
            return
        for path, title in self.library.recent:
            name = self.trx(title) if title == "Untitled" else title
            if title == "Untitled" and path.exists():
                from datetime import datetime

                try:
                    name += "    " + datetime.fromtimestamp(
                        path.stat().st_mtime
                    ).strftime("%d/%m %H:%M")
                except OSError:
                    pass
            act = self.recents.addAction(name.replace("&", "&&"))
            act.setToolTip(str(path))
            act.triggered.connect(lambda checked=False, p=path: self.load_path(p))
        self.recents.setEnabled(bool(self.library.recent))

    def closeEvent(self, event):
        if self.job:
            self.note(self.trx("Export") + "   ·   " + self.trx("Cancel") + "?")
            event.ignore()
            return
        self.stop()
        self.finish_audition()
        if not self.commit(clean=True):
            event.ignore()
            return
        self.pool.shutdown()
        self.stop_proxy()
        self.media.clear()
        self.autosave.stop()
        self.recovery_timer.stop()
        self.review_timer.stop()
        QApplication.instance().removeEventFilter(self)
        event.accept()
