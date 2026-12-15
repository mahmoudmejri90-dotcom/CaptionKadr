"""Project-local media bin. Only local preferences contain file locations."""

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QMimeData, QProcess, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .cues import stamp
from .export import ffmpeg
from .media import FILTER, MEDIA, STILLS
from .sequence import inspect_clip
from .widgets import button, combo, label, row


def paths(data):
    if not data.hasUrls():
        return []
    files = [Path(u.toLocalFile()) for u in data.urls() if u.isLocalFile()]
    if len(files) != len(data.urls()) or not all(
        f.suffix.lower() in MEDIA + STILLS for f in files
    ):
        return []
    return files


class Shelf(QListWidget):
    imported = Signal(object)
    removed = Signal()

    def __init__(self):
        super().__init__()
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.CopyAction)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setIconSize(QSize(86, 51))
        self.setSpacing(2)
        self.setObjectName("poolList")

    def dragEnterEvent(self, e):
        if e.source() != self and paths(e.mimeData()):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        self.dragEnterEvent(e)

    def dropEvent(self, e):
        files = paths(e.mimeData())
        if e.source() != self and files:
            self.imported.emit(files)
            e.setDropAction(Qt.CopyAction)
            e.accept()

    def mimeData(self, items):
        data = QMimeData()
        data.setUrls(
            [
                QUrl.fromLocalFile(str(item.data(Qt.UserRole).path))
                for item in sorted(items, key=self.row)
                if item.data(Qt.UserRole).path
            ]
        )
        return data

    def startDrag(self, actions):
        items = self.selectedItems()
        if not items:
            return
        drag = QDrag(self)
        drag.setMimeData(self.mimeData(items))
        drag.setPixmap(items[0].icon().pixmap(100, 56))
        drag.exec(Qt.CopyAction)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Backspace, Qt.Key_Delete):
            self.removed.emit()
            return
        super().keyPressEvent(e)


