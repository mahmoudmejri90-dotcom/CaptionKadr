"""Single-track editor with project recovery, local styles and undoable edits."""

import json
from bisect import bisect_right
from dataclasses import replace
from pathlib import Path
from time import perf_counter

from PySide6.QtCore import QSignalBlocker, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontDatabase,
    QImageReader,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QScrollBar,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import APP_NAME, styles
from .brand import logo
from .browser import Browser
from .cues import (
    Cue,
    parse_srt,
    parse_stamp,
    parse_vtt,
    parse_words,
    segment,
    stamp,
    validate,
)
from .deck import MediaDeck
from .editing import divide, merge, problems, shift, trim
from .export import Cancelled, export
from .i18n import LANGS, Locale
from .icons import mark as icon
from .media import MEDIA, STILLS, Reference
from .pool import Pool, PoolActions
from .project import EXT, GUIDES, OUTPUTS, RATES
from .render import Renderer, frame_count, frame_ms
from .scrub import ScrubSpin
from .selection import ALL, GROUP, SINGLE, TRACK, CaptionList, Selection, targets
from .session import Session
from .strip import WordStrip
from .widgets import (
    CaptionDelegate,
    Monitor,
    ResolutionPicker,
    Timeline,
    button,
    combo,
    label,
    panel,
    row,
    scroll,
)
from .workbench import Workbench

FORMAT_NAMES = [
    "MOV  ·  4444 + α",
    "PNG  ·  RGBA",
    "MP4  ·  H.264",
    "SRT  ·  UTF-8",
    "ASS  ·  UTF-8",
    "VTT  ·  WebVTT",
    "MP4  ·  Media + CC",
]
SAMPLE = [
    Cue(0, 3000, "Every frame tells a story"),
    Cue(3000, 6000, "كُلّ لقطة تحكي حكاية"),
    Cue(6000, 9000, "Chaque image raconte une histoire"),
]


class Job(QThread):
    progress = Signal(int)
    result = Signal(str, str)

    def __init__(self, *args, reference=None):
        self.reference = reference
        super().__init__()
        self.args = args

    def run(self):
        try:
            export(
                *self.args,
                reference=self.reference,
                progress=self.progress.emit,
                cancel=self.isInterruptionRequested,
            )
            self.result.emit("Saved", str(self.args[0]))
        except Cancelled:
            self.result.emit("Cancel", "")
        except Exception as e:
            self.result.emit("Error", str(e))


