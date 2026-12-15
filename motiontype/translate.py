"""Optional translation. No saved key, URL from projects, redirect or automatic request."""

import http.client
import json
import ssl

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHeaderView,
    QLineEdit,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .i18n import LANGS
from .widgets import button, combo, label, row

FREE_HOST = "api-free.deepl.com"
LOCAL_HOST = "127.0.0.1"
SERVICES = ("LibreTranslate", "DeepL API Free")
API_LIMIT = 90000


class TranslationError(Exception):
    pass


def normalize(original, text):
    if not isinstance(text, str) or not text.strip() or "\x00" in text:
        raise TranslationError("Translation  ·  ∅")
    text = text.strip()
    text.encode("utf-8")
    # Do not add a final period to a caption that did not have one.
    if (
        not original.rstrip().endswith((".", "。", "۔", "…"))
        and text.endswith((".", "。", "۔"))
        and not text.endswith("..")
    ):
        text = text[:-1].rstrip()
    if not text:
        raise TranslationError("Translation  ·  ∅")
    return text


def post(service, payload, key):
    """Separate fixed endpoints. Never attach a provider credential to a redirect."""
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if service == 1:
        if not key or not key.isascii() or any(not 33 <= ord(ch) < 127 for ch in key):
            raise TranslationError("DeepL API Free  ·  API key ?")
        conn = http.client.HTTPSConnection(
            FREE_HOST, timeout=18, context=ssl.create_default_context()
        )
        route = "/v2/translate"
        headers["Authorization"] = "DeepL-Auth-Key " + key
    elif service == 0:
        conn = http.client.HTTPConnection(LOCAL_HOST, 5000, timeout=18)
        route = "/translate"
        if key:
            payload = {**payload, "api_key": key}
    else:
        raise TranslationError("Service ?")
    try:
        body = json.dumps(payload, ensure_ascii=False).encode("utf8")
        if len(body) > 120000:
            raise TranslationError("413  ·  " + SERVICES[service])
        conn.request("POST", route, body, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise TranslationError(f"{SERVICES[service]}   ·   HTTP {response.status}")
        raw = response.read(2000001)
        if len(raw) > 2000000:
            raise TranslationError("413")
        return json.loads(raw)
    finally:
        conn.close()


def translate(texts, service, source, target, key, progress, cancel, send=post):
    if not texts or any(not t.strip() for t in texts):
        raise TranslationError("Empty")
    if target not in LANGS or source not in ("auto", *LANGS) or target == source:
        raise TranslationError("Target")
    chunks = []
    current = []
    size = 0
    for text in texts:
        n = len(json.dumps(text, ensure_ascii=False).encode("utf8")) + 2
        if n > API_LIMIT:
            raise TranslationError("413")
        if len(current) >= 40 or size + n > API_LIMIT:
            chunks.append(current)
            current = []
            size = 0
        current.append(text)
        size += n
    if current:
        chunks.append(current)
    result = []
    for batch in chunks:
        if cancel():
            return []
        if service == 1:
            payload = {
                "text": batch,
                "target_lang": target.upper(),
                "preserve_formatting": True,
            }
            if source != "auto":
                payload["source_lang"] = source.upper()
            data = send(service, payload, key)
            output = [item["text"] for item in data["translations"]]
        elif service == 0:
            data = send(
                service,
                {"q": batch, "source": source, "target": target, "format": "text"},
                key,
            )
            output = data["translatedText"]
            if isinstance(output, str):
                output = [output]
        else:
            raise TranslationError("Service")
        if not isinstance(output, list) or len(batch) != len(output):
            raise TranslationError("Translation  ·  ≠")
        result.extend(normalize(src, dst) for src, dst in zip(batch, output))
        progress(len(result))
    return [] if cancel() else result


class Request(QThread):
    progress = Signal(int)

    def __init__(self, texts, service, source, target, key):
        super().__init__()
        self.args = (texts, service, source, target, key)
        self.failure = ""
        self.values = []

    def run(self):
        try:
            self.values = translate(
                *self.args, self.progress.emit, self.isInterruptionRequested
            )
        except TranslationError as exc:
            self.failure = str(exc)
        except Exception:
            # Do not echo provider bodies, headers, payloads or exceptions into the UI.
            self.failure = (
                SERVICES[self.args[1]]
                + "  ·  "
                + ("127.0.0.1:5000" if self.args[1] == 0 else FREE_HOST)
                + " ?"
            )
        finally:
            self.args = ()


class Translation(QDialog):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.t = t = editor.trx
        self.worker = None
        self.closing = False
        self.setWindowTitle(t("Translate"))
        self.resize(760, 530)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 16, 16, 16)
        v.setSpacing(10)
        self.service = combo(SERVICES)
        self.service.setMinimumWidth(178)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setMaxLength(512)
        self.key.setPlaceholderText(t("API key"))
        self.key.setAccessibleName(t("API key"))
        self.key.setLayoutDirection(Qt.LeftToRight)
        self.key.setInputMethodHints(
            Qt.ImhHiddenText | Qt.ImhNoPredictiveText | Qt.ImhSensitiveData
        )
        v.addLayout(
            row(label(t("Service")), self.service, label(t("API key")), self.key)
        )
        self.source = combo([t("Auto"), *LANGS.values()])
        self.target = combo(LANGS.values())
        self.target.setCurrentIndex(t.index or 2)
        self.scope = combo([t("All"), t("This cue")])
        v.addLayout(
            row(
                label(t("Source")),
                self.source,
                label(t("Target")),
                self.target,
                self.scope,
            )
        )
        self.description = label("", "mint")
        self.description.setWordWrap(True)
        v.addWidget(self.description)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels([t("Original"), t("Translation")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(54)
        v.addWidget(self.table, 1)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()
        v.addWidget(self.progress)
        self.info = label("", "muted")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        self.cancel_button = button(t("Cancel"), self.reject)
        self.send_button = button(t("Translate"), self.begin)
        self.apply_button = button(t("Apply"), self.apply_result, "primary")
        for b in (self.cancel_button, self.send_button, self.apply_button):
            b.setAutoDefault(False)
        v.addLayout(row(None, self.cancel_button, self.send_button, self.apply_button))
        self.service.currentIndexChanged.connect(self.key.clear)
        for widget in self.service, self.source, self.target, self.scope:
            widget.currentIndexChanged.connect(self.reset)
        self.reset()

    def reset(self):
        self.apply_button.setEnabled(False)
        self.indices = (
            [self.editor.index]
            if self.scope.currentIndex()
            else list(range(len(self.editor.cues)))
        )
        self.texts = [self.editor.cues[i].text for i in self.indices]
        self.table.clearContents()
        self.table.setRowCount(len(self.indices))
        for n, txt in enumerate(self.texts):
            item = QTableWidgetItem(txt)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(n, 0, item)
        local = self.service.currentIndex() == 0
        dest = (
            self.t("Local only") + "  ·  127.0.0.1:5000"
            if local
            else self.t("Send text to") + "  " + FREE_HOST
        )
        self.description.setText(
            dest
            + "    /    "
            + str(len(self.indices))
            + "  "
            + self.t("Captions")
            + "    /    "
            + str(sum(map(len, self.texts)))
            + "  "
            + self.t("Characters")
        )
        self.info.setText(
            self.t("API key")
            + "   ·   "
            + self.t("Autosave")
            + " ✕      |      "
            + self.t("Translation")
            + " → "
            + self.t("Estimated")
        )

    def begin(self):
        if self.worker:
            return
        service = self.service.currentIndex()
        key = self.key.text().strip()
        if service and not key:
            self.info.setText(self.t("API key") + " ?")
            self.key.setFocus()
            return
        src = ["auto", *LANGS][self.source.currentIndex()]
        dest = list(LANGS)[self.target.currentIndex()]
        self.worker = Request(self.texts, service, src, dest, key)
        self.apply_button.setEnabled(False)
        for w in (
            self.key,
            self.service,
            self.source,
            self.target,
            self.scope,
            self.send_button,
        ):
            w.setEnabled(False)
        self.progress.setRange(0, len(self.indices))
        self.progress.setValue(0)
        self.progress.show()
        self.info.setText(self.t("Translate") + "…")
        self.worker.progress.connect(self.progress.setValue)
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def complete(self):
        task = self.worker
        self.worker = None
        task.deleteLater()
        self.progress.hide()
        for w in (
            self.key,
            self.service,
            self.source,
            self.target,
            self.scope,
            self.send_button,
        ):
            w.setEnabled(True)
        if self.closing:
            self.reject()
            return
        if task.failure:
            self.info.setText(self.t("Error") + "  ·  " + self.t(task.failure))
            return
        if not task.values:
            return
        for n, value in enumerate(task.values):
            self.table.setItem(n, 1, QTableWidgetItem(value))
        self.info.setText(
            self.t("Review")
            + "   →   "
            + self.t("Apply")
            + "   ·   "
            + self.t("Undo")
            + "  Ctrl+Z"
        )
        self.apply_button.setEnabled(True)

    def apply_result(self):
        if not self.apply_button.isEnabled():
            return
        changed = self.editor.cues.copy()
        for index, i in enumerate(self.indices):
            text = self.table.item(index, 1).text()
            if not text.strip():
                self.info.setText(self.t("Empty"))
                return
            c = changed[i]
            changed[i] = c.edit(c.start, c.end, text)
        if changed != self.editor.cues:
            self.editor.apply_edits(changed, "Translate")
        self.key.clear()
        self.accept()

    def reject(self):
        if self.worker:
            self.closing = True
            self.worker.requestInterruption()
            self.info.setText(self.t("Cancel") + "…")
            return
        self.key.clear()
        super().reject()
