"""A project chooser that runs before the editor or media players are constructed."""

from dataclasses import replace
from datetime import datetime
from itertools import count
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
)

from . import APP_NAME, __version__
from .brand import logo, ramp
from .cues import Cue, stamp
from .i18n import Locale
from .icons import mark
from .library import Choice, documents, project_paths, valid_name
from .project import EXT, RATES, Project, atomic, load_json, packed
from .render import Renderer
from .sequence import length
from .styles import ROOT, SIZES, load
from .widgets import button, combo, label, panel, row


def action(text, callback, role="", icon=None):
    btn = button(text, callback, role)
    btn.setAutoDefault(False)
    btn.setMinimumHeight(24)
    if icon:
        btn.setIcon(mark(icon, "#0b3128" if role == "primary" else "#90e9d6"))
        btn.setIconSize(QSize(17, 17))
    return btn


def show_path(widget, path, limit):
    text = str(path)
    widget.setText(widget.fontMetrics().elidedText(text, Qt.ElideMiddle, limit))
    widget.setToolTip(text)
    widget.setLayoutDirection(Qt.LeftToRight)


def example_project(t):
    """Use the editor's language order and only load the three featured looks."""
    lines = list(load_json(ROOT / "samples.json").values())[t.index]
    files = ("05-box", "282-royal-stamp", "324-jump-cut")
    cues = tuple(
        Cue(
            i * 3000, (i + 1) * 3000, text,
            look=load(ROOT / "presets" / f"{name}.json"),
        )
        for i, (text, name) in enumerate(zip(lines, files, strict=True))
    )
    return Project(
        cues, cues[0].look.copy(), title=t("Examples"), frame=45, local=True
    )


def shortcuts(t):
    card, layout = panel("projectPreview", 22)
    layout.addStretch()
    layout.addWidget(label(t("Shortcuts"), "section"))
    layout.addSpacing(4)
    for name, key, icon in (
        ("Play", "Ctrl+Enter", "play"),
        ("Presets", "Ctrl+P", "tiles"),
        ("Captions only", "Ctrl+Alt+E", "caption"),
        ("Export", "Ctrl+E", "export"),
    ):
        glyph = label("")
        glyph.setPixmap(mark(icon, "#78edca").pixmap(20, 20))
        caption = label(t(name))
        caption.setWordWrap(True)
        keycap = label(key, "lane_cue")
        keycap.setLayoutDirection(Qt.LeftToRight)
        keycap.setAlignment(Qt.AlignCenter)
        keycap.setFixedSize(98, 25)
        layout.addLayout(row(glyph, caption, None, keycap))
    layout.addStretch()
    return card


