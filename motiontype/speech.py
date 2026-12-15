"""Local speech analysis, word-level review and a single undoable commit."""

import json
import os
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QHeaderView,
    QLineEdit,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from . import APP_NAME
from .align import align, groups, heard
from .cues import stamp, tokens
from .export import ffmpeg
from .i18n import LANGS
from .project import Project, atomic
from .scrub import ScrubSpin
from .widgets import button, combo, label, row


def discover():
    root = Path(
        os.environ.get(
            "HF_HUB_CACHE",
            Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
            / "hub",
        )
    )
    folders = [Path(__file__).parent / "models", Path.home() / ".cache" / "motiontype"]
    if getattr(sys, "frozen", False):
        folders.insert(0, Path(sys.executable).parent / "Models")
    for folder in folders:
        if folder.exists():
            yield from (p.parent for p in folder.glob("*/model.bin"))
    if root.exists():
        choices = sorted(
            root.glob("models--*--faster-whisper-*/snapshots/*/model.bin"),
            key=lambda p: ("large-v3-turbo" not in str(p), ".en" in str(p), str(p)),
        )
        for file in choices:
            if (file.parent / "tokenizer.json").is_file():
                yield file.parent


def engine():
    if not getattr(sys, "frozen", False):
        return Path(sys.executable)
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    candidates = [
        Path(sys.executable).parent.parent
        / APP_NAME
        / ".venv"
        / "Scripts"
        / "python.exe",
        local / "Python/pythoncore-3.14-64/python.exe",
    ]
    for pattern in (
        "Python/pythoncore-*/python.exe",
        "Programs/Python/Python*/python.exe",
    ):
        candidates.extend(sorted(local.glob(pattern), reverse=True))
    return next((p for p in candidates if p.is_file()), None)


def model_title(path):
    return (
        path.parent.parent.name.split("--")[-1].replace("faster-whisper-", "")
        if path.parent.name == "snapshots"
        else path.name
    )


def file_key(path):
    s = path.stat()
    return (str(path), s.st_size, s.st_mtime_ns)


