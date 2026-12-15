"""One local reference stream, synchronized to the caption clock."""

from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame, QVideoSink

from .export import ffmpeg

VIDEO = (
    ".mp4",
    ".m4v",
    ".mov",
    ".mkv",
    ".avi",
    ".webm",
    ".mpg",
    ".mpeg",
    ".mts",
    ".m2ts",
    ".mxf",
    ".wmv",
    ".ogv",
    ".3gp",
)
AUDIO = (
    ".mp3",
    ".wav",
    ".flac",
    ".m4a",
    ".aac",
    ".ogg",
    ".opus",
    ".aif",
    ".aiff",
    ".wma",
    ".ac3",
)
STILLS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif")
MEDIA = VIDEO + AUDIO
FILTER = "Media (" + " ".join("*" + s for s in MEDIA + STILLS) + ")"
PEAKS = bytes(min(255, abs(i - 128) * 2) for i in range(256))


class Reference(QObject):
    changed = Signal()
    failure = Signal(str)
    frameReady = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.player = None
        self.path = None
        self.sink = None
        self.output = None
        self.muted = False
        self.picture = None
        self.duration = 0
        self.video = False
        self.has_audio = False
        self.peaks = bytearray()
        self.pending = b""
        self.analysis = None
        self.wanted = 0
        self.start_when_ready = False
        self.ready = False
        self.initialized = False
        self.last_video_ms = -1
        self.seek_timer = QTimer(self)
        self.seek_timer.setSingleShot(True)
        self.seek_timer.timeout.connect(self.apply_seek)

    def clear(self):
        self.seek_timer.stop()
        if self.analysis:
            self.analysis.kill()
            self.analysis.waitForFinished(1500)
            self.analysis.deleteLater()
            self.analysis = None
        if self.player:
            player = self.player
            self.player = None
            # Do not synchronously stop a decoder rebuilding itself after a seek.
            # Release the player and its child outputs on the Qt event loop.
            self.sink.videoFrameChanged.disconnect(self.accept_frame)
            player.mediaStatusChanged.disconnect(self.status)
            player.durationChanged.disconnect(self.length)
            player.errorOccurred.disconnect(self.error)
            if self.output:
                player.setAudioOutput(None)
            player.deleteLater()
        self.path = self.picture = self.output = self.sink = None
        self.peaks = bytearray()
        self.pending = b""
        self.duration = self.wanted = 0
        self.last_video_ms = -1
        self.video = self.ready = self.has_audio = self.start_when_ready = False

    def open(self, path, position=0):
        path = Path(path).absolute()
        if path.suffix.lower() not in MEDIA or not path.is_file():
            raise ValueError("Media file unavailable")
        self.clear()
        self.path = path
        self.initialized = False
        self.wanted = round(position)
        self.player = p = QMediaPlayer(self)
        self.sink = QVideoSink(p)
        self.mute(self.muted)
        p.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self.accept_frame, Qt.QueuedConnection)
        p.mediaStatusChanged.connect(self.status, Qt.QueuedConnection)
        p.durationChanged.connect(self.length)
        p.errorOccurred.connect(self.error)
        p.setSource(QUrl.fromLocalFile(str(path)))
        self.changed.emit()

    def error(self, code, message):
        if self.player and self.sender() is self.player:
            self.ready = False
            self.start_when_ready = False
            self.failure.emit(message or "Media ?")

    def length(self, value):
        if self.player and self.sender() is self.player and value > 0:
            self.duration = min(359999999, value)
            self.changed.emit()

    @Slot(QMediaPlayer.MediaStatus)
    def status(self, status):
        if self.sender() is not self.player or not self.player:
            return
        if status == QMediaPlayer.LoadedMedia and not self.ready:
            self.ready = True
            self.video = self.player.hasVideo()
            self.has_audio = self.player.hasAudio()
            self.duration = min(359999999, self.player.duration())
            if self.has_audio:
                self.waveform()
            self.player.pause()
            self.changed.emit()
            if self.sender() is not self.player or not self.ready:
                return
            self.seek(self.wanted)
            if self.start_when_ready:
                self.play(self.wanted)

    @Slot(QVideoFrame)
    def accept_frame(self, frame):
        if not self.sink or self.sender() is not self.sink or not frame.isValid():
            return
        pic = frame.toImage()
        if not pic.isNull():
            turn = int(frame.rotation().value)
            if turn:
                from PySide6.QtGui import QTransform

                pic = pic.transformed(QTransform().rotate(turn))
            if frame.mirrored():
                pic = pic.flipped()
            if max(pic.width(), pic.height()) > 1920:
                from PySide6.QtCore import Qt

                pic = pic.scaled(1920, 1920, Qt.KeepAspectRatio)
            self.last_video_ms = round(frame.startTime() / 1000)
            self.picture = pic
            self.frameReady.emit()

    def mute(self, on):
        self.muted = on
        # Silent previews don't need to open a Windows audio device. Attach it
        # on demand, independently of waveform analysis and the export track.
        if not on and self.player and self.output is None:
            self.output = QAudioOutput(self.player)
            self.player.setAudioOutput(self.output)
        if self.output:
            self.output.setMuted(on)

    def seek(self, ms):
        self.wanted = max(0, round(ms))
        # Coalesce scrubs and discard any pending seek when switching projects.
        # Starting a decoder seek just before deleting the player can block Qt.
        if self.ready and self.duration:
            self.seek_timer.start(0)

    def apply_seek(self):
        self.seek_timer.stop()
        if self.ready and self.duration:
            # Seek just inside the desired frame, past an inclusive prior end.
            self.player.setPosition(
                min(
                    self.duration - 1, self.wanted + int(self.video and self.wanted > 0)
                )
            )

    def play(self, ms):
        self.start_when_ready = True
        self.seek(ms)
        if self.ready and self.wanted < self.duration:
            self.apply_seek()
            self.player.play()

    def pause(self):
        self.start_when_ready = False
        if self.ready and self.player.isPlaying():
            self.player.pause()

    def waveform(self):
        try:
            program = ffmpeg()
        except RuntimeError:
            return
        proc = self.analysis = QProcess(self)
        proc.readyReadStandardOutput.connect(self.read_peaks)
        proc.finished.connect(self.read_peaks)
        proc.setStandardErrorFile(QProcess.nullDevice())
        proc.start(
            program,
            [
                "-nostdin",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-i",
                str(self.path),
                "-vn",
                "-map",
                "0:a:0",
                "-ac",
                "1",
                "-ar",
                "4000",
                "-f",
                "u8",
                "pipe:1",
            ],
        )

    def read_peaks(self):
        if self.sender() is not self.analysis or not self.analysis:
            return
        data = self.pending + bytes(self.analysis.readAllStandardOutput()).translate(
            PEAKS
        )
        n = len(data) // 80 * 80
        self.peaks.extend(max(data[i : i + 80]) for i in range(0, n, 80))
        self.pending = data[n:]
        if self.analysis.state() == QProcess.NotRunning and self.pending:
            self.peaks.append(max(self.pending))
            self.pending = b""
        if (
            self.analysis.state() == QProcess.NotRunning
            or len(self.peaks) // 2000 != (len(self.peaks) - n // 80) // 2000
        ):
            self.changed.emit()