class Editor(Selection, Workbench, PoolActions, MediaDeck, Session, QMainWindow):
    def __init__(self, library=None, *, initial=None):
        super().__init__()
        self.setWindowIcon(logo())
        self.setMinimumSize(968, 625)
        self.resize(1380, 850)
        self.presets = styles.presets()
        self.previews = {}
        self.thumbs = {}
        self.favorites = library.favorites if library else set()
        self.samples = json.loads(
            (styles.ROOT / "samples.json").read_text(encoding="utf8")
        )
        self.global_style = self.presets[4].copy()
        self.pristine = True
        self.cues = SAMPLE.copy()
        self.index = 0
        self.picked = frozenset((0,))
        self.pick_anchor = 0
        self.inspecting = False
        self.number_edit = None
        self.frame = 0
        self.ratio_index = 0
        self.rate_value = 30
        self.job = None
        self.loading = True
        self.copied = None
        self.folder = None
        self.drag_origin = None
        self.saved_key = "Ready"
        self.plate = None
        self.focus_mode = False

        self.cps = 20
        self.trx = Locale(library.language if library else "en")
        self.setAcceptDrops(True)
        self.audition = QTimer(self)
        self.audition.setInterval(33)
        self.audition.timeout.connect(self.show_audition)
        self.clipboard_edit = None
        self.shuttle_rate = 1
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.review_timer = QTimer(self)
        self.review_timer.setSingleShot(True)
        self.review_timer.timeout.connect(self.scan)
        self.init_tracks()
        self.media = Reference(self)
        self.missing_reference = None
        self.media.changed.connect(self.media_ui)
        self.media.failure.connect(self.media_error)
        self.media.frameReady.connect(self.show_video)
        self.init_session(library)
        self.build()
        self.loading = False
        self.refresh(0, frame=24)
        self.media_ui()
        self.start_session(initial)
        self.review_timer.start(10)

    def commands(self):
        return [
            (
                "Project",
                [
                    ("Project library", "Ctrl+Shift+O", self.choose_project),
                    ("New project", "Ctrl+N", lambda: self.choose_project(new=True)),
                    ("Open", "Ctrl+O", self.open_dialog),
                    ("Recent projects", "", None),
                    ("Save", "Ctrl+S", self.save_project),
                    ("Save as", "Ctrl+Shift+S", self.save_as),
                    ("Open folder", "", self.projects_folder),
                    ("Import", "Ctrl+I", self.open_file),
                    ("Media", "Ctrl+M", self.open_media),
                    (
                        "Media pool",
                        "Ctrl+Shift+I",
                        lambda: self.library_tabs.setCurrentIndex(1),
                    ),
                    ("Clips", "Ctrl+Shift+M", self.clip_dialog),
                    (
                        "Captions only",
                        "Ctrl+Alt+E",
                        lambda: self.caption_export.showMenu(),
                    ),
                    ("Export", "Ctrl+E", self.export_dialog),
                    ("Save frame", "Ctrl+Shift+E", self.save_frame),
                    ("Examples", "", None),
                ],
            ),
            (
                "Edit",
                [
                    ("Undo", "Ctrl+Z", self.undo),
                    ("Redo", "Ctrl+Y", self.redo),
                    ("Select all", "Ctrl+Shift+A", self.select_all_captions),
                    ("Select same style", "Ctrl+Alt+A", self.select_same),
                    ("Style all", "", self.style_everywhere),
                    ("Presets", "Ctrl+P", self.gallery),
                    ("Copy style", "Ctrl+Alt+C", self.copy_style),
                    ("Paste style", "Ctrl+Alt+V", self.paste_style),
                    ("Use track style", "", self.unlink),
                    (
                        "Duplicate",
                        "Ctrl+D",
                        lambda: (
                            self.timeline_action("Duplicate")
                            if self.timeline.hasFocus()
                            else self.duplicate()
                        ),
                    ),
                    (
                        "Split",
                        "Ctrl+K",
                        lambda: (
                            self.timeline_action("Split")
                            if self.timeline.hasFocus()
                            else self.split_at()
                        ),
                    ),
                    ("Add at playhead", "Ctrl+H", self.add_here),
                    ("Word timing", "Ctrl+W", self.word_timing),
                    ("Set start", "Alt+I", lambda: self.mark_edge(True)),
                    ("Set end", "Alt+O", lambda: self.mark_edge(False)),
                    ("Merge", "Ctrl+J", self.join_next),
                    (
                        "Delete",
                        "Ctrl+Delete",
                        lambda: (
                            self.timeline_action("Delete")
                            if self.timeline.hasFocus()
                            else self.remove_cue()
                        ),
                    ),
                    ("Remove empty", "", self.clear_empty),
                    ("Find and replace", "Ctrl+F", self.find_text),
                ],
            ),
            (
                "Tools",
                [
                    ("Auto sync", "Ctrl+Shift+W", self.auto_sync),
                    ("Shift timing", "Ctrl+T", self.shift_dialog),
                    ("Translate", "Ctrl+L", self.translate_dialog),
                    ("Review", "F8", self.review),
                    ("Play", "Ctrl+Return", self.play),
                    ("Full screen", "F11", self.full_preview),
                    ("Previous", "Alt+Left", lambda: self.step(-1)),
                    ("Next", "Alt+Right", lambda: self.step(1)),
                    ("Zoom +", "Ctrl+=", lambda: self.zoom(self.timeline.zoom * 2)),
                    ("Zoom −", "Ctrl+-", lambda: self.zoom(self.timeline.zoom // 2)),
                    ("Fit", "Ctrl+0", lambda: self.zoom(1)),
                    ("Focus cue", "Ctrl+2", self.zoom_cue),
                    ("Words", "Ctrl+Shift+T", self.toggle_words),
                    ("Shortcuts", "F1", self.shortcuts),
                ],
            ),
        ]

    def icon_button(self, key, fn, tip, role="icon"):
        btn = button("", fn, role, tip)
        btn.setIcon(icon(key))
        btn.setIconSize(QSize(17, 17))
        btn.setFixedSize(31, 29)
        return btn

    def menu_button(self, key):
        b = button(self.trx(key), lambda: None, "menu")
        b.setMenu(QMenu(b))
        return b

    def menus(self, layout):
        t = self.trx
        for key, items in self.commands():
            b = self.menu_button(key)
            layout.addWidget(b)
            m = b.menu()
            for name, shortcut, action in items:
                if name == "Recent projects":
                    self.recents = m.addMenu(t(name))
                    self.recent_menu()
                elif name == "Examples":
                    examples = m.addMenu(t(name))
                    for i, native in enumerate(LANGS.values(), 1):
                        examples.addAction(native).triggered.connect(
                            lambda _, n=i: self.sample_language(n)
                        )
                else:
                    act = m.addAction(
                        t(name)
                        if not name.startswith("Zoom ")
                        else t("Zoom") + name[-2:]
                    )
                    if shortcut:
                        act.setShortcut(QKeySequence(shortcut))
                        self.centralWidget().addAction(act)
                    act.triggered.connect(lambda checked=False, fn=action: fn())
                    if name == "Undo":
                        self.undo_action = act
                    if name == "Redo":
                        self.redo_action = act
            if key == "Project":
                self.project_menu = m
        self.languages = combo(LANGS.values())
        self.languages.setFixedWidth(136)
        self.languages.setLayoutDirection(Qt.LeftToRight)
        self.languages.setCurrentIndex(t.index)
        self.languages.view().setMinimumWidth(170)
        self.languages.setToolTip(t("Language") + "  /  Language")
        self.languages.setAccessibleName(t("Language"))
        self.languages.activated.connect(self.change_language)

    def build(self):
        t = self.trx
        self.setLayoutDirection(t.direction)
        self.setLocale(t.locale)
        self.controls = {}
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setSpacing(6)
        root.setObjectName("studio")
        layout.setContentsMargins(0, 0, 0, 0)
        bar, b = panel("bar", 9)
        b.setContentsMargins(15, 9, 13, 9)
        header = row()
        mark = label("")
        mark.setPixmap(self.windowIcon().pixmap(32, 32))
        header.addWidget(mark)
        header.addWidget(label(APP_NAME + "   ", "brand"))
        self.menus(header)
        header.addStretch()
        self.project_button = button(t("Untitled"), self.save_as, "quiet", t("Save as"))
        self.project_button.setMaximumWidth(165)
        self.project_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        header.addWidget(self.project_button, 3)
        self.save_label = label("", "muted")
        self.saved_state(self.saved_key)
        header.addWidget(self.save_label)
        header.addStretch()
        self.undo_btn = self.icon_button("undo", self.undo, t("Undo"))
        self.redo_btn = self.icon_button("redo", self.redo, t("Redo"))
        for btn in (self.undo_btn, self.redo_btn):
            btn.setFixedSize(35, 31)
            header.addWidget(btn)
        header.addWidget(
            self.icon_button("save", self.save_project, t("Save") + "  Ctrl+S")
        )
        header.addSpacing(6)
        globe = label("")
        globe.setPixmap(icon("globe", "#76dabc").pixmap(17, 17))
        header.addWidget(globe)
        header.addWidget(self.languages)
        header.addSpacing(6)
        self.presets_btn = button(
            t("Presets") + "   " + str(len(self.presets)),
            self.gallery,
            "browse",
            t("Presets") + "   Ctrl+P",
        )
        self.presets_btn.setIcon(icon("tiles", "#9cecd3"))
        header.addWidget(self.presets_btn)
        self.caption_export = button(
            t("Captions only") + "  ⌄",
            lambda: None,
            "deliver",
            t("No video or audio") + "    Ctrl+Alt+E",
        )
        self.caption_export.setIcon(icon("caption", "#b2daff"))
        menu = QMenu(self.caption_export)
        self.caption_export.setMenu(menu)

        def item(k, title):
            a = menu.addAction(title)
            a.setData(k)
            a.triggered.connect(lambda checked=False, key=k: self.export_captions(key))

        menu.setObjectName("captionsOut")
        menu.addAction(t("Editable text")).setEnabled(False)
        item("srt", "SRT    ·    " + t("Captions"))
        item("words", "SRT    ·    " + t("One word per cue"))
        item("vtt", "VTT    ·    WebVTT")
        item("ass", "ASS    ·    " + t("Style"))
        item("txt", "TXT    ·    " + t("Text"))
        item("json", "JSON    ·    " + t("Word timing") + "  (ms)")
        menu.addSeparator()
        menu.addAction(t("Transparent overlay")).setEnabled(False)
        item("mov", "MOV    ·    ProRes 4444 + Alpha")
        item("png", "PNG    ·    RGBA")
        header.addWidget(self.caption_export)
        b.addLayout(header)
        layout.addWidget(bar)
        middle = QHBoxLayout()
        middle.setSpacing(6)
        middle.setContentsMargins(7, 0, 7, 0)
        layout.addLayout(middle, 1)

        area = self.library_tabs = QTabWidget()
        area.setObjectName("workspace")
        area.tabBar().setExpanding(True)
        area.tabBar().setUsesScrollButtons(False)
        area.tabBar().setElideMode(Qt.ElideRight)
        area.setFixedWidth(304)
        area.setIconSize(QSize(15, 15))
        middle.addWidget(area)
        left, v = panel("page", 10)
        v.setSpacing(7)
        left.setMinimumHeight(386)
        area.addTab(scroll(left), icon("caption"), t("Captions"))
        self.pool = Pool(self)
        area.addTab(self.pool, icon("film"), t("Media"))
        self.counter = label("", "mint")
        v.addLayout(
            row(
                label(t("Captions"), "section"),
                self.counter,
                None,
                self.icon_button("plus", self.add_cue, t("Add") + "  ·  " + t("Cue")),
                button(
                    t("Import"), self.open_file, "browse", t("Import") + "   Ctrl+I"
                ),
            )
        )
        self.all_button = button(t("Select all"), self.toggle_all, "toggle")
        self.all_button.setCheckable(True)
        self.all_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.batch_count = label("", "mint")
        same = button(
            "◆", self.select_same, "quiet", t("Select same style") + "   Ctrl+Alt+A"
        )
        same.setStyleSheet("color:#bfacff;font-size:15px;padding:3px 4px")
        v.addLayout(row(self.all_button, self.batch_count, same))
        self.list = CaptionList(self)
        self.list.setMinimumHeight(82)
        self.list.setObjectName("cues")
        self.list.setItemDelegate(CaptionDelegate(self.list))
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.currentRowChanged.connect(self.select)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.cue_menu)
        self.list.setAccessibleName(t("Captions"))
        v.addWidget(self.list, 1)
        self.template = combo([t("Title") + " +", *[t(k) for k in styles.TEMPLATES]])
        self.template.view().setMinimumWidth(235)
        self.template.activated.connect(self.add_template)
        self.template.setMinimumWidth(66)
        self.template.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.more = self.menu_button("Edit")
        for key, fn in [
            ("New project", lambda: self.choose_project(new=True)),
            ("Duplicate", self.duplicate),
            ("Split", self.split_at),
            ("Merge", self.join_next),
            ("Shift timing", self.shift_dialog),
            ("Delete", self.remove_cue),
        ]:
            self.more.menu().addAction(t(key)).triggered.connect(lambda _, f=fn: f())
        v.addLayout(
            row(
                self.template,
                self.more,
                button(
                    t("Find"),
                    self.find_text,
                    "quiet",
                    t("Find and replace") + "   Ctrl+F",
                ),
            )
        )
        self.timing = button(
            "", self.word_timing, "browse", t("Word timing") + "   Ctrl+W"
        )
        self.timing.setStyleSheet("padding:2px 6px;font-size:12px")
        self.speed_label = label("", "muted")
        v.addLayout(
            row(label(t("Text"), "heading"), self.speed_label, None, self.timing)
        )
        self.edit = QPlainTextEdit()
        self.edit.setFixedHeight(77)
        self.edit.setUndoRedoEnabled(False)
        self.edit.setAcceptDrops(False)
        self.edit.viewport().setAcceptDrops(False)
        self.edit.setPlaceholderText(t("Text") + "…")
        self.edit.setAccessibleName(t("Text"))
        self.edit.textChanged.connect(self.change_text)
        v.addWidget(self.edit)
        self.start = QLineEdit()
        self.duration = ScrubSpin(t, 10)
        self.duration.limit_value = lambda: (
            (
                self.cues[self.index + 1].start
                if self.index + 1 < len(self.cues)
                else 359999999
            )
            - self.cues[self.index].start
        )
        self.duration.ended.connect(
            lambda cancel: None if cancel else self.change_time()
        )
        self.duration.setButtonSymbols(QSpinBox.PlusMinus)
        self.duration.setRange(1, 359999999)
        self.duration.setSuffix(" ms")
        self.duration.setGroupSeparatorShown(False)
        for widget, key in [(self.start, "Start"), (self.duration, "Duration")]:
            widget.setLayoutDirection(Qt.LeftToRight)
            widget.setMinimumWidth(0)
            widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            widget.setAccessibleName(t(key))
            widget.editingFinished.connect(self.change_time)
        self.start.setToolTip(t("Start") + "   HH:MM:SS,mmm")
        v.addLayout(row(label(t("Start"), "muted"), label(t("Duration"), "muted")))
        v.addLayout(row(self.start, self.duration))
        self.blank_btn = button("", self.show_empty, "warn")
        self.blank_btn.hide()
        self.trash_empty = self.icon_button(
            "trash", self.clear_empty, t("Remove empty") + "   ·   Ctrl+Z"
        )
        self.trash_empty.hide()
        self.blank_btn.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        v.addLayout(row(self.blank_btn, self.trash_empty))
        self.browser = Browser(self)
        area.addTab(self.browser, icon("tiles"), t("Presets"))
        for i, key in enumerate(("Captions", "Media pool", "Presets")):
            area.setTabToolTip(i, t(key))

        stage, sv = panel("stage", 9)
        sv.setSpacing(5)
        middle.addWidget(stage, 1)
        self.ratio = ResolutionPicker(styles.SIZES)
        self.ratio.setMinimumWidth(78)
        self.ratio.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.ratio.view().setMinimumWidth(180)
        self.ratio.setMaximumWidth(180)
        self.ratio.setLayoutDirection(Qt.LeftToRight)
        self.rate = combo([str(n) + " fps" for n in RATES])
        self.rate.setCurrentIndex(2)
        self.rate.setMinimumWidth(80)
        self.rate.setMaximumWidth(95)
        self.rate.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.rate.setLayoutDirection(Qt.LeftToRight)
        self.ratio.currentIndexChanged.connect(self.change_format)
        self.rate.currentIndexChanged.connect(self.change_format)
        self.guides = combo([t(k) for k in GUIDES])
        self.guides.setMinimumWidth(83)
        self.guides.view().setMinimumWidth(143)
        self.guides.setMaximumWidth(118)
        self.guides.setToolTip(t("Safe zones") + "  ·  " + t("Preview"))
        self.guides.setAccessibleName(t("Safe zones"))
        self.guides.currentIndexChanged.connect(self.monitor_options)
        self.alpha = self.icon_button(
            "grid", lambda: self.monitor_mode(False), t("Grid") + " / " + t("Matte")
        )
        self.alpha.setCheckable(True)
        self.scenery = self.icon_button(
            "mountain",
            lambda: self.monitor_mode(True),
            t("Preview") + " · " + t("Background"),
        )
        self.scenery.setCheckable(True)
        self.scenery.setChecked(True)
        self.scenery.setEnabled(self.plate is None)
        self.photo_btn = self.icon_button(
            "photo", self.backdrop, t("Preview") + "  ·  JPG / PNG"
        )
        self.photo_btn.setCheckable(True)
        self.photo_btn.setChecked(self.plate is not None)
        self.alpha.setEnabled(self.plate is None)
        self.guides.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        monitor_tools = row(
            self.ratio, self.rate, self.guides, self.scenery, self.photo_btn, self.alpha
        )
        monitor_tools.insertStretch(2, 1)
        monitor_tools.setStretchFactor(self.ratio, 6)
        monitor_tools.setStretchFactor(self.rate, 3)
        monitor_tools.setStretchFactor(self.guides, 4)
        sv.addLayout(monitor_tools)
        self.deck_controls(sv)
        self.monitor = Monitor()
        self.monitor.plate = self.plate
        self.monitor.landscape = True
        self.monitor.checker = False
        self.monitor.moved.connect(self.move_text)
        self.monitor.moveStart.connect(self.begin_drag)
        self.monitor.moveEnd.connect(self.end_drag)
        self.monitor.setToolTip(t("Position") + "  ·  X / Y")
        sv.addWidget(self.monitor, 1)
        self.strip = WordStrip()
        self.strip.labels = (t("Position"), t("Emphasis"))
        self.strip.jump.connect(self.jump_word)
        self.strip.accent.connect(self.toggle_word)
        sv.addWidget(self.strip)
        self.loop = QCheckBox(t("Loop"))
        self.play_btn = button("", self.play, "primary", t("Play") + "   Ctrl+Enter")
        self.play_btn.setMinimumWidth(64)
        self.play_btn.setIconSize(QSize(18, 18))
        prev = self.icon_button(
            "back", lambda: self.step(-1), t("Previous") + "   Alt+Left"
        )
        nxt = self.icon_button("next", lambda: self.step(1), t("Next") + "   Alt+Right")
        home = self.icon_button(
            "start", lambda: self.step(-self.frame), t("Start"), "quiet"
        )
        self.full_btn = self.icon_button(
            "fit", self.full_preview, t("Full screen") + "   F11 / Esc"
        )
        frame_btn = self.icon_button(
            "camera", self.save_frame, t("Save frame") + "   Ctrl+Shift+E"
        )
        transport = row(
            None,
            home,
            prev,
            self.play_btn,
            nxt,
            self.loop,
            frame_btn,
            self.full_btn,
            None,
        )
        from PySide6.QtWidgets import QBoxLayout

        transport.setDirection(
            QBoxLayout.RightToLeft
            if t.direction == Qt.RightToLeft
            else QBoxLayout.LeftToRight
        )
        sv.addLayout(transport)

        right, rv = panel(margin=8)
        self.inspector = right
        right.setFixedWidth(285)
        rv.setSpacing(7)
        middle.addWidget(right)
        self.scope = combo(targets(t, len(self.cues), 1))
        self.scope.setToolTip(t("Style") + "  ·  " + t("Track") + " / " + t("This cue"))
        self.scope.setMinimumWidth(96)
        self.scope.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.scope.currentIndexChanged.connect(self.scope_change)
        self.copy_btn = self.icon_button(
            "copy", self.copy_style, t("Copy style") + "   Ctrl+Alt+C"
        )
        self.paste_btn = self.icon_button(
            "paste", self.paste_style, t("Paste style") + "   Ctrl+Alt+V"
        )
        self.paste_btn.setEnabled(self.copied is not None)
        self.detach_btn = self.icon_button("link", self.unlink, t("Use track style"))
        self.scope.view().setMinimumWidth(180)
        rv.addLayout(
            row(
                label(t("Style"), "heading"),
                self.scope,
                self.copy_btn,
                self.paste_btn,
                self.detach_btn,
            )
        )
        self.tabs = QTabWidget()
        self.tabs.setObjectName("inspector")
        self.tabs.tabBar().setExpanding(True)
        self.tabs.tabBar().setElideMode(Qt.ElideRight)
        self.tabs.tabBar().setUsesScrollButtons(False)
        rv.addWidget(self.tabs, 1)
        for title, groups in [
            (
                "Type",
                [
                    ("Font", "font size weight spacing align direction"),
                    ("Lines", "words chars"),
                    ("Position", "x y margin scale rotation"),
                ],
            ),
            (
                "Color",
                [
                    (
                        "Text",
                        "color active outline_color outline shadow glow blur opacity",
                    ),
                    ("Box", "background background_opacity padding radius"),
                    ("MP4", "canvas"),
                ],
            ),
            (
                "Motion",
                [
                    (
                        "Motion",
                        "effect ease duration exit delay stagger speed intensity",
                    ),
                    ("Position", "travel_x travel_y spin"),
                    ("Emphasis", "emphasis"),
                ],
            ),
            (
                "3D",
                [
                    ("Position", "z tilt_x tilt_y"),
                    ("Depth", "depth bevel material side_color"),
                    ("Motion", "travel_z swing_x swing_y orbit sheen"),
                ],
            ),
        ]:
            page, pv = panel(margin=6)
            if title == "3D":
                pv.addLayout(
                    row(
                        button(
                            t("Presets") + "  \u200e3D",
                            lambda: self.gallery(True),
                            "browse",
                        ),
                        button(t("Reset"), self.reset_3d, "quiet"),
                    )
                )
            idx = self.tabs.addTab(scroll(page), t(title))
            self.tabs.setTabToolTip(idx, t(title))
            for heading, keys in groups:
                pv.addSpacing(3)
                pv.addWidget(label(t(heading), "heading"))
                form = QFormLayout()
                form.setHorizontalSpacing(6)
                form.setVerticalSpacing(6)
                pv.addLayout(form)
                for key in keys.split():
                    self.field(form, key)
                if heading == "Lines":
                    pv.addWidget(button(t("Segment"), self.split))
            pv.addStretch()
        self.format = combo(
            [
                *FORMAT_NAMES[:-1],
                "MP4 · " + t("Media") + " + CC",
                "MP4 · " + t("Media only"),
                "TXT · " + t("Text"),
                "JSON · " + t("Word timing"),
                "SRT · " + t("Words"),
            ]
        )
        self.format.setMinimumWidth(139)
        self.format.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.format.setToolTip(
            "MOV   ·   ProRes 4444 + Alpha\nPNG   ·   RGBA\nMP4   ·   H.264\nSRT / ASS / WebVTT   ·   UTF-8\nMP4   ·   "
            + t("Media")
            + " + "
            + t("Captions")
            + "\nMP4   ·   "
            + t("Media only")
        )
        self.format.view().setMinimumWidth(255)
        self.format.setToolTip(
            self.format.toolTip() + "\nTXT / JSON / SRT    ·    " + t("Word timing")
        )
        self.format.setLayoutDirection(Qt.LeftToRight)
        self.format.activated.connect(self.view_change)
        self.loop.clicked.connect(self.view_change)
        self.guides.activated.connect(self.view_change)
        self.export_button = button(
            t("Export"), self.export_dialog, "primary", t("Export") + "   Ctrl+E"
        )
        self.export_button.setIcon(icon("export", "#09241d"))
        rv.addLayout(row(self.format, self.export_button))

        bottom, foot = panel("editbar", 8)
        foot.setContentsMargins(12, 8, 12, 8)
        foot.setSpacing(2)
        self.timeline = Timeline(t)
        self.timeline.thumbs = self.thumbs
        self.timeline.scrub.connect(self.ruler_seek)
        self.timeline.scrubFinished.connect(lambda: self.follow(navigate=True))
        self.timeline.chooseSet.connect(self.choose_set)
        self.timeline.cut.connect(self.blade_cut)
        self.timeline.groupEdited.connect(self.commit_group)
        self.timeline.duplicateAt.connect(self.duplicate_at)
        self.timeline.trimming.connect(self.stop)
        self.timeline.arrange.connect(self.clip_dialog)
        self.timeline.edited.connect(self.edit_timing)
        self.timeline.clipsEdited.connect(self.edit_clips)
        self.timeline.command.connect(self.timeline_action)
        self.timeline.pick.connect(self.pick_timeline)
        self.timeline.placed.connect(lambda files, ms: self.attach_files(files, at=ms))
        self.timeline.lookDrop.connect(self.drop_look)
        self.timeline.setToolTip(t("Ruler hint") + "\n" + t("Box hint"))
        self.timeline.zoomRequest.connect(self.zoom)
        self.timeline.viewChanged.connect(self.scroll_sync)
        self.timeline.setAccessibleName(t("Timeline"))
        self.scrollbar = QScrollBar(Qt.Horizontal)
        self.scrollbar.setLayoutDirection(Qt.LeftToRight)
        self.scrollbar.setRange(0, 100000)
        self.scrollbar.valueChanged.connect(self.pan)
        self.scrollbar.hide()
        self.clock = label("", "clock")
        self.total = label("", "muted")
        self.clock.setLayoutDirection(Qt.LeftToRight)
        self.total.setLayoutDirection(Qt.LeftToRight)
        self.status = label(t("Ready"), "muted")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status.setMinimumWidth(0)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(80)
        self.progress.hide()
        self.cancel = button(t("Cancel"), self.cancel_job, "quiet")
        self.cancel.hide()
        self.open_folder_btn = button("↗", self.open_export, "quiet", t("Open folder"))
        self.open_folder_btn.setVisible(self.folder is not None)
        self.zoom_label = button(
            "1×", self.toggle_fit, "quiet", t("Fit") + "   Shift+Z   ·   Ctrl+0"
        )
        self.review_btn = button(
            t("Review"), self.review, "quiet", t("Review") + "   F8"
        )
        self.translate_btn = button(
            t("Translate"),
            self.translate_dialog,
            "translate",
            t("Translate") + "   Ctrl+L",
        )
        self.sync_btn = button(
            "✦  " + t("Auto sync"),
            self.auto_sync,
            "browse",
            t("Auto sync") + "   Ctrl+Shift+W",
        )
        self.sync_btn.setMinimumWidth(81)
        self.sync_btn.setMaximumWidth(176)
        self.word_btn = button(
            t("Words"),
            self.toggle_words,
            "toggle",
            t("Word timing") + "   Ctrl+Shift+T",
        )
        self.mode_buttons = {}
        for key, mark, label_key in (
            ("A", "pointer", "Selection"),
            ("T", "trim", "Trim"),
            ("B", "blade", "Blade"),
        ):
            btn = self.icon_button(
                mark,
                lambda checked=False, k=key: self.timeline.set_mode(k),
                t(label_key) + "   " + key,
            )
            btn.setAccessibleName(t(label_key) + "   " + key)
            btn.setCheckable(True)
            self.mode_buttons[key] = btn
        self.snap_btn = self.icon_button(
            "snap", self.toggle_snap, t("Snap") + "   N   ·   Ctrl"
        )
        self.expand_btn = self.icon_button(
            "waveform", self.toggle_waveform, t("Audio") + "  ·  " + t("Zoom")
        )
        for tool in (self.snap_btn, self.expand_btn, self.word_btn):
            tool.setCheckable(True)

        def action(name, key, tip=""):
            return self.icon_button(
                name, lambda: self.timeline_action(key), t(key) + "  " + tip
            )

        self.delete_btn = action("trash", "Delete", "Del")
        self.total.setMinimumWidth(0)
        self.total.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.total.setMaximumWidth(106)
        self.word_btn.setMaximumWidth(100)
        self.review_btn.setMaximumWidth(136)
        self.translate_btn.setMaximumWidth(120)
        self.zoom_label.setFixedWidth(51)
        tools = row(
            self.clock,
            self.total,
            *self.mode_buttons.values(),
            self.snap_btn,
            action("plus", "Add at playhead", "Ins"),
            action("scissors", "Split", "Ctrl+B   ·   Ctrl+K"),
            action("merge", "Merge", "Ctrl+J"),
            self.delete_btn,
            self.word_btn,
            self.expand_btn,
            self.status,
            self.open_folder_btn,
            self.progress,
            self.cancel,
            self.sync_btn,
            self.review_btn,
            self.translate_btn,
            self.icon_button("focus", self.zoom_cue, t("Focus cue") + "   Ctrl+2"),
            self.icon_button(
                "minus", lambda: self.zoom(self.timeline.zoom // 2), t("Zoom") + " −"
            ),
            self.zoom_label,
            self.icon_button(
                "plus", lambda: self.zoom(self.timeline.zoom * 2), t("Zoom") + " +"
            ),
        )
        tools.setSpacing(4)
        tools.setStretchFactor(self.total, 1)
        tools.setStretchFactor(self.status, 1)
        foot.addLayout(tools)
        lanes = QHBoxLayout()
        lanes.setDirection(QBoxLayout.LeftToRight)
        lanes.setSpacing(1)
        self.side = QWidget()
        self.side.setFixedWidth(38)
        self.side.setObjectName("gutter")
        self.lane_ids = {}
        for k, text, hint in [
            ("cue", "CC", "Captions"),
            ("word", "W", "Words"),
            ("video", "V1", "Media"),
            ("audio", "A1", "Audio"),
        ]:
            lab = label(text, "lane_" + k)
            lab.setParent(self.side)
            lab.setAlignment(Qt.AlignCenter)
            lab.setToolTip(t(hint))
            self.lane_ids[k] = lab
        lanes.addWidget(self.side)
        lanes.addWidget(self.timeline, 1)
        foot.addLayout(lanes)
        self.timeline.changed.connect(self.tool_state)
        self.adapt_width()
        self.tool_state()
        foot.addWidget(self.scrollbar)
        layout.addWidget(bottom)
        self.panes = (bar, area, right, bottom)
        if self.focus_mode:
            for pane in self.panes:
                pane.hide()
        self.drop_hint = label(
            t("Import")
            + "   ·   SRT / VTT / JSON / .motiontype\nMP4 / MOV / WAV / MP3 / JPG / PNG",
            "drop",
        )
        self.drop_hint.setParent(self.monitor)
        self.drop_hint.setAlignment(Qt.AlignCenter)
        self.drop_hint.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "lane_ids"):
            self.adapt_width()

    def adapt_width(self):
        small = self.width() < 1220
        narrow = self.width() < 1120
        self.total.setVisible(not small)
        for btn in self.mode_buttons.values():
            btn.setFixedWidth(26 if narrow else 31)
        self.review_btn.setMinimumWidth(53 if small else 94)
        self.translate_btn.setText("A ⇄ 文" if small else self.trx("Translate"))
        self.presets_btn.setText(
            "" if small else self.trx("Presets") + "   " + str(len(self.presets))
        )
        self.presets_btn.setFixedWidth(
            38 if small else min(190, self.presets_btn.sizeHint().width() + 6)
        )
        self.library_tabs.setFixedWidth(
            255 if narrow else 279 if small else 304 if self.width() < 1670 else 343
        )
        self.inspector.setFixedWidth(
            248 if narrow else 265 if small else 285 if self.width() < 1670 else 326
        )
        self.languages.setFixedWidth(108 if small else 136)
        self.caption_export.setText(
            "" if narrow else ("CC   ⌄" if small else self.trx("Captions only") + "  ⌄")
        )
        self.caption_export.setAccessibleName(self.trx("Captions only"))
        self.caption_export.setMaximumWidth(38 if narrow else 188)
        self.library_tabs.tabBar().setIconSize(QSize(0, 0) if narrow else QSize(15, 15))
        if hasattr(self, "issues"):
            self.review_timer.start(100)
        self.tool_state()

    def trim_edge(self, i, left, ms, roll):
        self.apply_edits(trim(self.cues, i, left, ms, roll), "Duration", i)

    def full_preview(self):
        if self.job:
            return
        self.finish_audition()
        if not self.focus_mode:
            self.was_maximized = self.isMaximized()
        self.focus_mode = not self.focus_mode
        for pane in self.panes:
            pane.setVisible(not self.focus_mode)
        if self.focus_mode:
            self.showFullScreen()
            self.full_btn.setFocus()
        elif self.was_maximized:
            self.showMaximized()
        else:
            self.showNormal()

    def keyPressEvent(self, event):
        if self.focus_mode and event.key() == Qt.Key_Escape:
            self.full_preview()
            event.accept()
        else:
            super().keyPressEvent(event)

    def save_frame(self):
        from PySide6.QtCore import QSaveFile

        self.stop()
        self.finish_audition()
        path = self.pick_path(self.trx("Save frame"), "png")
        if not path:
            return
        output = QSaveFile(str(path))
        if not output.open(QSaveFile.WriteOnly):
            return self.error(output.errorString())
        if not self.monitor.image.save(output, "PNG"):
            output.cancelWriting()
            return self.error(self.trx("Error") + "  ·  PNG")
        if not output.commit():
            return self.error(output.errorString())
        self.folder = path.parent
        self.open_folder_btn.show()
        self.note(self.trx("Saved") + "  " + path.name)

    def backdrop(self, checked=False, *, file=None):
        if self.plate is None and not file:
            file, _ = QFileDialog.getOpenFileName(
                self, self.trx("Preview"), "", "PNG / JPG (*.png *.jpeg *.jpg)"
            )
            self.photo_btn.setChecked(False)
            if not file:
                return
        if file:
            reader = QImageReader(str(file))
            reader.setAutoTransform(True)
            if reader.size().width() * reader.size().height() > 40_000_000:
                return self.error("PNG / JPG   ≤  40 MP")
            reader.setScaledSize(
                reader.size().scaled(2160, 2160, Qt.KeepAspectRatio)
                if max(reader.size().width(), reader.size().height()) > 2160
                else reader.size()
            )
            image = reader.read()
            if image.isNull():
                return self.error(reader.errorString())
            self.plate = image
        else:
            self.plate = None
        if self.plate is not None and self.media.video:
            self.detach_media()
        self.photo_btn.setChecked(self.plate is not None)
        self.alpha.setEnabled(self.plate is None)
        self.scenery.setEnabled(self.plate is None)
        self.monitor.plate = self.plate
        self.monitor.update()
        self.note(self.trx("Preview") + "  ·  JPG / PNG")

    def word_timing(self):
        from .rhythm import Rhythm

        self.finish_audition()
        self.stop()
        self.flush_field()
        words = self.cues[self.index].words()
        if not words or any(w.end <= w.start for w in words):
            self.note(self.trx("Word timing") + "  ·  " + self.trx("Duration") + "  ?")
            return
        dialog = Rhythm(self)
        dialog.exec()
        dialog.deleteLater()

    def jump_word(self, ms):
        self.stop()
        self.seek(round(ms * self.fps / 1000))

    def toggle_word(self, word):
        words = self.style_data["emphasis"].split()
        if word.casefold() in [w.casefold() for w in words]:
            words = [w for w in words if w.casefold() != word.casefold()]
        else:
            words.append(word)
        value = " ".join(words)
        if len(value) <= 256:
            self.set_value("emphasis", value)
            self.controls["emphasis"].setText(value)

    def pick(self, key):
        c = QColorDialog.getColor(QColor(self.style_data[key]), self)
        if c.isValid():
            self.set_value(key, c.name())
            self.swatch(key)

    def swatch(self, k):
        value = self.style_data[k]
        w = self.controls[k]
        w.setText(value.upper())
        ink = "#10131c" if QColor(value).lightness() > 135 else "#ffffff"
        w.setStyleSheet(f"background:{value};color:{ink}")

    def note(self, msg):
        self.status.setText("     " + msg)
        self.status.setToolTip(msg)

    def error(self, exc):
        QMessageBox.warning(self, APP_NAME, str(exc))

    def pick_path(self, name, ext):
        path, _ = QFileDialog.getSaveFileName(
            self, name, self.display_name() + "." + ext, f"{ext.upper()} (*.{ext})"
        )
        if not path:
            return None
        if not path.lower().endswith("." + ext):
            path += "." + ext
            if (
                Path(path).exists()
                and QMessageBox.question(self, "Replace file?", path) != QMessageBox.Yes
            ):
                return None
        return Path(path)

    def change_language(self, i):
        if self.loading or self.trx.index == i:
            return
        self.finish_audition()
        self.stop()
        self.flush_field()
        state = self.snapshot()
        selection = self.remember_pick()
        tab = self.tabs.currentIndex()
        self.trx = Locale(list(LANGS)[i])
        if self.library:
            self.library.language = self.trx.code
            try:
                self.library.preferences()
            except OSError as e:
                self.error(e)
        self.loading = True
        page = self.library_tabs.currentIndex()
        self.pool.shutdown()
        old = self.takeCentralWidget()
        old.hide()
        old.deleteLater()
        self.build()
        self.media_ui()
        self.restore(state)
        self.restore_pick(selection)
        self.tabs.setCurrentIndex(tab)
        self.library_tabs.setCurrentIndex(page)
        self.adapt_width()
        self.update_history()
        if self.job:
            self.caption_export.setEnabled(False)
            self.export_button.setEnabled(False)
            self.full_btn.setEnabled(False)
            self.progress.show()
            self.cancel.show()
            self.review_btn.hide()
            self.translate_btn.hide()
            self.sync_btn.hide()

    def field(self, form, k):
        titles = {
            "effect": "Style",
            "depth": "Depth",
            "z": "Z",
            "travel_z": "Z",
            "tilt_x": "X  ↻",
            "tilt_y": "Y  ↻",
            "swing_x": "X  ↻",
            "swing_y": "Y  ↻",
            "orbit": "Orbit",
            "sheen": "Shine",
            "side_color": "Sides",
            "bevel": "Bevel",
            "material": "Material",
            "size": "Size",
            "spacing": "Spacing",
            "words": "Words",
            "chars": "Characters",
            "font": "Font",
            "align": "Align",
            "margin": "Margin",
            "x": "X",
            "y": "Y",
            "rotation": "Angle",
            "active": "Accent",
            "outline_color": "Stroke",
            "background_opacity": "Opacity",
            "background": "Fill",
            "exit": "Exit",
            "duration": "Entry",
            "stagger": "Stagger",
            "delay": "Delay",
            "speed": "Speed",
            "intensity": "Intensity",
            "emphasis": "Words",
            "spin": "Spin",
            "travel_x": "X",
            "travel_y": "Y",
            "scale": "Scale",
            "opacity": "Opacity",
            "canvas": "Matte",
        }
        if k in styles.RANGES:
            scale = (
                5
                if k
                in (
                    "weight",
                    "x",
                    "z",
                    "travel_z",
                    "duration",
                    "delay",
                    "exit",
                    "travel_x",
                    "travel_y",
                )
                else 0.25
                if k
                in (
                    "words",
                    "bevel",
                    "outline",
                    "shadow",
                    "glow",
                    "blur",
                    "margin",
                    "orbit",
                )
                else 1
            )
            w = ScrubSpin(self.trx, scale)
            w.started.connect(self.begin_number)
            w.ended.connect(self.end_number)
            w.setButtonSymbols(QSpinBox.PlusMinus)
            w.setRange(*styles.RANGES[k][:2])
            if k == "weight":
                w.setSingleStep(100)
            w.setKeyboardTracking(False)
            if k in (
                "spacing",
                "margin",
                "y",
                "scale",
                "opacity",
                "background_opacity",
                "speed",
                "intensity",
                "sheen",
            ):
                w.setSuffix(" %")
            elif k in ("duration", "exit", "stagger", "delay"):
                w.setSuffix(" ms")
            elif k in (
                "rotation",
                "spin",
                "tilt_x",
                "tilt_y",
                "swing_x",
                "swing_y",
                "orbit",
            ):
                w.setSuffix("°")
            elif k not in ("weight", "chars", "words"):
                w.setSuffix(" px")
            w.valueChanged.connect(lambda val: self.set_value(k, val))
        elif k in styles.CHOICES or k == "font":
            w = combo([])
            for name in QFontDatabase.families() if k == "font" else styles.CHOICES[k]:
                caption = (
                    self.trx("Follow dot" if name == "track" else name.title())
                    if k == "effect"
                    else self.trx(name)
                )
                w.addItem(name if k == "font" else caption, name)
            w.view().setMinimumWidth(209)
            w.currentIndexChanged.connect(lambda _: self.set_value(k, w.currentData()))
        elif k in styles.COLORS:
            w = button("", lambda: self.pick(k))
        else:
            w = QLineEdit()
            w.setMaxLength(256)
            w.textEdited.connect(lambda val: self.set_value(k, val))
        w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.controls[k] = w
        text = self.trx(titles.get(k, k.title()))
        caption = label(text)
        caption.setBuddy(w)
        w.setAccessibleName(text)
        form.addRow(caption, w)

    @property
    def style_data(self):
        return (
            self.cues[self.index].look if self.scope.currentIndex() else None
        ) or self.global_style

    def scope_change(self):
        if self.loading:
            return
        scope = self.scope.currentIndex()
        if scope == ALL:
            self.select_all_captions()
        elif scope in (TRACK, SINGLE):
            self.pick_set({self.index}, self.index, seek=False, scope=scope)
        else:
            self.sync_style()
        self.note(self.scope.currentText())

    def sync_style(self):
        self.loading = True
        style = self.style_data
        for k, w in self.controls.items():
            v = style[k]
            if k in styles.RANGES:
                w.setValue(v)
            elif k in styles.COLORS:
                self.swatch(k)
            elif k == "emphasis":
                w.setText(v)
            else:
                if k == "font" and w.findData(v) < 0:
                    w.addItem(v, v)
                    self.note(self.trx("Font") + "  ·  " + v + " ?")
                w.setCurrentIndex(w.findData(v))
        self.effects.setCurrentRow(
            next(
                (i for i, p in enumerate(self.presets) if p["name"] == style["name"]),
                next(
                    (
                        i
                        for i, p in enumerate(self.presets)
                        if p["effect"] == style["effect"]
                    ),
                    0,
                ),
            )
        )
        self.detach_btn.setEnabled(
            any(self.cues[i].look is not None for i in self.style_targets())
        )
        self.controls["canvas"].setEnabled(self.scope.currentIndex() in (TRACK, ALL))
        self.loading = False

    def set_value(self, k, v):
        if self.loading or not self.picked:
            return
        changed = v != self.style_data[k]
        if not changed and self.scope.currentIndex() in (GROUP, ALL):
            changed = any(
                (self.cues[i].look or self.global_style)[k] != v
                for i in self.style_targets()
            )
        if changed:
            if self.number_edit is None or self.group != ("scrub", k):
                group = (
                    ("scrub", k)
                    if self.number_edit is not None
                    else ("style", self.index, k, self.scope.currentIndex())
                )
                self.remember("Style", group)
            self.set_style(self.style_data | {k: v}, fields=(k,))

    def copy_style(self):
        self.copied = (self.cues[self.index].look or self.global_style).copy()
        self.paste_btn.setEnabled(True)
        self.note("✓  " + self.trx("Copy style"))

    def paste_style(self):
        if self.copied is None or not self.picked:
            return
        self.remember("Paste style")
        if self.scope.currentIndex() == TRACK:
            self.scope.setCurrentIndex(SINGLE)
        self.set_style(self.copied)
        self.sync_style()

    def unlink(self):
        if not self.picked:
            return
        ids = self.style_targets()
        if any(self.cues[i].look for i in ids):
            self.remember("Use track style")
            self.apply_rows({i: None for i in ids})
            if len(self.picked) == 1:
                self.scope.setCurrentIndex(SINGLE)
            self.sync_style()

    def begin_drag(self):
        self.stop()
        self.finish_audition()
        c = self.cues[self.index]
        if not self.picked or (
            not self.inspecting and not c.start <= self.timeline.ms < c.end
        ):
            return
        if c.look and self.scope.currentIndex() == TRACK:
            self.scope.setCurrentIndex(SINGLE)
        self.drag_origin = (self.style_data.copy(), False)

    def move_text(self, x, y):
        if not self.drag_origin:
            return
        origin, changed = self.drag_origin
        x = max(-1000, min(1000, origin["x"] + x))
        y = max(0, min(100, origin["y"] + y))
        if (x, y) == (self.style_data["x"], self.style_data["y"]):
            return
        if not changed:
            self.remember("Position")
            self.drag_origin = (origin, True)
        self.set_style(origin | {"x": x, "y": y}, fields=("x", "y"))
        for k, v in [("x", x), ("y", y)]:
            with QSignalBlocker(self.controls[k]):
                self.controls[k].setValue(v)

    def end_drag(self):
        if self.drag_origin and self.drag_origin[1]:
            self.mark_changed()
        self.drag_origin = None

    def gallery(self, space=False):
        from .gallery import Gallery

        self.finish_audition()
        self.stop()
        panel = Gallery(self)
        if space:
            panel.group.setCurrentIndex(panel.group.findData("3D"))
        panel.exec()
        panel.deleteLater()

    def favorite_here(self, pos):
        item = self.effects.itemAt(pos)
        if item:
            self.favorite(self.effects.row(item))

    def favorite(self, i):
        self.favorites.symmetric_difference_update({self.presets[i]["name"]})
        name = self.presets[i]["name"]
        self.effects.item(i).setText(
            ("★  " if name in self.favorites else "  ") + self.trx(name)
        )
        self.browser.filter()
        if self.library:
            try:
                self.library.preferences()
            except OSError as e:
                self.error(e)

    def reset_3d(self):
        result = self.style_data | {k: styles.DEFAULT[k] for k in styles.SPACE}
        if result != self.style_data or (
            len(self.picked) > 1
            and any(
                any(
                    (self.cues[i].look or self.global_style)[k] != styles.DEFAULT[k]
                    for k in styles.SPACE
                )
                for i in self.picked
            )
        ):
            self.remember("3D")
            self.set_style(result, fields=styles.SPACE)
            self.sync_style()

    def reset_style(self):
        if self.effects.currentRow() >= 0:
            self.apply_preset(self.presets[self.effects.currentRow()])

    def apply_preset(self, style, scope=None, keep=False):
        self.finish_audition()
        if scope is not None:
            self.scope.setCurrentIndex(scope)
        target = self.scope.currentIndex()
        if not self.picked:
            self.note(self.trx("Pick captions"))
            return
        change = self.style_data != style
        if target == SINGLE:
            change = change or not self.cues[self.index].look
        elif target == GROUP:
            change = any(self.cues[i].look != style for i in self.picked)
        elif target == ALL:
            change = style != self.global_style or any(
                c.look is not None for c in self.cues
            )
        if change:
            self.remember("Presets")
            self.set_style(style, keep=keep)
        self.sync_style()
        if target == SINGLE:
            if not change:
                self.preview_selection()
            self.note(f"CC {self.index + 1}    ·    {style['name']}")
        elif target in (GROUP, ALL):
            self.note(
                f"✓   {len(self.picked)}   ·   " + style["name"] + "   ·   Ctrl+Z"
            )
        if style["collection"] == "3D":
            self.tabs.setCurrentIndex(3)

    def try_style(self, item):
        if not self.picked or self.timer.isActive() or self.effects.moving:
            return
        i = self.effects.row(item)
        self.audition_start = perf_counter()
        self.audition_renderer = Renderer(
            [replace(self.cues[self.index], look=None)],
            self.presets[i],
            self.resolution,
        )
        self.note(self.trx("Preview") + "  ·  " + self.trx(self.presets[i]["name"]))
        self.audition.start()

    def show_audition(self):
        c = self.audition_renderer.cues[0]
        ms = c.start + (perf_counter() - self.audition_start) * 1000 % (c.end - c.start)
        self.monitor.caption_hint = f"{self.trx('Preview')}  ·  CC {self.index + 1}  ·  {self.audition_renderer.base['name']}"
        self.monitor.image = self.audition_renderer.frame(ms, draft=True)
        self.monitor.update()
        self.strip.ms = ms
        self.strip.update()

    def finish_audition(self):
        if self.audition.isActive():
            self.audition.stop()
            self.note(self.trx("Ready"))
            self.render_caption()

    def new_cut(self):
        if not self.switch_project():
            return
        self.title = "Untitled"
        if self.media_export():
            self.format.setCurrentIndex(0)
        self.timeline.zoom = 1
        self.global_style = self.presets[4].copy()
        self.cues = [Cue(0, 3000, "")]
        self.pristine = True
        self.refresh(0)
        self.edit.setFocus()

    def switch_project(self):
        self.finish_audition()
        self.stop()
        if self.library:
            if not self.commit():
                return False
            self.library.assign()
        self.timeline.fit_view = None
        self.timeline.set_mode("A")
        self.restore_assets(())
        self.detach_media(False)
        self.library_tabs.setCurrentIndex(0)
        self.plate = None
        self.photo_btn.setChecked(False)
        self.monitor.plate = None
        self.alpha.setEnabled(True)
        self.scenery.setEnabled(True)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.group = None
        self.update_history()
        self.mark_changed()
        return True

    def save_style(self):
        path = self.pick_path(self.trx("Save style"), "json")
        if path:
            try:
                styles.save(path, self.style_data | {"name": path.stem})
                self.note(self.trx("Saved") + "  " + path.name)
            except (ValueError, OSError) as exc:
                self.error(exc)

    def open_style(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.trx("Load style"), "", "JSON (*.json)"
        )
        if path:
            self.load_path(path, style_only=True)

    def open_file(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            self.trx("Import"),
            "",
            f"{APP_NAME} (*.srt *.vtt *.json *.motiontype *.png *.jpg *.jpeg *.mov *.mp4 *.mkv *.webm *.wav *.mp3 *.m4a *.flac)",
        )
        if paths:
            files = self.drop_paths([QUrl.fromLocalFile(p) for p in paths])
            if files:
                self.import_files(files)
            else:
                self.note(
                    self.trx("Import") + "   ·   1 × SRT / VTT / JSON / .motiontype"
                )

    def load_path(self, path, style_only=False):
        path = Path(path)
        self.finish_audition()
        self.stop()
        try:
            if path.suffix.lower() == EXT and not style_only:
                from .project import Library

                if self.library and path == self.library.path and not self.commit():
                    return
                state, digest = Library.open(path)
                if not self.switch_project():
                    return
                if self.library:
                    self.library.assign(path, digest)
                self.restore(state)
                self.restore_reference(state.frame)
                if self.library:
                    self.library.record(state.title)
                    self.library.checkpoint(state)
                    self.recent_menu()
                self.dirty = False
                self.saved_state("Saved")
                return True
            if path.suffix.lower() in MEDIA + STILLS and not style_only:
                self.attach_media(path)
                return True
            data = path.read_text(encoding="utf-8-sig")
            if path.suffix.lower() == ".json":
                obj = json.loads(data)
                if style_only or isinstance(obj, dict) and "effect" in obj:
                    s = styles.checked(obj)
                    self.remember("Load style")
                    self.set_style(s)
                    self.sync_style()
                    return True
                cues = segment(
                    parse_words(data),
                    self.global_style["words"],
                    self.global_style["chars"],
                )
            elif path.suffix.lower() == ".vtt":
                cues = parse_vtt(data)
            elif path.suffix.lower() == ".srt":
                cues = parse_srt(data)
            else:
                raise ValueError("SRT / WebVTT / JSON / .motiontype")
            self.remember("Import")
            self.cues = cues
            self.refresh(0)
            self.note(self.trx("Import") + "  ·  " + path.name)
            return True
        except (OSError, TypeError, ValueError, RecursionError) as exc:
            self.error(exc)

    @staticmethod
    def drop_paths(urls):
        if not urls or not all(u.isLocalFile() for u in urls):
            return ()
        files = [Path(u.toLocalFile()) for u in urls]
        docs = [p for p in files if p.suffix.lower() in (".json", ".srt", ".vtt", EXT)]
        clips = [p for p in files if p.suffix.lower() in MEDIA + STILLS]
        if (
            len(docs) <= 1
            and len(set(clips)) == len(clips)
            and len(docs + clips) == len(files)
        ):
            return tuple(docs + clips)
        return ()

    def dragEnterEvent(self, event):
        if self.drop_paths(event.mimeData().urls()):
            self.drop_hint.setGeometry(self.monitor.rect())
            self.drop_hint.show()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.drop_hint.hide()

    def dropEvent(self, event):
        self.drop_hint.hide()
        files = self.drop_paths(event.mimeData().urls())
        if files:
            event.acceptProposedAction()
            self.import_files(files)

    def import_files(self, files):
        if files[0].suffix.lower() not in MEDIA + STILLS:
            if not self.load_path(files[0]):
                return
            files = files[1:]
        if files:
            self.attach_files(files)

    def sample_language(self, i):
        if not i:
            return
        language = list(self.samples)[i - 1]
        self.remember("Examples")
        self.cues = [
            Cue(n * 3000, (n + 1) * 3000, line)
            for n, line in enumerate(self.samples[language])
        ]
        self.refresh(0)
        self.note(
            list(LANGS.values())[i - 1] + "  ·  " + self.trx("Undo") + "   Ctrl+Z"
        )

    def split(self):
        try:
            result = segment(
                self.cues, self.global_style["words"], self.global_style["chars"]
            )
            if result == self.cues:
                return
            self.remember("Segment")
            self.cues = result
            self.refresh(0)
        except ValueError as exc:
            self.error(exc)

    def split_at(self):
        i = self.index
        try:
            pair = divide(self.cues[i], self.timeline.ms)
        except ValueError as exc:
            return self.error(exc)
        self.remember("Split")
        self.cues[i : i + 1] = pair
        self.refresh(i + 1, frame=self.frame)

    def join_next(self):
        i = self.index
        if i + 1 >= len(self.cues):
            self.note(self.trx("Merge") + "  ·  " + self.trx("Next") + " ?")
            return
        self.remember("Merge")
        self.cues[i : i + 2] = [merge(*self.cues[i : i + 2])]
        self.refresh(i, frame=self.frame)

    def duplicate(self):
        i = self.index
        cue = self.cues[i]
        length = cue.end - cue.start
        try:
            following = shift(self.cues[i:], length)
        except ValueError as exc:
            return self.error(exc)
        self.remember("Duplicate")
        self.cues[i + 1 :] = following
        self.refresh(i + 1, frame=self.frame)

    def add_template(self, i):
        if i:
            name = list(styles.TEMPLATES)[i - 1]
            self.template.setCurrentIndex(0)
            text, preset, settings = styles.TEMPLATES[name]
            self.append(text, self.presets[preset] | settings)

    def add_cue(self):
        if self.clips:
            self.timeline_action("Add at playhead")
        else:
            self.append(self.trx("Text"))

    def append(self, text, style=None):
        start = self.cues[-1].end
        if start + 3000 > 359999999:
            return self.error("99:59:59,999")
        replace_sample = self.pristine or (
            len(self.cues) == 1 and not self.cues[0].text.strip()
        )
        self.remember("Add")
        if style and replace_sample:
            self.cues = [Cue(0, 3000, text, look=style.copy())]
        else:
            self.cues.append(Cue(start, start + 3000, text, look=style))
        self.refresh(len(self.cues) - 1)
        self.edit.setFocus()
        self.edit.selectAll()

    def remove_cue(self):
        if not self.picked:
            return
        self.remember("Delete")
        pos = min(self.picked)
        self.cues = [c for i, c in enumerate(self.cues) if i not in self.picked]
        if not self.cues:
            self.cues = [Cue(0, 3000, "")]
        self.refresh(min(pos, len(self.cues) - 1), frame=self.frame)

    def caption(self, i):
        c = self.cues[i]
        return (
            "\u200e"
            + ("◆ " if c.look else "")
            + stamp(c.start)
            + "   "
            + (
                c.text.replace("\n", "  ")
                if c.text.strip()
                else "⚠  " + self.trx("Empty")
            )
        )

    def show_empty(self):
        self.stop()
        self.library_tabs.setCurrentIndex(0)
        for step in range(1, len(self.cues) + 1):
            i = (self.index + step) % len(self.cues)
            if not self.cues[i].text.strip():
                self.select(i)
                self.edit.setFocus()
                self.edit.selectAll()
                return

    def clear_empty(self):
        clean = [c for c in self.cues if c.text.strip()]
        if not clean or len(clean) == len(self.cues):
            return
        i = sum(bool(c.text.strip()) for c in self.cues[: self.index])
        self.remember("Remove empty")
        self.cues = clean
        self.refresh(min(len(clean) - 1, i), frame=self.frame)

    def refresh(self, i, frame=None):
        self.finish_audition()
        self.stop()
        with QSignalBlocker(self.list):
            self.list.clear()
            self.list.addItems([self.caption(n) for n in range(len(self.cues))])
            for n in range(len(self.cues)):
                self.mark_item(n)
            self.list.setCurrentRow(i)
            self.list.scrollToItem(self.list.item(i))
        self.timeline.abandon()
        self.timeline.manual = False
        self.timeline.cues = self.cues
        self.timeline.word_key = None
        self.timeline.clip_id = None
        self.timeline.adjust_lanes()
        self.renderer = Renderer(self.cues, self.global_style, self.resolution)
        self.show_cue(i)
        self.update_title()
        self.timeline.fps = self.fps
        self.seek(self.cue_frame(i) if frame is None else frame)
        self.scroll_sync()
        self.review_timer.start(250)
        self.timeline.set_view(self.timeline.offset)

    def cue_frame(self, i):
        c = self.cues[i]
        return max(
            frame_count(c.start, self.fps),
            (c.start + min(1000, (c.end - c.start) // 2)) * self.fps // 1000,
        )

    def select(self, i):
        if self.loading or i < 0:
            return
        self.finish_audition()
        self.stop()
        self.timeline.clip_id = self.timeline.word_key = None
        self.show_cue(i)
        self.seek(self.cue_frame(i), reveal=True)

    def show_cue(self, i, scope=None):
        self.group = None
        self.loading = True
        self.index = i
        if scope is None:
            self.picked = frozenset({i})
            self.pick_anchor = i
            scope = SINGLE
        if self.timeline.word_key and self.timeline.word_key[0] != i:
            self.timeline.word_key = None
        self.sync_pick(scope)
        self.tool_state()
        c = self.cues[i]
        self.start.setText(stamp(c.start))
        self.start.setCursorPosition(0)
        self.duration.setValue(c.end - c.start)
        self.duration.setToolTip(stamp(c.end) + "\n" + self.trx("Drag number"))
        self.edit.setPlainText(c.text)
        self.update_metrics(c)
        self.sync_style()

    def update_metrics(self, c):
        self.strip.words = c.words()
        self.strip.update()
        self.timing.setText(
            self.trx(("Auto" if c.automatic else "Exact") if c.exact else "Estimated")
            + "  ↗"
        )
        speed = len(" ".join(c.text.split())) * 1000 / (c.end - c.start)
        self.speed_label.setText(f"{speed:.1f} CPS")
        self.speed_label.setStyleSheet(
            "color:#f0ba74" if speed > self.cps else "color:#a1adbd"
        )

    def change_text(self):
        if self.loading:
            return
        self.stop()
        self.finish_audition()
        c = self.cues[self.index]
        self.update_cue(c.edit(c.start, c.end, self.edit.toPlainText()), True)

    def change_time(self):
        if self.loading:
            return
        c = self.cues[self.index]
        try:
            a = parse_stamp(self.start.text())
            b = a + self.duration.value()
            if (a, b) != (c.start, c.end):
                proposed = c.edit(a, b, c.text)
                test = self.cues.copy()
                test[self.index] = proposed
                validate(test, drafts=True)
                self.update_cue(proposed)
                self.show_cue(self.index, self.scope.currentIndex())
        except ValueError as exc:
            self.show_cue(self.index)
            self.error(exc)

    def update_cue(self, c, typing=False):
        if c == self.cues[self.index]:
            return
        self.remember(
            "Text" if typing else "Duration", ("text", self.index) if typing else None
        )
        self.cues[self.index] = c
        self.timeline.word_key = None
        self.update_metrics(c)
        self.mark_item(self.index)
        self.redraw()

    @property
    def fps(self):
        return self.rate_value

    @property
    def resolution(self):
        return list(styles.SIZES.values())[self.ratio_index]

    @property
    def frames(self):
        return frame_count(self.timeline.length, self.fps)

    def monitor_mode(self, landscape):
        (self.alpha if landscape else self.scenery).setChecked(False)
        self.monitor_options()
        self.view_change()

    def monitor_options(self):
        if self.loading:
            return
        self.monitor.guide = GUIDES[self.guides.currentIndex()]
        self.monitor.checker = self.alpha.isChecked()
        self.monitor.landscape = self.scenery.isChecked()
        self.monitor.update()

    def redraw(self):
        self.renderer = Renderer(self.cues, self.global_style, self.resolution)
        self.seek(self.frame, inspect=self.inspecting)
        self.review_timer.start(330)
        self.timeline.set_view(self.timeline.offset)

    def change_format(self):
        if self.loading:
            return
        self.stop()
        self.remember("Project")
        ms = self.timeline.ms
        self.ratio_index = self.ratio.currentIndex()
        self.rate_value = RATES[self.rate.currentIndex()]
        self.timeline.fps = self.fps
        self.frame = round(ms * self.fps / 1000)
        self.restore_clips(self.clips, self.frame)
        self.redraw()

    def view_change(self):
        if not self.loading:
            self.mark_changed()

    def zoom(self, n, anchor=None):
        self.timeline.set_zoom(n, anchor)
        self.view_change()

    def scroll_sync(self):
        tl = self.timeline
        self.zoom_label.setText(f"{tl.zoom}×")
        self.scrollbar.setVisible(tl.zoom > 1)
        with QSignalBlocker(self.scrollbar):
            self.scrollbar.setPageStep(max(1, 100000 // max(1, tl.zoom - 1)))
            if self.cues:
                self.scrollbar.setValue(
                    round(100000 * tl.offset / max(1, tl.length - tl.span))
                )

    def pan(self, n):
        self.timeline.set_view(n * (self.timeline.length - self.timeline.span) / 100000)

    def seek(self, frame, *, reveal=None, inspect=False):
        self.inspecting = inspect
        self.frame = max(0, min(self.frames - 1, int(frame)))
        ms = frame_ms(self.frame, self.fps)
        moved = self.timeline.ms != ms
        self.timeline.ms = ms
        if self.media.player:
            if moved and (not self.timer.isActive() or self.shuttle_rate < 0):
                self.media.seek(ms)
            self.show_video()
        if reveal is None:
            reveal = moved
        if reveal:
            self.timeline.follow()
        else:
            self.timeline.update()
        sec, f = divmod(self.frame, self.fps)
        self.clock.setText(f"{sec // 3600:02}:{sec // 60 % 60:02}:{sec % 60:02}:{f:02}")
        self.total.setText("  /  " + stamp(self.timeline.length))
        self.render_caption()

    def render_caption(self):
        """Preview the selection without moving the clock, media or timeline."""
        ms = self.timeline.ms
        self.monitor.caption_hint = ""
        if self.inspecting and self.picked and not self.timer.isActive():
            cue = self.cues[self.index]
            if not cue.start <= ms < cue.end:
                ms = cue.start + min(1000, (cue.end - cue.start) // 2)
                style = cue.look or self.global_style
                self.monitor.caption_hint = (
                    f"{self.trx('Preview')}  ·  CC {self.index + 1}  ·  {style['name']}"
                )
        n = bisect_right(self.renderer.starts, ms) - 1
        style = (
            self.cues[n].look if n >= 0 and ms < self.cues[n].end else None
        ) or self.global_style
        self.monitor.margin = style["margin"]
        self.monitor.canvas = self.global_style["canvas"]
        self.strip.ms = ms
        self.strip.selected = style["emphasis"].casefold().split()
        self.strip.update()
        self.monitor.image = self.renderer.frame(ms, draft=self.timer.isActive())
        self.monitor.update()

    def preview_selection(self):
        self.inspecting = bool(self.picked) and not self.timer.isActive()
        self.render_caption()

    def scrub(self, fraction):
        self.stop()
        self.seek(round(fraction * self.timeline.length * self.fps / 1000))
        self.follow(navigate=True)

    def follow(self, *, navigate=False):
        if (
            self.timeline.clip_ids
            or self.timeline.word_key
            or (self.timeline.manual and not navigate)
        ):
            return
        i = bisect_right(self.renderer.starts, self.timeline.ms) - 1
        if (
            i >= 0
            and self.timeline.ms < self.cues[i].end
            and len(self.picked) == 1
            and (i != self.index or (navigate and self.scope.currentIndex() != SINGLE))
        ):
            self.show_cue(i)
            self.strip.update()

    def step(self, n):
        self.stop()
        self.seek(self.frame + n)
        self.follow(navigate=True)

    def stop(self):
        active = self.timer.isActive()
        self.timer.stop()
        self.media.pause()
        if self.shuttle_rate != 1 and self.media.player:
            self.media.player.setPlaybackRate(1.0)
        self.shuttle_rate = 1
        if active and self.renderer.cues == tuple(self.cues):
            self.monitor.image = self.renderer.frame(frame_ms(self.frame, self.fps))
            self.monitor.update()
        self.play_btn.setIcon(icon("play", "#0f2824"))
        self.play_btn.setToolTip(self.trx("Play") + "   Ctrl+Enter")

    def shuttle(self, direction):
        speed = self.shuttle_rate if self.timer.isActive() else 0
        rate = direction * (min(4, abs(speed) * 2) if speed * direction > 0 else 1)
        self.stop()
        self.play(rate)

    def play(self, rate=1):
        self.finish_audition()
        if self.proxy:
            self.note(self.trx("Preview") + "   ·   " + str(self.proxy_percent) + "%")
            return
        if self.timer.isActive():
            self.stop()
            return
        self.shuttle_rate = rate or 1
        if self.inspecting:
            self.inspecting = False
            self.render_caption()
        if self.loop.isChecked():
            c = self.cues[self.index]
            self.seek(
                frame_count(c.start, self.fps)
                if self.shuttle_rate > 0
                else frame_count(c.end, self.fps) - 1
            )
        elif self.shuttle_rate > 0 and self.frame >= self.frames - 1:
            self.seek(0)
        elif self.shuttle_rate < 0 and self.frame <= 0:
            self.seek(self.frames - 1)
        self.origin = perf_counter() - self.frame / (self.fps * self.shuttle_rate)
        self.play_btn.setIcon(icon("pause", "#0f2824"))
        self.play_btn.setToolTip(self.trx("Pause") + "   Ctrl+Enter")
        if (
            self.shuttle_rate > 0
            and self.media.player
            and (not self.media.ready or self.timeline.ms < self.media.duration)
        ):
            self.media.player.setPlaybackRate(float(self.shuttle_rate))
            self.media.play(self.timeline.ms)
        if self.shuttle_rate != 1:
            self.note(
                ("◀  " if self.shuttle_rate < 0 else "▶  ")
                + str(abs(self.shuttle_rate))
                + "×"
            )
        self.timer.start(8)

    def tick(self):
        frame = self.playback_frame()
        if self.loop.isChecked():
            cue = self.cues[self.index]
            first, end = (
                frame_count(cue.start, self.fps),
                frame_count(cue.end, self.fps),
            )
            if (self.shuttle_rate > 0 and frame >= end) or (
                self.shuttle_rate < 0 and frame < first
            ):
                frame = first if self.shuttle_rate > 0 else end - 1
                self.origin = perf_counter() - frame / (self.fps * self.shuttle_rate)
                if (
                    self.shuttle_rate > 0
                    and self.media.player
                    and frame_ms(frame, self.fps) < self.media.duration
                ):
                    self.media.play(frame_ms(frame, self.fps))
        if frame != self.frame:
            self.seek(frame)
            self.follow()
        if frame >= self.frames or (self.shuttle_rate < 0 and frame <= 0):
            self.stop()

    def media_export(self):
        return OUTPUTS[self.format.currentIndex()] in ("review", "clean")

    def export_captions(self, kind):
        if self.job or kind not in (
            "srt",
            "words",
            "ass",
            "vtt",
            "txt",
            "json",
            "mov",
            "png",
        ):
            return
        self.format.setCurrentIndex(OUTPUTS.index(kind))
        self.view_change()
        self.export_dialog()

    def export_dialog(self):
        if self.focus_mode:
            self.full_preview()
        self.flush_field()
        if self.job:
            return
        self.finish_audition()
        self.stop()
        try:
            validate(self.cues, drafts=True)
            empty = [i for i, c in enumerate(self.cues) if not c.text.strip()]
            if len(empty) == len(self.cues) and not self.media_export():
                self.show_empty()
                self.note(self.trx("Add") + "  ·  " + self.trx("Text"))
                return
            if empty:
                self.note(self.trx("Skip empty") + f"  ·  {len(empty)}")
        except ValueError as exc:
            return self.error(exc)
        kind = OUTPUTS[self.format.currentIndex()]
        if kind == "png":
            parent = QFileDialog.getExistingDirectory(
                self, self.trx("Export") + "  ·  PNG"
            )
            if not parent:
                return
            path = Path(parent) / f"{APP_NAME} frames"
            n = 1
            while path.exists():
                n += 1
                path = Path(parent) / f"{APP_NAME} frames {n}"
        else:
            path = self.pick_path(
                self.trx("Export")
                if self.media_export() or kind == "mp4"
                else self.trx("Captions only"),
                "mp4" if self.media_export() else "srt" if kind == "words" else kind,
            )
        if path:
            self.start_job(path, kind)

    def start_job(self, path, kind):
        if self.job:
            return
        m = self.media
        if (m.path and Path(path).resolve() == m.path.resolve()) or any(
            c.path and c.path.resolve() == Path(path).resolve()
            for c in (*self.clips, *self.assets)
        ):
            return self.error(self.trx("Save a copy"))
        if kind in ("review", "clean") and (not m.ready or not m.duration):
            return self.error(self.trx("Media") + "  ·  Ctrl+M")
        ref = (
            (m.path, m.video, m.has_audio, m.duration)
            if kind in ("review", "clean")
            else None
        )
        if (
            ref
            and self.clips
            and (kind == "clean" or not (len(self.clips) == 1 and self.clips[0].direct))
        ):
            from .sequence import length

            ref = (
                m.path,
                True,
                m.has_audio,
                length(self.clips),
                self.clips,
                self.global_style["canvas"],
            )
        self.caption_export.setEnabled(False)
        self.export_button.setEnabled(False)
        self.full_btn.setEnabled(False)
        self.export_started = perf_counter()
        self.open_folder_btn.hide()
        self.progress.show()
        self.progress.setValue(0)
        self.cancel.show()
        self.translate_btn.hide()
        self.review_btn.hide()
        self.sync_btn.hide()
        self.job = Job(
            path,
            kind,
            self.cues.copy(),
            self.global_style.copy(),
            self.resolution,
            self.fps,
            reference=ref,
        )
        self.job.progress.connect(self.on_progress)
        self.job.result.connect(self.done)
        self.job.finished.connect(self.cleanup)
        self.note(self.trx("Export") + "   0%")
        self.job.start()

    def on_progress(self, n):
        self.progress.setValue(n)
        left = round((perf_counter() - self.export_started) * (100 - n) / max(n, 1))
        eta = (
            f"   ·   {self.trx('Remaining')} ≈ {left // 60:02}:{left % 60:02}"
            if 1 < n < 100
            else ""
        )
        self.note(f"{self.trx('Export')}  {n}%" + eta)

    def cancel_job(self):
        if self.job:
            self.job.requestInterruption()

    def done(self, state, msg):
        if state == "Saved":
            self.folder = Path(msg).parent
            self.open_folder_btn.show()
        self.note(
            self.trx(state) + "  " + (Path(msg).name if state == "Saved" else msg)
        )
        if state != "Saved":
            self.progress.setValue(0)
        if state == "Error":
            self.error(msg)

    def cleanup(self):
        self.job.deleteLater()
        self.job = None
        self.full_btn.setEnabled(True)
        self.caption_export.setEnabled(True)
        self.export_button.setEnabled(True)
        self.cancel.hide()
        self.progress.hide()
        self.translate_btn.show()
        self.sync_btn.show()
        self.media_ui()
        self.review_btn.show()

    def projects_folder(self):
        if self.library:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.library.drafts)))

    def open_export(self):
        if self.folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))

    def cue_menu(self, pos):
        item = self.list.itemAt(pos)
        if item and self.list.row(item) not in self.picked:
            self.choose_caption(self.list.row(item))
        m = QMenu(self)
        for k, fn in [
            ("Select all", self.select_all_captions),
            ("Select same style", self.select_same),
            ("Style all", self.style_everywhere),
            ("Copy style", self.copy_style),
            ("Paste style", self.paste_style),
            ("Use track style", self.unlink),
            ("Duplicate", self.duplicate),
            ("Split", self.split_at),
            ("Merge", self.join_next),
            ("Delete", self.remove_cue),
        ]:
            m.addAction(self.trx(k)).triggered.connect(lambda _, f=fn: f())
        m.exec(self.list.viewport().mapToGlobal(pos))

    def shortcuts(self):
        from .dialogs import matches_view, sheet

        rows = [
            "Ctrl+Shift+Z     " + self.trx("Redo"),
            "Ctrl+A     " + self.trx("All captions"),
            self.trx("Pick captions"),
            self.trx("Ruler hint"),
            self.trx("Box hint"),
            "Ctrl+C     "
            + self.trx("Copy")
            + "     Ctrl+X     "
            + self.trx("Cut selection"),
            "Ctrl+V     "
            + self.trx("Paste")
            + "     Alt+↔     "
            + self.trx("Duplicate"),
            self.trx("Drag hint"),
            "A  ·  "
            + self.trx("Selection")
            + "     T  ·  "
            + self.trx("Trim")
            + "     B  ·  "
            + self.trx("Blade"),
            "Ctrl+B     " + self.trx("Split") + "    ·    N     " + self.trx("Snap"),
            "Shift+Z     " + self.trx("Fit") + "    ·    Alt+↕     " + self.trx("Zoom"),
            "J   K   L     ◀   ‖   ▶     1×  2×  4×",
            "←  →     ± 1 f      ↑  ↓     "
            + self.trx("Previous")
            + " / "
            + self.trx("Next"),
            ",    .     "
            + self.trx("Shift timing")
            + "    ± 1 f    ·    Shift   ± 5 f",
            "Backspace     "
            + self.trx("Delete")
            + "    ·    Del     "
            + self.trx("Ripple"),
            "↔    " + self.trx("Drag number"),
        ]
        for _, entries in self.commands():
            for key, shortcut, _ in entries:
                if shortcut:
                    rows.append(f"{shortcut}     {self.trx(key)}")
        dialog, body = sheet(self, "Shortcuts")
        dialog.resize(510, 520)
        search = QLineEdit()
        search.setPlaceholderText(self.trx("Find"))
        body.addWidget(search)
        items = matches_view(body)
        items.addItems(rows)
        body.addWidget(button(self.trx("Close"), dialog.accept))

        def filter_keys(text):
            for i, item in enumerate(rows):
                items.item(i).setHidden(text.casefold() not in item.casefold())

        search.textChanged.connect(filter_keys)
        dialog.exec()
        dialog.deleteLater()

    def apply_edits(self, cues, action, i=None):
        self.remember(action)
        self.cues = cues
        self.refresh(self.index if i is None else i)

    def find_text(self):
        from .dialogs import find

        self.stop()
        find(self)

    def shift_dialog(self):
        from .dialogs import offset

        self.stop()
        offset(self)

    def translate_dialog(self):
        from .translate import Translation

        self.stop()
        dialog = Translation(self)
        dialog.exec()
        dialog.deleteLater()

    def scan(self):
        self.issues = {}
        for i, c in enumerate(self.cues):
            flags = problems(c, self.global_style, self.fps, self.cps)
            if flags:
                self.issues[i] = flags
        blank = [i for i, c in enumerate(self.cues) if not c.text.strip()]
        self.blank_btn.setVisible(bool(blank))
        self.trash_empty.setVisible(bool(blank) and len(blank) < len(self.cues))
        if blank:
            self.blank_btn.setText(f"⚠  {self.trx('Empty')}  #{blank[0] + 1}")
            self.blank_btn.setToolTip(
                self.trx("Skip empty")
                + "   ·   "
                + ", ".join(f"#{n + 1}" for n in blank)
            )
        self.timeline.issues = set(self.issues)
        self.timeline.update()
        self.review_btn.setText(
            (self.trx("Review") if self.width() >= 1220 else "⚑")
            + ("  " + str(len(self.issues)) if self.issues else "  ✓")
        )
        self.review_btn.setStyleSheet(
            "color:#f3bb6d" if self.issues else "color:#78e3c4"
        )

    def review(self):
        from .dialogs import review

        self.stop()
        self.scan()
        review(self)


def application():
    app = QApplication.instance() or QApplication([])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(
        (styles.ROOT / "theme.qss")
        .read_text(encoding="utf8")
        .replace("@ARROW@", (styles.ROOT / "chevron.svg").as_posix())
    )
    return app
