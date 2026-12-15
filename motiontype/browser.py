"""Search, star, audition and drag styles without leaving the editor."""

from PySide6.QtCore import QMimeData, QSize, Qt
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .gallery import PresetTile, fits, proof, sections
from .timeline import LOOK
from .widgets import button, combo, label, row


def favorite_tip(t):
    return {
        "en": "Right-click a preset to add or remove it from favorites",
        "fr": "Clic droit sur un style pour l’ajouter aux favoris ou l’en retirer",
        "ar": "انقر بزر الفأرة الأيمن على نمط لإضافته إلى المفضّلة أو إزالته منها",
    }.get(t.code, t("Presets") + "   Ctrl+P   ·   ☆ " + t("Favorites"))


class StyleList(QListWidget):
    def mimeData(self, items):
        data = QMimeData()
        if items:
            data.setData(LOOK, str(self.row(items[0])).encode("ascii"))
        return data

    def startDrag(self, actions):
        if not self.currentItem():
            return
        self.moving = True
        self.editor.finish_audition()
        drag = QDrag(self)
        drag.setMimeData(self.mimeData([self.currentItem()]))
        i = self.currentRow()
        icon = self.editor.previews.get(i) or proof(self.editor.presets[i])
        drag.setPixmap(icon.pixmap(124, 55))
        try:
            drag.exec(Qt.CopyAction)
        finally:
            self.moving = False


class Browser(QWidget):
    def __init__(self, e):
        super().__init__()
        self.editor = e
        t = e.trx
        self.setObjectName("page")
        body = QVBoxLayout(self)
        body.setContentsMargins(7, 9, 7, 8)
        body.setSpacing(7)
        self.number = label("", "mint")
        body.addLayout(
            row(
                label(t("Presets"), "section"),
                self.number,
                None,
                button("↗", e.gallery, "icon", t("Presets") + "  Ctrl+P"),
            )
        )
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText(t("Search") + "  ·  3D, Glow…")
        tip = favorite_tip(t)
        self.star = button("☆", self.stars, "star", t("Favorites") + "\n" + tip)
        self.star.setCheckable(True)
        body.addLayout(row(self.query, self.star))
        self.group = combo([])
        self.group.view().setMinimumWidth(225)
        for name, count in sections(e.presets, e.favorites).items():
            self.group.addItem(t(name) + "    ·    " + str(count), name)
        self.fresh = button("✦ " + t("New"), self.new, "browse")
        self.fresh.setCheckable(True)
        body.addLayout(row(self.group, self.fresh))
        self.empty_favorites = label(tip, "muted")
        self.empty_favorites.setWordWrap(True)
        self.empty_favorites.hide()
        body.addWidget(self.empty_favorites)
        e.effects = self.tiles = StyleList()
        self.tiles.editor = e
        self.tiles.moving = False
        self.tiles.setObjectName("looks")
        self.tiles.setItemDelegate(PresetTile(self.tiles, e))
        self.tiles.setViewMode(QListView.IconMode)
        self.tiles.setResizeMode(QListView.Adjust)
        self.tiles.setMovement(QListView.Static)
        self.tiles.setDragEnabled(True)
        self.tiles.setAcceptDrops(False)
        self.tiles.setGridSize(QSize(128, 99))
        self.tiles.setIconSize(QSize(115, 57))
        self.tiles.setUniformItemSizes(True)
        self.tiles.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.tiles.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tiles.setTextElideMode(Qt.ElideRight)
        for i, s in enumerate(e.presets):
            item = QListWidgetItem(
                ("★  " if s["name"] in e.favorites else "  ") + t(s["name"])
            )
            item.setData(Qt.UserRole, i)
            item.setSizeHint(QSize(128, 99))
            item.setToolTip(
                t(s["name"])
                + "  ·  "
                + t(s["series"] if i >= 240 else s["collection"])
                + "\n"
                + t("Style hint")
                + "\n☆  "
                + tip
            )
            self.tiles.addItem(item)
        self.tiles.setMouseTracking(True)
        self.tiles.itemEntered.connect(e.try_style)
        self.tiles.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tiles.customContextMenuRequested.connect(e.favorite_here)
        self.tiles.itemClicked.connect(self.apply)
        self.tiles.itemActivated.connect(self.apply)
        body.addWidget(self.tiles, 1)
        self.hint = label(t("Style hint"), "muted")
        self.hint.setWordWrap(True)
        body.addWidget(self.hint)
        body.addLayout(
            row(
                button(t("Load style"), e.open_style),
                button(t("Save style"), e.save_style),
            )
        )
        self.query.textChanged.connect(self.filter)
        self.group.currentIndexChanged.connect(self.filter)
        self.number.setText(f"{len(e.presets)} / {len(e.presets)}")

    def apply(self, item):
        if not self.tiles.moving:
            self.editor.apply_preset(self.editor.presets[self.tiles.row(item)])

    def stars(self):
        self.group.setCurrentIndex(
            self.group.findData("Favorites") if self.star.isChecked() else 0
        )

    def new(self):
        self.group.setCurrentIndex(
            self.group.findData("New") if self.fresh.isChecked() else 0
        )

    def filter(self):
        e = self.editor
        if hasattr(e, "renderer") and not e.loading:
            e.finish_audition()
        group = self.group.currentData()
        self.star.setChecked(group == "Favorites")
        self.star.setText("★" if group == "Favorites" else "☆")
        self.empty_favorites.setVisible(group == "Favorites" and not e.favorites)
        self.fresh.setChecked(group == "New")
        n = 0
        query = self.query.text()
        self.tiles.setUpdatesEnabled(False)
        for i, s in enumerate(e.presets):
            it = self.tiles.item(i)
            ok = fits(s, query, group, e.favorites, e.trx)
            if it.isHidden() == ok:
                it.setHidden(not ok)
            n += int(ok)
        self.tiles.setUpdatesEnabled(True)
        self.number.setText(f"{n} / {len(e.presets)}")
        self.group.setItemText(
            self.group.findData("Favorites"),
            e.trx("Favorites") + "   ·   " + str(len(e.favorites)),
        )
        self.tiles.scrollToTop()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.tiles.setGridSize(QSize(max(103, (self.width() - 37) // 2), 99))

    def hideEvent(self, event):
        self.editor.finish_audition()
        super().hideEvent(event)
