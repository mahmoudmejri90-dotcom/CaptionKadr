"""A non-destructive audition window driven by the same vector renderer as export."""

import re
import unicodedata
from collections import Counter
from dataclasses import replace
from functools import lru_cache
from time import perf_counter

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
)

from . import APP_NAME
from .collections_pack import GROUPS
from .cues import Cue
from .i18n import Locale
from .render import Renderer
from .selection import ALL, GROUP, targets
from .widgets import Monitor, button, combo, label, row


def compact(style, factor):
    # Do not scale angles, relative positions, percentages or timing.
    d = style.copy()
    for key in (
        "size",
        "x",
        "shadow",
        "glow",
        "blur",
        "outline",
        "padding",
        "radius",
        "depth",
        "bevel",
        "travel_x",
        "travel_y",
    ):
        d[key] = round(factor * d[key])
    d["size"] = max(10, d["size"])
    return d


def proof(style):
    pic = QPixmap(300, 120)
    pic.fill(QColor("#111824"))
    adjusted = compact(style, 0.49)
    adjusted.update(y=50, align="Center", x=0, margin=2, words=8, chars=32)
    adjusted["z"] = round(style["z"] * 0.7)
    word = style["name"].split()[0]
    if len(word) > 10:
        word = "Motion"
    frame = Renderer([Cue(0, 2400, word)], adjusted, (300, 120)).frame(1290)
    p = QPainter(pic)
    from .brand import ramp

    light = QColor(style["side_color"] if style["depth"] else style["active"])
    p.fillRect(
        pic.rect(), ramp(0, 0, 300, 130, light.darker(300).name(), "#121728", "#101424")
    )
    p.drawImage(0, 0, frame)
    p.end()
    return QIcon(pic)


def sections(styles, favorites):
    counts = Counter({"All": len(styles), "New": 0, "Favorites": 0})
    for s in styles:
        counts[s["collection"]] += 1
        counts["New"] += int(s["series"] in GROUPS)
        counts["Favorites"] += int(s["name"] in favorites)
    by_series = Counter(s["series"] for s in styles if s["series"] != "Original")
    for name in sorted(by_series, key=lambda n: (n not in GROUPS, n)):
        counts[name] = by_series[name]
    return counts


# Keep the series names stable in saved projects and favorites. Search also
# understands their subjects in French and Arabic, regardless of the UI locale.
_SERIES_KEYWORDS = {
    "3D · Foil stamp": "dorure à chaud ختم معدني",
    "3D · Fused glass": "verre fondu زجاج منصهر",
    "3D · Liquid metal": "métal liquide معدن سائل",
    "3D · Monument": "monumental نصب تذكاري",
    "3D · Moonlight": "clair de lune ضوء القمر",
    "3D · Neon arcade": "arcade néon ألعاب نيون",
    "3D · Night club": "boîte de nuit ناد ليلي",
    "3D · Opal skies": "ciel opale سماء أوبال",
    "3D · Paper city": "ville de papier مدينة ورقية",
    "3D · Polar ice": "glace polaire جليد قطبي",
    "3D · Pop toys": "jouets pop ألعاب ملونة",
    "3D · Retro signs": "enseignes rétro لافتات قديمة",
    "3D · Soft satin": "satin doux ساتان ناعم",
    "3D · Speedway": "circuit de course حلبة سباق",
    "3D · Velvet stage": "scène de velours مسرح مخملي",
    "Beat cuts": "coupes rythmiques إيقاع",
    "Digital trails": "traînées numériques آثار رقمية",
    "Documentary": "documentaire وثائقي",
    "Elastic type": "texte élastique خط مرن",
    "Film noir": "film noir فيلم أسود",
    "Live vocals": "chant en direct غناء مباشر",
    "Lower thirds": "tiers inférieur bandeau شريط سفلي",
    "Lyric stage": "paroles de chanson كلمات الأغاني",
    "Magazine": "magazine مجلة",
    "News desk": "journal télévisé actualités أخبار",
    "Opening credits": "générique d'ouverture شارة البداية",
    "Podcast": "balado بودكاست",
    "Reels hooks": "accroches reels ريلز",
    "Short stories": "histoires courtes قصص قصيرة",
    "Sing along": "chanter ensemble غناء جماعي",
}
_SEARCH_LOCALES = tuple(Locale(code) for code in ("en", "fr", "ar"))
_MARKS = re.compile("[\u0300-\u036f\u0640\u064b-\u065f\u0670]")
_SEPARATORS = re.compile(r"[\s_,،;؛:./·…'’‐‑–—-]+")