class Pool(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.e = editor
        t = editor.trx
        self.setAcceptDrops(True)
        self.setObjectName("page")
        col = QVBoxLayout(self)
        col.setContentsMargins(8, 10, 8, 9)
        col.setSpacing(8)
        self.count = label("0", "mint")
        col.addLayout(
            row(
                label(t("Media pool"), "section"),
                self.count,
                None,
                button("＋ " + t("Import"), self.browse, "browse"),
            )
        )
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText(t("Search"))
        self.kind = combo([t("All"), t("Video"), t("Photo"), t("Audio")])
        self.kind.setMinimumWidth(88)
        self.kind.setMaximumWidth(105)
        col.addLayout(row(self.query, self.kind))
        self.items = Shelf()
        self.items.setAccessibleName(t("Media pool"))
        self.items.imported.connect(self.import_files)
        self.items.removed.connect(self.remove)
        self.items.itemDoubleClicked.connect(lambda _: self.append())
        self.items.itemSelectionChanged.connect(self.enable)
        self.query.textChanged.connect(self.filter)
        self.kind.currentIndexChanged.connect(self.filter)
        col.addWidget(self.items, 1)
        self.empty = label("⇣\n\n" + t("Drop files"), "poolDrop")
        self.empty.setParent(self.items.viewport())
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.tip = label(t("Pool hint"), "muted")
        self.tip.setWordWrap(True)
        col.addWidget(self.tip)
        self.append_btn = button("＋ " + t("Timeline"), self.append, "browse")
        self.insert_btn = button(
            "↓", lambda: self.append(True), "icon", t("Add at playhead")
        )
        self.del_btn = editor.icon_button(
            "trash", self.remove, t("Delete") + "  ·  " + t("Media pool")
        )
        col.addLayout(row(self.append_btn, self.insert_btn, None, self.del_btn))
        self.queue = []
        self.proc = None
        self.batch = QTimer(self)
        self.batch.setSingleShot(True)
        self.batch.timeout.connect(self.next_thumb)
        self.reload()

    def dragEnterEvent(self, e):
        if paths(e.mimeData()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = paths(e.mimeData())
        if files:
            self.import_files(files)
            e.acceptProposedAction()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.empty.setGeometry(self.items.viewport().rect().adjusted(8, 8, -8, -8))

    def browse(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, self.e.trx("Media pool"), "", FILTER
        )
        if files:
            self.import_files(files)

    def import_files(self, files):
        try:
            assets = [inspect_clip(p) for p in files]
            self.e.collect_assets(assets, history=True)
            self.query.clear()
            self.kind.setCurrentIndex(0)
            if self.items.count():
                self.items.setCurrentRow(self.items.count() - 1)
        except (ValueError, OSError, RuntimeError) as exc:
            self.e.note(str(exc))

    def enable(self):
        selected = self.items.selectedItems()
        available = bool(selected) and all(
            item.data(Qt.UserRole).online for item in selected
        )
        self.append_btn.setEnabled(available)
        self.insert_btn.setEnabled(available)
        self.del_btn.setEnabled(bool(selected))

    def append(self, at=False):
        files = [
            it.data(Qt.UserRole).path
            for it in sorted(self.items.selectedItems(), key=self.items.row)
        ]
        if files and all(files):
            self.e.attach_files(files, at=round(self.e.timeline.ms) if at else None)

    def remove(self):
        ids = {it.data(Qt.UserRole).uid for it in self.items.selectedItems()}
        if ids:
            self.e.remember("Media pool")
            self.e.assets = tuple(c for c in self.e.assets if c.uid not in ids)
            self.reload()

    def filter(self):
        k = [None, "video", "photo", "voice"][self.kind.currentIndex()]
        q = self.query.text().casefold().strip()
        n = 0
        for i in range(self.items.count()):
            it = self.items.item(i)
            clip = it.data(Qt.UserRole)
            match = (not k or k == clip.kind) and q in clip.title.casefold()
            it.setHidden(not match)
            if not match:
                it.setSelected(False)
            n += int(match)
        self.count.setText(str(n))
        self.empty.setVisible(self.items.count() == 0)
        self.empty.setGeometry(self.items.viewport().rect().adjusted(8, 8, -8, -8))
        self.enable()

    def reload(self):
        self.queue = []
        self.items.clear()
        for c in self.e.assets:
            kind = {
                "voice": self.e.trx("Audio"),
                "photo": self.e.trx("Photo"),
                "video": self.e.trx("Video"),
            }[c.kind]
            text = (
                c.title
                + "\n"
                + kind
                + "   ·   "
                + (
                    stamp(c.source)[3:12]
                    if c.source < 3600000
                    else stamp(c.source)[:8]
                    if c.kind != "photo"
                    else str(c.path.suffix[1:]).upper()
                    if c.path
                    else "?"
                )
            )
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, c)
            it.setToolTip(str(c.path or self.e.trx("Replace")))
            it.setSizeHint(QSize(80, 65))
            self.items.addItem(it)
            if c.path in self.e.thumbs:
                it.setIcon(self.e.thumbs[c.path])
            else:
                it.setIcon(self.fallback(c))
                if c.online:
                    self.queue.append(c)
        self.filter()
        self.batch.start(5)

    def fallback(self, c):
        pic = QPixmap(150, 86)
        pic.fill(QColor("#30284e" if c.kind == "voice" else "#192e45"))
        p = QPainter(pic)
        p.setPen(QColor("#a99bff" if c.kind == "voice" else "#76d8ff"))
        p.setFont(QFont("Segoe UI", 24))
        p.drawText(
            pic.rect(),
            Qt.AlignCenter,
            "♫" if c.kind == "voice" else "▧" if c.kind == "photo" else "▶",
        )
        p.end()
        return QIcon(pic)

    def next_thumb(self):
        if self.proc or not self.queue:
            return
        c = self.queue.pop(0)
        try:
            exe = ffmpeg()
        except RuntimeError:
            return
        args = [
            "-nostdin",
            "-v",
            "error",
            "-threads",
            "1",
            "-protocol_whitelist",
            "file",
        ]
        if c.kind == "voice":
            args += ["-t", "12"]
        if c.kind == "video":
            args += ["-ss", str(min(0.7, c.duration / 3000))]
        args += ["-i", str(c.path)]
        if c.kind == "voice":
            args += [
                "-filter_complex",
                "aformat=channel_layouts=mono,showwavespic=s=240x134:colors=0xb5a0ff:scale=sqrt",
            ]
        else:
            args += [
                "-vf",
                "scale=240:134:force_original_aspect_ratio=increase,crop=240:134",
            ]
        self.proc = q = QProcess(self)
        self.current = c
        q.finished.connect(self.complete)
        q.errorOccurred.connect(self.error)
        q.start(
            exe,
            [
                *args,
                "-frames:v",
                "1",
                "-threads",
                "1",
                "-c:v",
                "png",
                "-f",
                "image2pipe",
                "pipe:1",
            ],
        )

    def error(self, code):
        if code == QProcess.FailedToStart:
            self.complete(-1)

    def complete(self, code, *_):
        q = self.sender()
        if not q or q is not self.proc:
            return
        self.proc = None
        c = self.current
        pic = QPixmap()
        if not code and pic.loadFromData(q.readAllStandardOutput(), "PNG"):
            icon = QIcon(pic)
            self.e.thumbs[c.path] = icon
            if len(self.e.thumbs) > 250:
                self.e.thumbs.pop(next(iter(self.e.thumbs)))
            for i in range(self.items.count()):
                it = self.items.item(i)
                if it.data(Qt.UserRole).path == c.path:
                    it.setIcon(icon)
            self.e.timeline.update()
        q.deleteLater()
        self.batch.start(5)

    def shutdown(self):
        self.batch.stop()
        if self.proc:
            q = self.proc
            self.proc = None
            q.kill()
            q.waitForFinished(1600)
            q.deleteLater()


class PoolActions:
    def restore_assets(self, assets):
        links = self.library.media_links if self.library else {}
        fixed = []
        for c in assets:
            path = c.path or self.clip_links.get(c.uid) or links.get(c.uid)
            path = Path(path) if path else None
            if path and (
                not path.is_absolute() or path.suffix.lower() not in MEDIA + STILLS
            ):
                path = None
            fixed.append(replace(c, path=path))
        self.assets = tuple(fixed)
        self.pool.reload()

    def collect_assets(self, clips, history=False):
        seen = {c.path for c in self.assets}
        added = []
        for c in clips:
            if not c.path or c.path in seen:
                continue
            seen.add(c.path)
            original = replace(
                c.duplicate(),
                start=0,
                duration=3000 if c.kind == "photo" else c.source,
                gap=0,
                gain=100,
            )
            added.append(original)
            self.clip_links[original.uid] = c.path
        if added:
            if history:
                self.remember("Media pool")
            self.assets += tuple(added)
            self.pool.reload()
            self.remember_reference()