class NewProject(QDialog):
    def __init__(self, library, parent=None):
        super().__init__(parent)
        self.setWindowIcon(logo())
        self.library = library
        self.choice = None
        self.t = t = Locale(library.language)
        self.setLayoutDirection(t.direction)
        self.setWindowTitle(t("New project"))
        self.setMinimumWidth(492)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 22, 25, 22)
        layout.setSpacing(12)
        layout.addWidget(label(t("New project"), "projectHeading"))
        self.name = QLineEdit()
        self.name.setMaxLength(90)
        self.name.setAccessibleName(t("Project name"))
        self.name.setClearButtonEnabled(True)
        self.name.setPlaceholderText(t("Project name"))
        self.name.setMinimumHeight(28)
        layout.addWidget(label(t("Project name"), "heading"))
        layout.addWidget(self.name)
        self.location = QLineEdit()
        self.location.setLayoutDirection(Qt.LeftToRight)
        self.location.setAccessibleName(t("Location"))
        root = (
            library.project_folder
            if library.project_folder.is_dir()
            else library.drafts
        )
        self.location.setText(str(root))
        self.location.setCursorPosition(len(self.location.text()))
        layout.addWidget(label(t("Location"), "heading"))
        layout.addLayout(row(self.location, action(t("Browse"), self.browse)))
        self.summary = label("", "muted")
        self.summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.summary)
        self.ratio = combo(SIZES.keys())
        self.ratio.setMinimumWidth(205)
        self.rate = combo([str(r) + " fps" for r in RATES])
        self.rate.setMinimumWidth(100)
        self.rate.setCurrentIndex(RATES.index(30))
        for w in (self.ratio, self.rate):
            w.setLayoutDirection(Qt.LeftToRight)
        layout.addLayout(
            row(label(t("Timeline"), "heading"), None, self.ratio, self.rate)
        )
        self.error = label("", "projectError")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        self.create_btn = action(t("Create project"), self.create, "primary", "plus")
        self.create_btn.setDefault(True)
        layout.addLayout(
            row(None, action(t("Cancel"), self.reject, "quiet"), self.create_btn)
        )
        self.name.textChanged.connect(self.update_form)
        self.location.textChanged.connect(self.update_form)
        i = 1
        while (root / (t("Untitled") + f" {i:02}")).exists():
            i += 1
        self.name.setText(t("Untitled") + f" {i:02}")
        self.name.selectAll()
        self.name.setFocus()

    def browse(self):
        folder = QFileDialog.getExistingDirectory(
            self, self.t("Location"), self.location.text()
        )
        if folder:
            self.location.setText(str(Path(folder)))

    def update_form(self):
        name = self.name.text().strip()
        folder = Path(self.location.text().strip())
        valid = valid_name(name) and folder.is_absolute()
        self.create_btn.setEnabled(valid)
        self.error.setText(
            self.t("Invalid name") if name and not valid_name(name) else ""
        )
        show_path(
            self.summary,
            self.t("Created in") + "   ·   " + str(folder / name) if valid else "",
            436,
        )

    def create(self):
        name = self.name.text().strip()
        folder = Path(self.location.text().strip())
        try:
            if not folder.is_absolute() or not folder.is_dir():
                self.error.setText(self.t("Location") + "   ·   " + self.t("Browse"))
                return
            self.choice = Choice.new(
                folder, name, self.ratio.currentIndex(), RATES[self.rate.currentIndex()]
            )
        except FileExistsError:
            self.error.setText(self.t("Name in use"))
            self.name.selectAll()
            self.name.setFocus()
            return
        except (ValueError, OSError) as exc:
            self.error.setText(str(exc))
            return
        self.library.project_folder = folder
        self.accept()


def cover(state):
    """Render a caption from the selected project locally, without opening linked media."""
    pix = QPixmap(640, 360)
    pix.fill(QColor("#101927"))
    p = QPainter(pix)
    try:
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        cue = state.cues[state.index] if state else None
        if state and not cue.text.strip():
            cue = next((c for c in state.cues if c.text.strip()), None)
        s = (cue.look or state.style) if cue else None
        ink = QColor(s["active"] if s else "#4adbc3")
        if s and s["effect"] == "box" and s["background_opacity"]:
            ink = QColor(s["background"])
        p.fillRect(
            pix.rect(),
            ramp(0, 0, 640, 360, ink.darker(480).name(), "#11192d", "#231f40"),
        )
        p.setPen(QColor(195, 220, 255, 18))
        for x in range(0, 640, 32):
            p.drawLine(x, 0, x, 360)
        for y in range(0, 360, 32):
            p.drawLine(0, y, 640, y)
        if cue:
            from .gallery import compact

            adjusted = compact(s, 0.46)
            adjusted.update(y=50, x=0, align="Center", margin=8)
            shot = Renderer([replace(cue, look=None)], adjusted, (640, 360)).frame(
                (cue.start + cue.end) // 2
            )
            p.drawImage(0, 0, shot)
        else:
            p.drawPixmap(262, 122, 116, 116, logo().pixmap(128, 128))
        if state:
            total = max(state.cues[-1].end, length(state.clips), 1)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#30425a"))
            p.drawRoundedRect(29, 326, 582, 7, 3, 3)
            for c in state.cues:
                p.setBrush(ink if c is cue else QColor("#7790a8"))
                p.drawRoundedRect(
                    29 + int(582 * c.start / total),
                    326,
                    max(2, int(582 * (c.end - c.start) / total) - 2),
                    7,
                    2,
                    2,
                )
            x = 29 + int(582 * min(1, state.frame * 1000 / (state.fps * total)))
            p.fillRect(x - 1, 318, 3, 23, QColor("#98ffe3"))
    finally:
        p.end()
    pix.setDevicePixelRatio(2.0)
    return pix