def _normalize(text):
    folded = unicodedata.normalize("NFKD", text.casefold())
    return _SEPARATORS.sub(" ", _MARKS.sub("", folded)).strip()


# Treat complete multiword titles as phrases. For example, "liquid metal"
# should not match "Liquid Tin" just because its material is "Métal".
_PHRASES = {
    _normalize(title.removeprefix("3D · "))
    for title in GROUPS
    if " " in title.removeprefix("3D · ")
} | {_normalize(t("Build")) for t in _SEARCH_LOCALES}


@lru_cache(maxsize=8192)
def _labels(key, t):
    words = dict.fromkeys([key, t(key), *(loc(key) for loc in _SEARCH_LOCALES)])
    return _normalize(" ".join(words))


@lru_cache(maxsize=4096)
def _tags(name, effect, series, font, material, collection, glow, orbit, shine, t):
    # Both preset views share this bounded index. Favorites stay outside it.
    effect_label = "Follow dot" if effect == "track" else effect.title()
    return " ".join(
        (
            _labels(name, t),
            effect,
            _labels(effect_label, t),
            _labels(series, t),
            _normalize(_SERIES_KEYWORDS.get(series, "")),
            _labels(font, t),
            _labels(material, t),
            _labels(collection, t),
            _normalize("ثلاثي الأبعاد") if collection == "3D" else "",
            _labels("Glow", t) if glow else "",
            _labels("Orbit", t) if orbit else "",
            _labels("Shine", t) if shine else "",
        )
    )


@lru_cache(maxsize=16)
def _terms(query, t):
    phrase = _normalize(query)
    for key in ("Favorites", "New"):
        if phrase in (key.casefold(), _normalize(t(key))):
            return key, ()
    if phrase in _PHRASES:
        return None, (phrase,)
    if phrase.startswith("3d ") and phrase[3:] in _PHRASES:
        return None, ("3d", phrase[3:])
    return None, tuple(phrase.split())


def fits(style, query, group, favorites, t):
    if group == "Favorites":
        if style["name"] not in favorites:
            return False
    elif group == "New":
        if style.get("series") not in GROUPS:
            return False
    elif group != "All" and group not in (style["collection"], style.get("series")):
        return False
    if not query:
        return True
    section, terms = _terms(query, t)
    if section == "Favorites":
        return style["name"] in favorites
    if section == "New":
        return style.get("series") in GROUPS
    tags = _tags(
        style["name"],
        style["effect"],
        style.get("series", ""),
        style["font"],
        style["material"],
        style["collection"],
        bool(style["glow"]),
        bool(style["orbit"]),
        bool(style["sheen"]),
        t,
    )
    return all(part in tags for part in terms)


class PresetTile(QStyledItemDelegate):
    """Schedule only requested tiles, sharing a bounded cache across both views."""

    def __init__(self, tiles, editor):
        super().__init__(tiles)
        self.editor = editor
        self.view = tiles
        self.pending = {}
        self.timer = QTimer(self)
        self.timer.setInterval(14)
        self.timer.timeout.connect(self.draw_pending)

    def draw_pending(self):
        if not self.view.isVisible():
            self.pending.clear()
        viewport = self.view.viewport()
        count = 0
        while self.pending and count < 3:
            i, _ = self.pending.popitem()
            item = self.view.item(i)
            if not item or item.isHidden():
                continue
            rect = self.view.visualItemRect(item)
            if not rect.intersects(viewport.rect()):
                continue
            cache = self.editor.previews
            if i not in cache:
                if len(cache) >= 192:
                    del cache[next(iter(cache))]
                cache[i] = proof(self.editor.presets[i])
            viewport.update(rect)
            count += 1
        if not self.pending:
            self.timer.stop()

    def sizeHint(self, option, index):
        return (
            option.widget.gridSize()
            if option.widget and hasattr(option.widget, "gridSize")
            else QSize(156, 104)
        )

    def paint(self, p, option, index):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        rank = index.data(Qt.UserRole + 1)
        active = rank or option.state & QStyle.State_Selected
        hover = option.state & QStyle.State_MouseOver
        card = option.rect.adjusted(4, 4, -4, -4)
        p.setPen(QColor("#64eec1" if active else "#738ba7" if hover else "#344054"))
        p.setBrush(QColor("#214b46" if active else "#222a38"))
        p.drawRoundedRect(card, 7, 7)
        i = index.data(Qt.UserRole)
        icon = self.editor.previews.get(i)
        if icon:
            icon.paint(p, card.adjusted(5, 5, -5, -30))
        else:
            self.pending[i] = None
            if not self.timer.isActive():
                self.timer.start()
            p.fillRect(card.adjusted(5, 5, -5, -30), QColor("#151e2e"))
        text = option.fontMetrics.elidedText(
            index.data(), Qt.ElideRight, card.width() - 10
        )
        p.setPen(QColor("#acf9df" if active else "#e5edf8"))
        p.drawText(card.adjusted(5, 65, -5, 0), Qt.AlignCenter, text)
        if rank:
            r = card.adjusted(5, 5, 0, 0)
            r.setSize(QSize(27, 22))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#83f1cc"))
            p.drawRoundedRect(r, 5, 5)
            p.setPen(QColor("#092537"))
            p.drawText(r, Qt.AlignCenter, str(rank))
        p.restore()


