"""Small modal editors for operations spanning more than one caption."""

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QLineEdit,
    QListWidget,
    QVBoxLayout,
)

from .cues import stamp
from .editing import find_changes, shift
from .scrub import ScrubSpin
from .widgets import button, combo, label, row


def sheet(editor, key):
    dialog = QDialog(editor)
    dialog.setWindowTitle(editor.trx(key))
    dialog.setMinimumWidth(480)
    body = QVBoxLayout(dialog)
    body.setContentsMargins(18, 16, 18, 16)
    body.setSpacing(10)
    body.addWidget(label(editor.trx(key), "section"))
    return dialog, body


def matches_view(body):
    results = QListWidget()
    results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    results.setTextElideMode(Qt.ElideRight)
    results.setMinimumHeight(180)
    body.addWidget(results, 1)
    return results


def find(editor):
    t = editor.trx
    dialog, body = sheet(editor, "Find and replace")
    query = QLineEdit()
    query.setPlaceholderText(t("Find"))
    replacement = QLineEdit()
    replacement.setPlaceholderText(t("Replace"))
    case = QCheckBox(t("Match case"))
    counter = label("", "mint")
    body.addLayout(row(query, replacement))
    body.addLayout(row(case, None, counter))
    results = matches_view(body)
    indices = []

    def refresh():
        indices.clear()
        results.clear()
        count = 0
        if query.text():
            regex = re.compile(
                re.escape(query.text()), 0 if case.isChecked() else re.IGNORECASE
            )
            for i, c in enumerate(editor.cues):
                n = len(regex.findall(c.text))
                if n:
                    indices.append(i)
                    count += n
                    results.addItem(editor.caption(i))
        if indices:
            results.setCurrentRow(0)
        counter.setText(f"{count}    ·    {t('Captions')}   {len(indices)}")
        for w in replace_one, replace_all:
            w.setEnabled(bool(indices))

    def apply(all_rows):
        if not indices:
            return
        i = indices[results.currentRow()]
        changed, n = find_changes(
            editor.cues,
            query.text(),
            replacement.text(),
            case.isChecked(),
            None if all_rows else [i],
        )
        if n:
            editor.apply_edits(changed, "Replace", i)
        dialog.accept()

    def jump():
        if indices:
            editor.select(indices[results.currentRow()])
            dialog.accept()

    replace_one = button(t("Replace") + " · " + t("Cue"), lambda: apply(False))
    replace_all = button(t("Replace all"), lambda: apply(True), "primary")
    body.addLayout(
        row(button(t("Close"), dialog.reject, "quiet"), None, replace_one, replace_all)
    )
    query.textChanged.connect(refresh)
    case.toggled.connect(refresh)
    results.itemDoubleClicked.connect(jump)
    refresh()
    dialog.exec()
    dialog.deleteLater()


def offset(editor):
    t = editor.trx
    dialog, body = sheet(editor, "Shift timing")
    amount = ScrubSpin(t, 10)
    amount.setRange(-359999999, 359999999)
    amount.setSingleStep(50)
    amount.setSuffix(" ms")
    scope = combo([t("All"), t("From here")])
    body.addLayout(row(scope, amount))
    sample = label("", "clock")
    body.addWidget(sample)

    def preview():
        ms = editor.cues[editor.index].start
        sample.setText(
            stamp(ms)
            + "    →    "
            + (stamp(ms + amount.value()) if ms + amount.value() >= 0 else "−")
        )

    def apply():
        if amount.value():
            try:
                cues = shift(
                    editor.cues,
                    amount.value(),
                    editor.index if scope.currentIndex() else 0,
                )
            except ValueError as exc:
                return editor.error(exc)
            editor.apply_edits(cues, "Shift timing")
        dialog.accept()

    amount.valueChanged.connect(preview)
    body.addLayout(
        row(
            None,
            button(t("Cancel"), dialog.reject),
            button(t("Apply"), apply, "primary"),
        )
    )
    preview()
    dialog.exec()
    dialog.deleteLater()


def review(editor):
    t = editor.trx
    dialog, body = sheet(editor, "Review")
    limit = ScrubSpin(t)
    limit.setRange(1, 120)
    limit.setValue(editor.cps)
    limit.setSuffix(" CPS")
    count = label("", "mint")
    body.addLayout(row(label(t("Characters") + " / s"), limit, None, count))
    results = matches_view(body)
    indices = []

    def refresh():
        editor.cps = limit.value()
        editor.scan()
        editor.update_metrics(editor.cues[editor.index])
        indices.clear()
        results.clear()
        for i, flags in editor.issues.items():
            indices.append(i)
            results.addItem(
                f"{i + 1}   ·   "
                + ", ".join(t(f) for f in flags)
                + "     "
                + editor.caption(i)
            )
        count.setText(str(len(indices)) if indices else t("No issues"))
        action.setEnabled(bool(indices))
        if indices:
            results.setCurrentRow(0)

    def jump():
        if indices:
            editor.select(indices[results.currentRow()])
            dialog.accept()

    body.addWidget(
        label(
            f"{t('Lines')} > 2     ·     {t('Short')} < 1 frame     ·     {t('Fast')} > CPS",
            "muted",
        )
    )
    action = button(t("Open") + "  ↗", jump, "primary")

    def clean():
        editor.clear_empty()
        refresh()
        remove.setEnabled(False)

    remove = button(t("Remove empty"), clean, "quiet")
    remove.setEnabled(
        any(c.text.strip() for c in editor.cues)
        and any(not c.text.strip() for c in editor.cues)
    )
    body.addLayout(row(remove, None, button(t("Close"), dialog.reject), action))
    results.itemDoubleClicked.connect(jump)
    limit.valueChanged.connect(refresh)
    refresh()
    dialog.exec()
    dialog.deleteLater()