class ProjectRow(QStyledItemDelegate):
    def paint(self, p, option, index):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        area = option.rect.adjusted(1, 2, -1, -2)
        active = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        p.setPen(QColor("#57c9ad" if active else "#496581" if hover else "#293549"))
        p.setBrush(QColor("#1b383d" if active else "#243244" if hover else "#182131"))
        p.drawRoundedRect(area, 7, 7)
        title, _, details = index.data().partition("\n")
        rtl = option.direction == Qt.RightToLeft
        icon = area.adjusted(10, 0, -10, 0)
        icon.setLeft(icon.right() - 25) if rtl else icon.setWidth(25)
        index.data(Qt.DecorationRole).paint(p, icon, Qt.AlignCenter)
        rect = area.adjusted(11 if rtl else 44, 4, -44 if rtl else -11, -4)
        align = Qt.AlignVCenter | (Qt.AlignRight if rtl else Qt.AlignLeft)
        f = option.font
        f.setPixelSize(14)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#b4ffe6" if active else "#ebf1ff"))
        p.drawText(
            rect.adjusted(0, 0, 0, -19),
            align,
            p.fontMetrics().elidedText(title, Qt.ElideMiddle, rect.width()),
        )
        f.setPixelSize(12)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor("#96d3c7" if active else "#a0aec6"))
        p.drawText(
            rect.adjusted(0, 20, 0, 0),
            align,
            p.fontMetrics().elidedText(details, Qt.ElideRight, rect.width()),
        )
        p.restore()