class Gallery(QDialog):
    def __init__(self, editor):
        super().__init__(editor)
        self.setObjectName("gallery")
        self.e = editor
        self.t = t = editor.trx
        self.setWindowTitle(APP_NAME + "   ·   " + t("Presets"))
        self.resize(1190, 696)
        self.setMinimumSize(840, 515)
        self.cue = replace(editor.cues[editor.index], look=None)
        if not self.cue.text.strip():
            self.cue = Cue(0, 3000, "Motion Type")
        self.current = editor.cues[editor.index].look or editor.global_style
        self.choice = None
        self.timer = QTimer(self)
        self.timer.setInterval(41)
        self.timer.timeout.connect(self.tick)
        outer = QVBoxLayout(self)
        outer.setSpacing(12)
        outer.setContentsMargins(18, 17, 18, 16)
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText(t("Search") + "   ·   3D, Chrome, Neon…")
        self.query.setMinimumWidth(242)
        self.group = combo([])
        self.group.setMinimumWidth(145)
        counts = sections(editor.presets, editor.favorites)
        for section in counts:
            self.group.addItem(
                ("★  " if section == "Favorites" else "") + t(section), section
            )
        self.group.view().setMinimumWidth(208)
        self.total = label("", "mint")
        outer.addLayout(
            row(
                label(t("Presets"), "section"), self.total, None, self.query, self.group
            )
        )
        body = QHBoxLayout()
        body.setSpacing(12)
        outer.addLayout(body, 1)
        self.sections = QListWidget()
        self.sections.setObjectName("sections")
        self.sections.setFixedWidth(182)
        self.sections.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.sections.setVerticalScrollMode(QListView.ScrollPerPixel)
        for i in range(self.group.count()):
            key = self.group.itemData(i)
            cnt = counts[key]
            prefix = "✦  " if key == "New" else "★  " if key == "Favorites" else ""
            self.sections.addItem(prefix + t(key) + "    " + str(cnt))
            it = self.sections.item(i)
            it.setToolTip(t(key))
            it.setSizeHint(QSize(130, 29))
            if key in ("New", "Favorites", "3D"):
                it.setForeground(QColor("#7ff1d0"))
        self.sections.setCurrentRow(0)
        self.sections.currentRowChanged.connect(self.group.setCurrentIndex)
        body.addWidget(self.sections)
        self.tiles = QListWidget()
        self.tiles.setObjectName("tiles")
        self.tiles.setItemDelegate(PresetTile(self.tiles, editor))
        self.tiles.setMouseTracking(True)
        self.tiles.setViewMode(QListView.IconMode)
        self.tiles.setResizeMode(QListView.Adjust)
        self.tiles.setMovement(QListView.Static)
        self.tiles.setGridSize(QSize(156, 104))
        self.tiles.setIconSize(QSize(151, 60))
        self.tiles.setUniformItemSizes(True)
        self.tiles.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.tiles.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tiles.setTextElideMode(Qt.ElideRight)
        self.tiles.setMinimumWidth(363)
        self.tiles.setWordWrap(False)
        body.addWidget(self.tiles, 6)
        for i, s in enumerate(editor.presets):
            item = QListWidgetItem(
                ("★ " if s["name"] in editor.favorites else "") + t(s["name"])
            )
            item.setSizeHint(QSize(156, 104))
            item.setData(Qt.UserRole, i)
            item.setToolTip(
                t(s["name"])
                + "   ·   "
                + t(s["collection"])
                + "   ·   "
                + t(s["series"])
            )
            self.tiles.addItem(item)
        right = QVBoxLayout()
        body.addLayout(right, 5)
        self.name = label("", "section")
        self.star = button("☆", self.toggle_star, "star", t("Favorites"))
        self.star.setFixedWidth(43)
        self.meta = label("", "muted")
        self.meta.setWordWrap(True)
        right.addLayout(row(self.name, None, self.star))
        right.addWidget(self.meta)
        self.before = Monitor()
        self.after = Monitor()
        for monitor in (self.before, self.after):
            monitor.setAttribute(Qt.WA_TransparentForMouseEvents)
            monitor.setCursor(Qt.ArrowCursor)
            monitor.setMinimumSize(120, 90)
            monitor.plate = editor.plate
            monitor.video = editor.monitor.video
            monitor.landscape = editor.monitor.landscape
            monitor.checker = editor.monitor.checker
            monitor.canvas = editor.global_style["canvas"]
            monitor.guide = "Off"
            right.addWidget(monitor, 1)
        self.compare = QCheckBox("A / B   ·   " + t("Compare"))
        self.compare.toggled.connect(self.before.setVisible)
        self.before.hide()
        self.keep = QCheckBox(t("Keep position"))
        self.keep.toggled.connect(self.audition)
        right.addLayout(row(self.compare, None, self.keep))
        self.scope = combo(
            targets(t, len(editor.cues), len(editor.picked), editor.index)
        )
        self.scope.model().item(GROUP).setEnabled(1 < len(editor.picked))
        self.scope.setCurrentIndex(editor.scope.currentIndex())
        self.scope_before_cycle = self.scope.currentIndex()
        self.scope.setMinimumWidth(145)
        self.scope.view().setMinimumWidth(230)
        self.apply_btn = button(t("Apply"), self.apply_style, "primary")
        close = button(t("Cancel"), self.reject)
        self.rotation = []
        self.cycle = QCheckBox(t("Cycle styles"))
        self.cycle.setToolTip(t("Cycle help"))
        self.cycle.setEnabled(len(editor.cues) > 1)
        self.order = label("", "mint")
        self.reset_cycle = button("×", self.clear_cycle, "quiet", t("Delete"))
        self.reset_cycle.setAutoDefault(False)
        self.reset_cycle.setFixedWidth(29)
        self.reset_cycle.hide()
        self.order_help = label(t("Cycle help"), "muted")
        self.order_help.setWordWrap(True)
        self.order_help.hide()
        right.addLayout(row(self.cycle, self.order, None, self.reset_cycle))
        right.addWidget(self.order_help)
        self.cycle.toggled.connect(self.toggle_cycle)
        self.tiles.itemClicked.connect(self.add_cycle)
        self.scope.currentIndexChanged.connect(self.cycle_status)
        right.addLayout(row(self.scope, None, close, self.apply_btn))
        for b in (self.star, close, self.apply_btn):
            b.setAutoDefault(False)
        self.tiles.currentRowChanged.connect(self.audition)
        self.tiles.itemDoubleClicked.connect(
            lambda _: None if self.cycle.isChecked() else self.apply_style()
        )
        self.query.textChanged.connect(self.filter)
        self.group.currentIndexChanged.connect(self.filter)
        self.group.currentIndexChanged.connect(self.sections.setCurrentRow)
        self.query.returnPressed.connect(self.apply_style)
        self.filter()
        self.query.setFocus()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.sections.setVisible(self.width() >= 1030)
        QTimer.singleShot(0, self, self.fit_columns)

    def fit_columns(self):
        width = self.tiles.width() - 19
        unit = width // max(2, width // 144)
        if self.tiles.gridSize().width() != unit:
            self.tiles.setGridSize(QSize(unit, 104))

    def filter(self):
        t = self.t
        rows = []
        current = self.tiles.currentRow()
        self.tiles.blockSignals(True)
        query = self.query.text()
        group = self.group.currentData()
        self.tiles.setUpdatesEnabled(False)
        for i, s in enumerate(self.e.presets):
            visible = fits(s, query, group, self.e.favorites, t)
            item = self.tiles.item(i)
            if item.isHidden() == visible:
                item.setHidden(not visible)
            if visible:
                if current < 0 and self.e.style_data["name"] == s["name"]:
                    current = i
                rows.append(i)
        self.tiles.setUpdatesEnabled(True)
        chosen = current if current in rows else (rows[0] if rows else -1)
        self.tiles.setCurrentRow(chosen)
        self.tiles.blockSignals(False)
        if chosen >= 0:
            self.tiles.scrollToItem(self.tiles.item(chosen))
        self.total.setText(f"{len(rows)} / {len(self.e.presets)}")
        self.apply_btn.setEnabled(bool(rows))
        self.star.setEnabled(bool(rows))
        self.audition()
        self.cycle_status()

    def toggle_star(self):
        i = self.tiles.currentRow()
        if i >= 0:
            self.e.favorite(i)
            name = self.e.presets[i]["name"]
            self.tiles.item(i).setText(
                ("★ " if name in self.e.favorites else "") + self.t(name)
            )
            self.sections.item(self.group.findData("Favorites")).setText(
                "★  " + self.t("Favorites") + "    " + str(len(self.e.favorites))
            )
            self.filter()

    def audition(self):
        i = self.tiles.currentRow()
        self.timer.stop()
        if i < 0:
            self.choice = None
            self.name.setText("—")
            self.meta.clear()
            self.after.image = self.before.image = None
            self.after.update()
            self.before.update()
            return
        s = self.e.presets[i].copy()
        if self.keep.isChecked():
            for key in ("x", "y", "align", "margin"):
                s[key] = self.current[key]
        self.choice = s
        self.star.setText("★" if s["name"] in self.e.favorites else "☆")
        self.name.setText(self.t(s["name"]))
        self.meta.setText(
            (
                s["series"]
                if s["series"].startswith("3D · ")
                else self.t(s["collection"])
                + ("   ·   " + s["series"] if s.get("series") != "Original" else "")
            )
            + "   ·   "
            + s["font"]
            + "   ·   "
            + str(s["size"])
            + " px   ·   "
            + str(s["duration"])
            + " ms"
        )
        self.original = Renderer([self.cue], self.current, self.e.resolution)
        self.candidate = Renderer([self.cue], s, self.e.resolution)
        self.start = perf_counter()
        self.tick()
        self.timer.start()

    def tick(self):
        if not self.choice:
            return
        ms = self.cue.start + (perf_counter() - self.start) * 1000 % (
            self.cue.end - self.cue.start
        )
        if self.compare.isChecked():
            self.before.image = self.original.frame(ms, draft=True)
            self.before.update()
        self.after.image = self.candidate.frame(ms, draft=True)
        self.after.update()

    def toggle_cycle(self, on):
        self.reset_cycle.setVisible(on)
        self.order_help.setVisible(on)
        if on:
            self.scope_before_cycle = self.scope.currentIndex()
            if self.scope_before_cycle not in (GROUP, ALL):
                self.scope.setCurrentIndex(ALL)
        if not on:
            self.scope.model().item(0).setEnabled(True)
            self.scope.model().item(1).setEnabled(True)
            self.scope.setCurrentIndex(self.scope_before_cycle)
            self.clear_cycle()
        self.cycle_status()

    def clear_cycle(self):
        for i in self.rotation:
            self.tiles.item(i).setData(Qt.UserRole + 1, None)
        self.rotation = []
        self.cycle_status()

    def add_cycle(self, item):
        if not self.cycle.isChecked():
            return
        i = self.tiles.row(item)
        if i in self.rotation:
            self.rotation.remove(i)
            item.setData(Qt.UserRole + 1, None)
        else:
            self.rotation.append(i)
        for rank, k in enumerate(self.rotation, 1):
            self.tiles.item(k).setData(Qt.UserRole + 1, rank)
        self.cycle_status()

    def cycle_status(self):
        if not self.cycle.isChecked():
            self.order.clear()
            self.apply_btn.setEnabled(self.choice is not None)
            return
        indices = (
            range(len(self.e.cues))
            if self.scope.currentIndex() == ALL
            else self.e.picked
        )
        total = sum(bool(self.e.cues[i].text.strip()) for i in indices)
        self.scope.model().item(0).setEnabled(False)
        self.scope.model().item(1).setEnabled(False)
        self.order.setText(f"{len(self.rotation)}   →   {total} CC")
        self.order.setToolTip(
            "  →  ".join(self.e.presets[i]["name"] for i in self.rotation)
        )
        self.apply_btn.setEnabled(
            self.scope.currentIndex() in (GROUP, ALL)
            and 0 < len(self.rotation) <= total
        )

    def apply_style(self):
        if self.cycle.isChecked():
            if self.apply_btn.isEnabled():
                self.e.cycle_presets(
                    self.rotation,
                    self.scope.currentIndex() == ALL,
                    self.keep.isChecked(),
                )
                self.accept()
            return
        if self.choice is None:
            return
        self.e.apply_preset(
            self.choice, self.scope.currentIndex(), keep=self.keep.isChecked()
        )
        self.accept()

    def done(self, result):
        self.timer.stop()
        super().done(result)
