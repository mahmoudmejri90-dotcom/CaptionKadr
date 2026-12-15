"""Source links are local, while clip timings and ordering travel with the project."""

import tempfile
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QProcess, QTemporaryDir, QTimer

from .export import ffmpeg
from .media import MEDIA, STILLS
from .sequence import insert_clip, inspect_clip, length, ordered, proxy_args


class Tracks:
    def init_tracks(self):
        self.assets = ()
        self.clips = ()
        self.proxy = None
        self.preview_key = None
        self.proxy_folder = None
        self.clip_links = {}
        self.auto_after_load = False
        self.preview_number = 0
        self.proxy_percent = 0
        self.auto_cache = None

    def clip_dialog(self, index=0):
        from .binview import ShotList

        self.finish_audition()
        self.stop()
        panel = ShotList(self, index)
        panel.exec()
        panel.deleteLater()

    def remember_reference(self):
        if not self.library or not self.library.path:
            return
        key = str(self.library.path)
        before = self.library.references.pop(key, None)
        changed = before is not None
        for c in (*self.clips, *self.assets):
            if c.path and self.library.media_links.get(c.uid) != str(c.path):
                self.library.media_links[c.uid] = str(c.path)
                changed = True
        if changed:
            self.library.preferences()

    def restore_reference(self, frame=0):
        if self.clips or not self.library:
            return
        old = self.library.references.get(str(self.library.path))
        if old:
            try:
                self.restore_clips((inspect_clip(old),), frame)
                self.remember_reference()
            except (OSError, RuntimeError, ValueError):
                self.missing_reference = Path(old)
                self.media_ui()

    def attach_files(self, paths, *, replace_audio=False, at=None):
        from PySide6.QtWidgets import QMessageBox

        try:
            extra = tuple(inspect_clip(p) for p in paths)
            if not extra:
                return
            clips = self.clips
            if replace_audio and any(c.kind == "voice" for c in extra):
                clips = tuple(c for c in clips if c.kind != "voice")
            if at is None:
                merged = ordered(clips + extra)
            else:
                merged = clips
                for c in reversed(extra):
                    merged = insert_clip(
                        merged, c, at, True, (1000 + self.fps - 1) // self.fps
                    )
            if (
                any(c.kind == "voice" for c in merged)
                and any(c.audio and c.kind == "video" for c in merged)
                and not (
                    any(c.kind == "voice" for c in self.clips)
                    and any(c.kind == "video" and c.audio for c in self.clips)
                )
                and not replace_audio
                and QMessageBox.question(
                    self, self.trx("Media"), self.trx("Voice priority")
                )
                != QMessageBox.Yes
            ):
                return
            self.set_clips(merged)
            self.choose_set(set(), {extra[0].uid}, active=extra[0].uid)
            return True
        except (OSError, RuntimeError, ValueError) as exc:
            if not self.clips:
                self.missing_reference = Path(paths[0])
                self.media_ui()
            self.note(self.trx("Error") + "   ·   " + str(exc))
            return False

    def set_clips(self, clips):
        clips = ordered(clips)
        if self.clips == clips and not self.missing_reference:
            return
        self.stop()
        self.finish_audition()
        self.remember("Clips")
        self.collect_assets(clips)
        if not clips and self.media_export():
            self.format.setCurrentIndex(0)
        self.restore_clips(clips, self.frame, force=True)
        self.seek(self.frame)
        self.remember_reference()
        self.note(self.trx("Clips") + "   ·   " + str(len(clips)))

    def move_clip(self, i, j):
        clips = list(self.clips)
        if (
            i != j
            and min(i, j) >= 0
            and max(i, j) < len(clips)
            and (clips[i].kind == "voice") == (clips[j].kind == "voice")
        ):
            clips.insert(j, clips.pop(i))
            self.set_clips(clips)

    def stop_proxy(self):
        proc = self.proxy
        self.proxy = None
        if proc:
            proc.kill()
            proc.waitForFinished(3000)
            proc.deleteLater()

    def restore_clips(self, clips, frame, force=False):
        links = self.library.media_links if self.library else {}
        fixed = []
        for c in clips:
            path = c.path or self.clip_links.get(c.uid) or links.get(c.uid)
            resolved = Path(path) if path else None
            if resolved and (
                not resolved.is_absolute()
                or resolved.suffix.lower() not in MEDIA + STILLS
            ):
                resolved = None
            fixed.append(replace(c, path=resolved))
            if resolved:
                self.clip_links[c.uid] = resolved
        clips = tuple(fixed)
        direct = len(clips) == 1 and clips[0].direct
        key = (clips, None if direct or not clips else (self.resolution, self.fps))
        if not force and self.preview_key == key:
            return
        self.stop_proxy()
        self.auto_after_load = False
        self.media.clear()
        self.clips = clips
        self.preview_key = key
        self.auto_cache = None
        self.missing_reference = None
        if any(c.kind != "voice" for c in clips):
            self.plate = self.monitor.plate = None
            self.photo_btn.setChecked(False)
        self.media_ui()
        if not clips:
            return
        self.remember_reference()
        if not all(c.online for c in clips):
            bad = next(c for c in clips if not c.online)
            self.missing_reference = bad.path or Path("?")
            self.media_ui()
            self.note(
                self.trx("Replace") + "   ·   " + bad.title + "   ·   Ctrl+Shift+M"
            )
            return
        if direct:
            self.media.open(clips[0].path, frame * 1000 / self.fps)
            return
        if self.proxy_folder is None:
            self.proxy_folder = QTemporaryDir(
                str(Path(tempfile.gettempdir()) / "motiontype-view-XXXXXX")
            )
        if not self.proxy_folder.isValid():
            self.note(self.trx("Error") + "  ·  " + self.trx("Preview"))
            return
        self.preview_number += 1
        ext = "wav" if all(c.kind == "voice" for c in clips) else "mp4"
        out = Path(self.proxy_folder.path()) / f"view-{self.preview_number}.{ext}"
        self.preview_target = out
        for old in out.parent.glob("view-*.*"):
            try:
                old.unlink()
            except OSError:
                pass
        try:
            args = proxy_args(clips, self.resolution, self.fps, out)
            exe = ffmpeg()
        except (OSError, RuntimeError, ValueError) as exc:
            self.note(str(exc))
            return
        self.proxy_percent = 0
        proc = self.proxy = QProcess(self)
        proc.readyReadStandardOutput.connect(self.proxy_update)
        proc.finished.connect(self.proxy_done)
        proc.errorOccurred.connect(self.proxy_error)
        self.media_ui()
        proc.start(exe, args)

    def proxy_update(self):
        proc = self.sender()
        if proc is not self.proxy or not proc:
            return
        for line in bytes(proc.readAllStandardOutput()).splitlines():
            if line.startswith(b"out_time_us=") and line[12:].isdigit():
                self.proxy_percent = min(
                    99, round(int(line[12:]) / max(1, length(self.clips)) / 10)
                )
                self.media_type.setText(f"{self.proxy_percent}%")

    def proxy_error(self, error):
        if error == QProcess.FailedToStart:
            self.proxy_done(-1)

    def proxy_done(self, code, *_):
        proc = self.sender()
        if not proc or self.proxy is not proc:
            return
        self.proxy = None
        proc.deleteLater()
        if code or not self.preview_target.is_file():
            reason = (
                bytes(proc.readAllStandardError()).decode("utf8", "replace").strip()
            )
            self.media_ui()
            self.note(
                self.trx("Error") + "   ·   " + (reason[-460:] or self.trx("Preview"))
            )
            return
        self.media.open(self.preview_target, self.frame * 1000 / self.fps)
        self.note(self.trx("Preview") + "   ·   " + self.trx("Ready"))

    def auto_sync(self):
        from .speech import SyncDialog

        self.finish_audition()
        self.stop()
        self.flush_field()
        if not self.media.ready or not self.media.has_audio:
            if not self.clips:
                self.open_media()
                if self.media.player or self.proxy:
                    self.auto_after_load = True
            self.note(
                self.trx("Auto sync") + "   ·   " + self.trx("Audio") + "   ·   Ctrl+M"
            )
            return
        dialog = SyncDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def defer_sync(self):
        if self.auto_after_load:
            self.auto_after_load = False
            if self.media.has_audio:
                QTimer.singleShot(0, self.auto_sync)