def transcript(cues, ext):
    if ext == "json":
        return (
            json.dumps(
                {"words": [vars(w) for c in cues for w in c.exact]},
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
    return "\n".join(c.text for c in cues)


class SyncDialog(QDialog):
    def __init__(self, editor):
        super().__init__(editor)
        self.e = editor
        self.t = t = editor.trx
        self.media = editor.media
        self.original = tuple(c for c in editor.cues if c.text.strip())
        self.listening = QTimer(self)
        self.listening.setInterval(35)
        self.listening.timeout.connect(self.tick)
        self.watch = QTimer(self)
        self.watch.setInterval(500)
        self.watch.timeout.connect(self.elapsed)
        self.proc = None
        self.temp = None
        self.output = None
        self.proposal = []
        self.words = []
        self.record = None
        self.field_map = []
        self.flags = []
        self.detected = ""
        self.last_error = ""
        self.setWindowTitle(t("Auto sync") + "   ·   " + APP_NAME)
        self.resize(886, 612)
        self.setMinimumSize(684, 480)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 15, 18, 16)
        v.setSpacing(10)
        self.models = combo([])
        self.models.setMinimumWidth(135)
        self.models.setMaximumWidth(206)
        for p in discover():
            self.models.addItem(model_title(p), str(p))
        self.lang = combo([t("Auto"), *LANGS.values()])
        self.lang.setLayoutDirection(Qt.LeftToRight)
        self.lang.setMinimumWidth(130)
        self.lang.view().setMinimumWidth(192)
        self.restore_options()
        self.browse = button(
            "…", self.select_model, "icon", "Whisper  ·  " + t("Open folder")
        )
        v.addLayout(
            row(
                label("✦   " + t("Auto sync"), "section"),
                None,
                label("Whisper", "muted"),
                self.models,
                self.browse,
                label(t("Language"), "muted"),
                self.lang,
            )
        )
        self.mode = combo([t("Transcribe"), t("Keep script")])
        self.mode.setMinimumWidth(170)
        self.mode.model().item(1).setEnabled(bool(self.original))
        self.count = ScrubSpin(t, 0.25)
        self.count.setRange(1, 40)
        self.count.setValue(min(7, editor.global_style["words"]))
        self.count.setMinimumWidth(61)
        self.run_btn = button("▶   " + t("Analyze"), self.start, "primary")
        v.addLayout(
            row(self.mode, None, label(t("Words"), "muted"), self.count, self.run_btn)
        )
        self.usage = label("", "muted")
        self.usage.setWordWrap(True)
        v.addWidget(self.usage)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        self.progress.hide()
        v.addWidget(self.progress)
        self.status = label("", "mint")
        self.status.setWordWrap(True)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(t("Search"))
        self.search.setMaximumWidth(210)
        self.search.textChanged.connect(self.filter)
        self.play_btn = button("▶", self.play, "icon", t("Play"))
        self.copy_btn = button(t("Copy text"), self.copy_text, "quiet")
        self.txt_btn = button(
            "TXT", lambda: self.save_text("txt"), "browse", t("Save") + " · TXT"
        )
        self.json_btn = button(
            "JSON",
            lambda: self.save_text("json"),
            "browse",
            t("Word timing") + " · JSON",
        )
        self.warn_btn = button("⚠  " + t("Review"), self.next_flag, "quiet")
        v.addLayout(
            row(
                self.search,
                self.play_btn,
                self.copy_btn,
                self.txt_btn,
                self.json_btn,
                None,
                self.warn_btn,
            )
        )
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            [t("Cue"), t("Start"), t("Duration"), t("Text"), t("Review")]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setAlternatingRowColors(False)
        self.table.setLayoutDirection(Qt.LeftToRight)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(31)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        for i, n in ((0, 69), (1, 128), (2, 122), (4, 132)):
            self.table.setColumnWidth(i, n)
        self.table.cellDoubleClicked.connect(self.double)
        self.table.cellChanged.connect(self.revise)
        v.addWidget(self.table, 1)
        self.apply_btn = button(t("Apply"), self.apply, "primary")
        self.cancel_btn = button(t("Cancel"), self.reject, "quiet")
        v.addWidget(self.status)
        v.addLayout(
            row(
                label("●   " + t("Offline"), "mint"),
                None,
                self.cancel_btn,
                self.apply_btn,
            )
        )
        for b in self.findChildren(type(self.apply_btn)):
            b.setAutoDefault(False)
        self.count.valueChanged.connect(self.regroup)
        self.mode.currentIndexChanged.connect(self.regroup)
        self.lang.currentIndexChanged.connect(self.invalidate)
        self.models.currentIndexChanged.connect(self.invalidate)
        self.invalidate()

    def restore_options(self):
        """Reuse the most recent successful settings only for unchanged media."""
        if not self.e.auto_cache or not self.media.path:
            return
        (audio, model, lang), _ = self.e.auto_cache
        try:
            folder = Path(model[0]).parent
            if audio != file_key(self.media.path) or model != file_key(
                folder / "model.bin"
            ):
                return
        except OSError:
            return
        if self.models.findData(str(folder)) == -1:
            self.models.addItem(model_title(folder), str(folder))
        self.models.setCurrentIndex(self.models.findData(str(folder)))
        if lang in LANGS:
            self.lang.setCurrentIndex(list(LANGS).index(lang) + 1)

    def invalidate(self, *_):
        self.stop_playback()
        self.field_map = []
        self.search.clear()
        self.words = []
        self.detected = ""
        self.proposal = []
        self.table.setRowCount(0)
        self.record = None
        self.reset_actions()
        self.status.setText(
            self.t("Ready") if self.models.count() else self.t("Model folder")
        )
        self.regroup()

    def select_model(self):
        folder = QFileDialog.getExistingDirectory(self, self.t("Model folder"))
        if folder:
            p = Path(folder)
            if not all(
                (p / name).is_file()
                for name in ("config.json", "tokenizer.json", "model.bin")
            ):
                self.status.setText(self.t("Model folder"))
                return
            self.models.addItem(model_title(p), str(p))
            self.models.setCurrentIndex(self.models.count() - 1)

    def reset_actions(self):
        ready = bool(self.proposal) and not self.proc
        for b in (
            self.apply_btn,
            self.play_btn,
            self.copy_btn,
            self.txt_btn,
            self.json_btn,
            self.search,
        ):
            b.setEnabled(ready)
        self.warn_btn.setEnabled(ready and any(self.flags))
        for b in (self.lang, self.models, self.browse, self.mode, self.count):
            b.setEnabled(not self.proc)
        self.run_btn.setEnabled(bool(self.models.count()) and not self.proc)
        self.count.setEnabled(not self.proc and self.mode.currentIndex() == 0)
        self.progress.setVisible(bool(self.proc))

    def start(self):
        if self.proc or not self.models.currentData():
            return
        self.stop_playback()
        self.proposal = []
        self.words = []
        self.field_map = []
        self.table.setRowCount(0)
        self.search.clear()
        self.last_error = ""
        self.record = None
        self.output = None
        self.started = monotonic()
        self.language = ([None] + list(LANGS))[self.lang.currentIndex()]
        self.model = Path(self.models.currentData())
        if model_title(self.model).endswith(".en"):
            if self.language not in ("en", None):
                self.fail("English   ·   " + self.t("Model folder"))
                return
            self.language = "en"
        try:
            if not engine():
                raise RuntimeError("Python  ·  Setup Speech.cmd")
            self.key = (
                file_key(self.media.path),
                file_key(self.model / "model.bin"),
                self.language,
            )
            if self.e.auto_cache and self.key == self.e.auto_cache[0]:
                self.receive(self.e.auto_cache[1])
                return
            self.temp = tempfile.TemporaryDirectory(prefix="motiontype-speech-")
            self.wav = Path(self.temp.name) / "speech.wav"
            self.phase = "prepare"
            self.process(
                ffmpeg(),
                [
                    "-nostdin",
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "file",
                    "-i",
                    str(self.media.path),
                    "-map",
                    "0:a:0",
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-c:a",
                    "pcm_s16le",
                    str(self.wav),
                ],
            )
        except (RuntimeError, OSError) as exc:
            self.fail(str(exc))

    def process(self, program, args):
        p = self.proc = QProcess(self)
        p.setProgram(str(program))
        p.setArguments(args)
        p.setWorkingDirectory(self.temp.name)
        p.finished.connect(self.complete)
        p.errorOccurred.connect(self.error)
        p.readyReadStandardOutput.connect(self.read)
        self.buffer = b""
        self.progress.setRange(0, 0)
        self.elapsed()
        self.reset_actions()
        self.watch.start()
        p.start()

    def read(self):
        p = self.sender()
        if p is self.proc and p:
            self.parse(bytes(p.readAllStandardOutput()))

    def parse(self, data):
        self.buffer += data
        while b"\n" in self.buffer:
            raw, self.buffer = self.buffer.split(b"\n", 1)
            try:
                obj = json.loads(raw.decode("utf8"))
            except (UnicodeError, ValueError):
                continue
            if "words" in obj:
                self.output = obj
            if "error" in obj:
                self.last_error = obj["error"]
            if "progress" in obj:
                self.progress.setRange(0, 100)
                self.progress.setValue(obj["progress"])

    def elapsed(self):
        seconds = round(monotonic() - self.started)
        name = (
            self.t("Audio")
            if self.phase == "prepare"
            else "Whisper   ·   " + model_title(self.model)
        )
        self.status.setText(f"{name}     ·     {seconds // 60:02}:{seconds % 60:02}")

    def error(self, error):
        if self.proc is self.sender() and error == QProcess.FailedToStart:
            self.complete(-1)

    def complete(self, code, *_):
        p = self.sender()
        if p is not self.proc or not p:
            return
        self.parse(bytes(p.readAllStandardOutput()))
        err = bytes(p.readAllStandardError()).decode("utf8", "replace").strip()
        self.proc = None
        p.deleteLater()
        if code:
            self.fail(self.last_error or err[-300:] or "Setup Speech.cmd")
            return
        if self.phase == "prepare":
            self.phase = "speech"
            script = Path(__file__).with_name("listen.py")
            self.process(engine(), ["-B", "-E", "-P", "-X", "utf8", str(script)])
            payload = {
                "model": str(self.model),
                "audio": str(self.wav),
                "language": self.language,
            }
            self.proc.write(json.dumps(payload, ensure_ascii=True).encode("ascii"))
            self.proc.closeWriteChannel()
            return
        self.cleanup()
        if not self.output:
            self.fail(self.last_error or "Setup Speech.cmd")
            return
        self.e.auto_cache = (self.key, self.output)
        self.receive(self.output)

    def receive(self, data):
        self.record = data
        self.detected = LANGS.get(data.get("language"), data.get("language", ""))
        if data.get("detected"):
            probability = data.get("language_probability", 0.0)
            self.detected += f"  {probability:.0%}"
            if probability < 0.80 or self.media.duration < 10000:
                self.detected = f"⚠  {self.detected}   ·   {self.t('Check language')}"
        self.words = heard(data["words"], self.media.duration)
        if not self.words:
            self.fail(self.t("No speech"))
            return
        self.regroup()

    def fail(self, message):
        self.cleanup()
        self.last_error = message
        self.status.setText(self.t("Error") + "    ·    " + message)
        self.reset_actions()

    def regroup(self, *_):
        self.usage.setText(
            self.t("Sync hint" if self.mode.currentIndex() else "Speech hint")
        )
        self.reset_actions()
        if not self.words:
            return
        self.proposal = []
        self.field_map = []
        self.table.setRowCount(0)
        self.stop_playback()
        try:
            if self.mode.currentIndex():
                self.proposal, self.flags, _ = align(
                    self.original, self.words, self.media.duration
                )
            else:
                self.proposal, self.flags = groups(
                    self.words, self.count.value(), self.e.global_style["chars"]
                )
        except ValueError:
            self.status.setText(self.t("No match"))
            self.reset_actions()
            return
        self.table.blockSignals(True)
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(sum(len(c.exact) for c in self.proposal))
        for i, c in enumerate(self.proposal):
            for j, w in enumerate(c.exact):
                n = len(self.field_map)
                self.field_map.append((i, j))
                warn = (
                    w.text in self.flags[i]
                    if self.mode.currentIndex()
                    else self.words[n].probability < 0.52
                )
                for col, value in enumerate(
                    [
                        f"{i + 1:02d}" if not j else "",
                        stamp(w.start),
                        f"{w.end - w.start} ms",
                        w.text,
                        "⚠" if warn else "✓",
                    ]
                ):
                    item = QTableWidgetItem(value)
                    if col != 3:
                        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                    item.setForeground(
                        QColor(
                            ("#ffbf7c" if warn else "#7fe5c6")
                            if col == 4
                            else "#f5f8ff"
                            if col == 3
                            else "#b2bfd1"
                        )
                    )
                    if i % 2:
                        item.setBackground(QColor("#1c2330"))
                    self.table.setItem(n, col, item)
        self.table.setUpdatesEnabled(True)
        self.table.blockSignals(False)
        self.search.clear()
        self.table.selectRow(0)
        self.status.setText(
            f"{self.detected}    ·    {len(self.field_map)} {self.t('Words')}    ·    {len(self.proposal)} {self.t('Captions')}    ·    ⚠  {sum(map(len, self.flags))}"
        )
        self.reset_actions()

    def revise(self, n, col):
        if col != 3 or not 0 <= n < len(self.field_map):
            return
        i, j = self.field_map[n]
        c = self.proposal[i]
        item = self.table.item(n, 3)
        text = item.text().strip()
        old = c.exact[j]
        self.table.blockSignals(True)
        try:
            if not text or len(text.split()) != 1:
                item.setText(old.text)
                return
            start = 0
            for w in c.exact[:j]:
                start = c.text.index(w.text, start) + len(w.text)
            start = c.text.index(old.text, start)
            line = c.text[:start] + text + c.text[start + len(old.text) :]
            revised = list(c.exact)
            revised[j] = replace(old, text=text)
            if [w.text for w in revised] not in (line.split(), tokens(line)):
                item.setText(old.text)
                return
            item.setText(text)
            self.proposal[i] = replace(c, text=line, exact=tuple(revised))
            if not self.mode.currentIndex():
                self.words[n] = replace(self.words[n], text=text)
        finally:
            self.table.blockSignals(False)

    def next_flag(self):
        for offset in range(1, len(self.field_map) + 1):
            n = (self.table.currentRow() + offset) % len(self.field_map)
            if not self.table.isRowHidden(n) and self.table.item(n, 4).text() == "⚠":
                self.table.selectRow(n)
                break

    def filter(self, value):
        value = value.strip().casefold()
        for n in range(len(self.field_map)):
            self.table.setRowHidden(
                n, value not in self.table.item(n, 3).text().casefold()
            )

    def double(self, _, col):
        if col != 3:
            self.play()

    def play(self):
        if self.listening.isActive():
            self.stop_playback()
            return
        n = self.table.currentRow()
        if n < 0 or not self.field_map:
            return
        i, j = self.field_map[n]
        word = self.proposal[i].exact[j]
        self.until = word.end + 140
        self.media.play(max(0, word.start - 120))
        self.listening.start()
        self.play_btn.setText("Ⅱ")

    def tick(self):
        if (
            not self.media.player
            or not self.media.ready
            or self.media.player.position() >= self.until
            or self.media.player.mediaStatus()
            == self.media.player.MediaStatus.EndOfMedia
        ):
            self.stop_playback()

    def stop_playback(self):
        if self.listening.isActive():
            self.listening.stop()
            self.media.pause()
            self.play_btn.setText("▶")
            self.media.seek(self.e.timeline.ms)

    def copy_text(self):
        QApplication.clipboard().setText(transcript(self.proposal, "txt"))

    def save_text(self, ext):
        path, _ = QFileDialog.getSaveFileName(
            self, self.t("Save"), "Transcript." + ext, ext.upper() + " (*." + ext + ")"
        )
        if not path:
            return
        if not path.lower().endswith("." + ext):
            path += "." + ext
            if Path(path).exists():
                self.status.setText(self.t("Save a copy"))
                return
        try:
            if any(
                c.path and c.path.resolve() == Path(path).resolve()
                for c in self.e.clips
            ):
                self.status.setText(self.t("Save a copy"))
                return
            atomic(path, transcript(self.proposal, ext).encode("utf8"))
            self.status.setText(self.t("Saved") + "   ·   " + Path(path).name)
        except OSError as exc:
            self.status.setText(str(exc))

    def apply(self):
        if not self.proposal or self.proc:
            return
        self.stop_playback()
        suggested = [replace(c, automatic=True) for c in self.proposal]
        try:
            Project.decode(
                replace(self.e.snapshot(), cues=tuple(suggested), index=0).encode()
            )
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.e.apply_edits(suggested, "Auto sync", 0)
        self.e.note(self.t("Auto sync") + "   ·   " + self.t("Undo") + "   Ctrl+Z")
        self.accept()

    def cleanup(self):
        self.watch.stop()
        p = self.proc
        self.proc = None
        if p:
            p.kill()
            p.waitForFinished(4000)
            p.deleteLater()
        if self.temp:
            try:
                self.temp.cleanup()
            except OSError:
                pass
            self.temp = None

    def done(self, result):
        self.cleanup()
        self.stop_playback()
        super().done(result)
