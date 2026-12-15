"""Media transport and project-local reference associations."""

from bisect import bisect_left
from pathlib import Path
from time import perf_counter

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QSizePolicy

from .cues import Cue
from .editing import trim
from .media import FILTER, STILLS
from .sequence import length
from .tracks import Tracks
from .widgets import button, label, row


class MediaDeck(Tracks):
    def deck_controls(self, layout):
        t = self.trx
        self.media_name = button(
            t("Media") + "  +", self.open_media, "media", t("Media") + "  ·  Ctrl+M"
        )
        self.media_name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.media_name.setMinimumWidth(66)
        self.media_name.setMaximumWidth(225)
        self.mute_btn = button(
            t("Mute"), lambda: self.media.mute(self.mute_btn.isChecked()), "icon"
        )
        self.mute_btn.setStyleSheet("font-size:12px;padding:4px 7px")
        self.mute_btn.setCheckable(True)
        self.mute_btn.setChecked(self.media.muted)
        self.eject_btn = button("×", lambda: self.detach_media(), "quiet", t("Close"))
        self.clips_btn = button(
            "▤", lambda: self.clip_dialog(), "icon", t("Clips") + "   Ctrl+Shift+M"
        )
        self.clips_btn.setStyleSheet("padding:3px 5px;font-size:12px")
        self.clips_btn.setMinimumWidth(39)
        self.media_type = label("", "mint")
        self.media_type.setLayoutDirection(Qt.LeftToRight)
        self.cue_at = button(
            "+  " + t("Cue"), self.add_here, "quiet", t("Add") + "  ·  Ctrl+H"
        )
        self.mark_in = button(
            "[", lambda: self.mark_edge(True), "icon", t("Start") + "  ·  Alt+I"
        )
        self.mark_out = button(
            "]", lambda: self.mark_edge(False), "icon", t("Duration") + "  ·  Alt+O"
        )
        controls = row(
            self.media_name,
            self.clips_btn,
            self.media_type,
            self.mute_btn,
            self.eject_btn,
            None,
            self.mark_in,
            self.mark_out,
            self.cue_at,
        )
        controls.setStretchFactor(self.media_name, 4)
        layout.addLayout(controls)

    def open_media(self):
        files, _ = QFileDialog.getOpenFileNames(self, self.trx("Media"), "", FILTER)
        if files:
            self.attach_files(files)

    def detach_media(self, save=True):
        if save:
            self.set_clips(())
        else:
            self.restore_clips((), 0, force=True)

    def media_ui(self):
        m = self.media
        name = (
            (self.clips[0].path if self.clips else None)
            or self.missing_reference
            or m.path
        )
        self.clips_btn.setText("▤ " + str(len(self.clips)) if self.clips else "▤")
        self.clips_btn.setToolTip(self.trx("Clips") + "   Ctrl+Shift+M")
        self.timeline.clips = self.clips
        self.timeline.select_media(self.timeline.clip_ids, self.timeline.clip_id)
        self.sync_btn.setEnabled(
            (not self.clips or (m.ready and m.has_audio)) and not self.job
        )
        self.eject_btn.setVisible(bool(name))
        self.mute_btn.setVisible(m.has_audio)
        self.media_type.setText(
            ("▶  " if m.video else "♫  ")
            if m.ready
            else "!"
            if self.missing_reference
            else ""
        )
        if self.proxy:
            self.media_type.setText(str(self.proxy_percent) + "%")
        self.media_name.setText(
            self.trx("Media") + "  +"
            if not name
            else "＋  " + self.fontMetrics().elidedText(name.name, Qt.ElideMiddle, 123)
        )
        self.media_name.setToolTip(
            self.trx("Add") + "   ·   Ctrl+M" + ("\n" + str(name) if name else "")
        )
        self.timeline.peaks = m.peaks
        duration = length(self.clips) or m.duration
        self.timeline.media_ms = duration
        self.timeline.adjust_lanes()
        self.timeline.set_view(self.timeline.offset)
        self.timeline.update()
        self.show_video()
        if self.cues:
            from .cues import stamp

            self.total.setText("  /  " + stamp(self.timeline.length))
        self.format.model().item(6).setEnabled(m.ready and m.duration > 0)
        self.format.model().item(7).setEnabled(
            bool(m.ready and m.duration > 0 and self.clips)
        )
        self.photo_btn.setEnabled(not any(c.kind != "voice" for c in self.clips))
        self.scenery.setEnabled(not m.video and self.plate is None)
        self.alpha.setEnabled(not m.video and self.plate is None)
        if m.ready and not m.initialized:
            m.initialized = True
            self.defer_sync()
            # Loading a preview can complete after the editor has moved on.
            # The media clock may end sooner than the caption clock.
            m.seek(self.timeline.ms)
            self.show_video()

    def show_video(self):
        m = self.media
        self.monitor.video = (
            m.picture if self.timeline.ms < m.duration and m.video else None
        )
        self.monitor.update()

    def media_error(self, message):
        self.stop()
        self.missing_reference = self.clips[0].path if self.clips else self.media.path
        self.media.clear()
        self.note(self.trx("Media") + "  ·  " + self.trx("Error") + "  ·  " + message)
        self.media_ui()

    def attach_media(self, path):
        self.finish_audition()
        self.stop()
        if Path(path).suffix.lower() in STILLS and not self.clips:
            return self.backdrop(file=path)
        self.attach_files([path])

    def mark_edge(self, left):
        self.stop()
        ms = round(self.timeline.ms)
        c = self.cues[self.index]
        if ms >= c.end if left else ms <= c.start:
            self.note(self.trx("Duration") + "  ?")
            return
        revised = trim(self.cues, self.index, left, ms, True)
        if revised != self.cues:
            self.remember("Duration")
            self.cues = revised
            self.refresh(self.index, frame=self.frame)

    def add_here(self):
        self.stop()
        self.library_tabs.setCurrentIndex(0)
        ms = round(self.timeline.ms)
        i = bisect_left(self.cues, ms, key=lambda c: c.start)
        if i and self.cues[i - 1].end > ms:
            i -= 1
        if i < len(self.cues) and ms == self.cues[i].start:
            self.show_cue(i)
            self.edit.setFocus()
            self.edit.selectAll()
            return
        revised = list(self.cues)
        end = min(359999999, ms + 3000)
        if i < len(revised) and revised[i].start < ms < revised[i].end:
            end = revised[i].end
            revised = trim(revised, i, False, ms)
            i += 1
        elif i < len(revised):
            end = min(end, revised[i].start)
        if end - ms < max(1, 1000 / self.fps):
            return
        self.remember("Add")
        revised.insert(i, Cue(ms, end, self.trx("Text")))
        self.cues = revised
        self.refresh(i, frame=self.frame)
        self.edit.setFocus()
        self.edit.selectAll()

    def playback_frame(self):
        from PySide6.QtMultimedia import QMediaPlayer

        m = self.media
        if m.player and m.start_when_ready:
            if not m.ready:
                return self.frame
            if (
                m.player.mediaStatus() == QMediaPlayer.EndOfMedia
                or m.wanted >= m.duration
            ):
                m.start_when_ready = False
                self.origin = perf_counter() - m.duration / (1000 * self.shuttle_rate)
            else:
                elapsed = (
                    m.last_video_ms
                    if m.video and m.last_video_ms >= 0
                    else m.player.position()
                )
                if abs(elapsed - m.player.position()) > 160:
                    elapsed = m.player.position()
                return round(elapsed * self.fps / 1000)
        return int((perf_counter() - self.origin) * self.fps * self.shuttle_rate)