class Launcher(QDialog):
    def __init__(self, library, previous=None, parent=None):
        super().__init__(parent)
        self.library = library
        self.previous = previous
        self.choice = None
        self.example = None
        self.t = t = Locale(library.language)
        self.setLayoutDirection(t.direction)
        self.setLocale(t.locale)
        self.setWindowIcon(logo())
        self.setWindowTitle(APP_NAME + "    ·    " + t("Project library"))
        self.resize(920, 592)
        self.setMinimumSize(792, 502)
        self.setObjectName("launcher")
        self.setAcceptDrops(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 22)
        outer.setSpacing(17)
        brand = label("")
        brand.setPixmap(self.windowIcon().pixmap(35, 35))
        self.new_btn = action(t("New project"), self.create, "primary", "plus")
        self.browse_btn = action(t("Open project"), self.browse, "", "openfile")
        outer.addLayout(
            row(
                brand,
                label(APP_NAME, "brand"),
                label("  " + __version__, "muted"),
                None,
                self.browse_btn,
                self.new_btn,
            )
        )
        layout = QHBoxLayout()
        layout.setSpacing(20)
        outer.addLayout(layout, 1)
        left = QVBoxLayout()
        left.setSpacing(11)
        layout.addLayout(left, 1)
        self.count = label("", "mint")
        self.add_btn = action(t("Add folder"), self.add_folder, "quiet", "folder")
        heading = label(t("Project library"), "projectHeading")
        heading.setWordWrap(True)
        heading.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        left.addLayout(row(heading, self.count))
        self.search = QLineEdit()
        self.search.setPlaceholderText(t("Search") + "…")
        self.search.setAccessibleName(t("Search"))
        self.search.setMinimumHeight(25)
        self.search.addAction(mark("find"), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        left.addLayout(row(self.search, self.add_btn))
        self.projects = QListWidget()
        self.projects.setObjectName("projects")
        self.projects.setItemDelegate(ProjectRow(self.projects))
        self.projects.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.projects.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.projects.setAccessibleName(t("Project library"))
        self.projects.setIconSize(QSize(25, 25))
        self.projects.setUniformItemSizes(True)
        self.projects.setTextElideMode(Qt.ElideMiddle)
        left.addWidget(self.projects, 1)
        self.empty = label(t("No projects"), "poolDrop")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        left.addWidget(self.empty, 1)
        self.shortcuts = shortcuts(t)
        left.addWidget(self.shortcuts, 1)
        self.hint = label("", "projectError")
        self.hint.setWordWrap(True)
        left.addWidget(self.hint)
        self.hint.hide()
        right, details = panel("projectPreview", 16)
        right.setFixedWidth(354)
        details.setSpacing(10)
        layout.addWidget(right)
        self.tag = label("", "mint")
        details.addWidget(self.tag)
        self.art = label("")
        self.art.setAlignment(Qt.AlignCenter)
        self.art.setFixedSize(320, 180)
        details.addWidget(self.art)
        self.title = label("", "projectTitle")
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.meta = label("", "heading")
        self.stats = label("", "muted")
        self.stats.setWordWrap(True)
        self.location = label("", "muted")
        self.location.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        for w in (self.title, self.meta, self.stats, self.location):
            details.addWidget(w)
        details.addStretch()
        self.open_btn = action(t("Continue"), self.choose, "browse", "play")
        self.open_btn.setMinimumHeight(31)
        self.example_btn = action(t("Examples"), self.try_example, "", "film")
        self.example_btn.setMinimumHeight(31)
        self.example_btn.setToolTip(t("Editable text") + "   ·   " + t("Save a copy"))
        details.addLayout(row(self.example_btn, self.open_btn))
        self.pending = QTimer(self)
        self.pending.setSingleShot(True)
        self.pending.setInterval(65)
        self.pending.timeout.connect(self.preview)
        self.projects.currentRowChanged.connect(self.prepare)
        self.projects.itemActivated.connect(self.choose)
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.choose)
        for chord, slot in [
            ("Ctrl+N", self.create),
            ("Ctrl+O", self.browse),
            ("Ctrl+F", self.search.setFocus),
        ]:
            shortcut = QShortcut(QKeySequence(chord), self)
            shortcut.activated.connect(slot)
        self.files = documents(library)
        if previous:
            self.files[previous.path] = previous.state.title
        if not self.files:
            self.example_btn.setObjectName("browse")
        self.populate()
        self.projects.setFocus() if self.projects.count() else self.new_btn.setFocus()

    def populate(self):
        self.projects.clear()
        last = self.previous.path if self.previous else None
        rows = []
        t = self.t
        for path, stored in self.files.items():
            try:
                modified = path.stat().st_mtime
            except (ValueError, OSError):
                if path != last:
                    continue
                modified = 0
            title = stored
            if path not in self.library.catalog and path != last:
                try:
                    title = load_json(path).get("title") or path.stem
                    if not isinstance(title, str):
                        title = path.stem
                except (AttributeError, ValueError, OSError, RecursionError):
                    title = path.stem
            date = (
                datetime.fromtimestamp(modified).strftime("%Y-%m-%d   %H:%M")
                if modified
                else ""
            )
            text = t("Untitled") if title == "Untitled" else title
            rows.append((path != last, -modified, path, text, date))
        for other, _, path, text, date in sorted(rows):
            item = QListWidgetItem(self.projects)
            item.setText(text + "\n" + date + "     ·     " + path.parent.name)
            item.setData(Qt.UserRole, str(path))
            item.setToolTip(str(path))
            item.setIcon(
                mark("film" if other else "play", "#849fcb" if other else "#78edca")
            )
            item.setSizeHint(QSize(160, 58))
        self.filter()

    def current(self):
        it = self.projects.currentItem()
        return Path(it.data(Qt.UserRole)) if it and not it.isHidden() else None

    def filter(self):
        terms = self.search.text().lower().split()
        visible = []
        for i in range(self.projects.count()):
            item = self.projects.item(i)
            match = (item.text() + " " + item.toolTip()).lower()
            item.setHidden(not all(word in match for word in terms))
            if not item.isHidden():
                visible.append(i)
        self.count.setText("  " + str(len(visible)))
        self.projects.setVisible(bool(visible))
        self.projects.setCurrentRow(visible[0] if visible else -1)
        self.prepare()

    def prepare(self):
        self.pending.stop()
        self.hint.hide()
        first = not self.projects.count()
        self.shortcuts.setVisible(first)
        self.empty.setVisible(not first and not self.current())
        self.open_btn.setVisible(not first)
        self.open_btn.setEnabled(False)
        if not self.current():
            self.preview()
        else:
            self.pending.start()

    def load(self, path):
        if self.previous and path == self.previous.path:
            return self.previous
        return Choice.open(path)

    def preview(self):
        path = self.current()
        t = self.t
        self.meta.clear()
        self.stats.clear()
        self.location.clear()
        self.tag.setText(t("Project"))
        self.open_btn.setEnabled(False)
        self.open_btn.setText(t("Open project"))
        if not self.projects.count():
            try:
                if self.example is None:
                    self.example = example_project(t)
                self.art.setPixmap(cover(self.example))
            except (OSError, ValueError, IndexError, TypeError):
                self.art.setPixmap(cover(None))
                self.title.setText(t("Unavailable"))
                self.example_btn.setEnabled(False)
                return
            self.tag.setText(t("Examples"))
            self.title.setText(t("Editable text"))
            self.show_format(self.example)
            n = len(self.example.cues)
            self.stats.setText(f"{t('Captions')}  {n}     ·     {t('Presets')}  {n}")
            self.location.setText(t("Autosave") + "   ·   " + t("Local only"))
            self.open_btn.setEnabled(True)
            return
        if path is None:
            self.art.setPixmap(cover(None))
            self.title.setText(APP_NAME)
            self.stats.setText(
                t("Open project")
                + "   ·   Ctrl+O\n"
                + t("New project")
                + "   ·   Ctrl+N"
            )
            self.tag.setText(t("Project library"))
            self.open_btn.setText(t("New project"))
            self.open_btn.setIcon(mark("plus"))
            self.open_btn.setEnabled(True)
            return
        self.open_btn.setIcon(mark("play", "#90e9d6"))
        show_path(self.location, path, 308)
        try:
            choice = self.load(path)
            state = choice.state
            self.art.setPixmap(cover(state))
        except (OSError, ValueError, RecursionError, OverflowError, TypeError):
            self.title.setText(self.t("Unavailable"))
            self.art.setPixmap(cover(None))
            return
        if choice is self.previous:
            self.tag.setText(t("Recovered" if choice.recovered else "Last project"))
            self.open_btn.setText(t("Continue"))
        name = t("Untitled") if state.title == "Untitled" else state.title
        self.title.setText(
            self.title.fontMetrics().elidedText(name, Qt.ElideMiddle, 306)
        )
        self.title.setToolTip(name)
        self.show_format(state)
        self.stats.setText(
            f"{t('Captions')}  {sum(bool(c.text.strip()) for c in state.cues)}     ·     {t('Clips')}  {len(state.clips)}"
        )
        self.open_btn.setEnabled(True)

    def show_format(self, state):
        duration = max(state.cues[-1].end, length(state.clips))
        self.meta.setText(
            f"{list(SIZES)[state.ratio].split()[0]}    ·    {state.fps} fps    ·    {stamp(duration)[:8]}"
        )

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.projects.hasFocus():
            self.choose()
            return
        super().keyPressEvent(event)

    def choose(self, *_):
        path = self.current()
        if path:
            self.select_path(path)
        elif not self.search.text().strip() or self.sender() is self.open_btn:
            self.create()

    def finish(self, choice):
        self.pending.stop()
        self.choice = choice
        self.accept()

    def select_path(self, path):
        try:
            self.finish(self.load(Path(path)))
        except (OSError, ValueError, RecursionError):
            self.hint.setText(self.t("Unavailable") + "   ·   " + Path(path).name)
            self.hint.show()

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            self.t("Open project"),
            str(self.library.project_folder),
            f"{APP_NAME} (*.motiontype)",
        )
        if path:
            self.select_path(Path(path))

    def create(self):
        dialog = NewProject(self.library, self)
        if dialog.exec() == QDialog.Accepted:
            self.finish(dialog.choice)
        dialog.deleteLater()

    def try_example(self):
        """Create a private, editable copy only after an explicit click."""
        try:
            demo = self.example or example_project(self.t)
            for i in count(1):
                name = f"{demo.title} {i:02}"
                folder = self.library.drafts / name
                try:
                    folder.mkdir()
                    break
                except FileExistsError:
                    continue
            path = folder / (name + EXT)
            try:
                atomic(path, packed(replace(demo, title=name).encode()))
            except OSError:
                folder.rmdir()
                raise
            self.finish(Choice.open(path))
        except (OSError, ValueError, IndexError, TypeError) as exc:
            self.hint.setText(self.t("Unavailable") + "   ·   " + str(exc))
            self.hint.show()

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, self.t("Add folder"), str(self.library.project_folder)
        )
        if folder:
            self.include(Path(folder))

    def include(self, folder):
        for path in project_paths(folder):
            if path not in self.files:
                try:
                    self.files[path] = Choice.open(path).state.title
                except (OSError, ValueError, RecursionError):
                    continue
                self.library.catalog[path] = self.files[path]
        self.search.clear()
        self.populate()
        try:
            self.library.preferences()
        except OSError as exc:
            self.hint.setText(str(exc))
            self.hint.show()

    @staticmethod
    def dropped(event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            path = Path(urls[0].toLocalFile())
            if path.suffix.lower() == EXT or path.is_dir():
                return path

    def dragEnterEvent(self, event):
        if self.dropped(event):
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = self.dropped(event)
        if path:
            event.acceptProposedAction()
            self.include(path) if path.is_dir() else self.select_path(path)
