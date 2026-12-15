"""Static interface catalogs. No translator service is used to draw the UI."""

import json

from PySide6.QtCore import QLocale, Qt

from .styles import ROOT

CATALOG = json.loads((ROOT / "languages.json").read_text(encoding="utf8"))
LANGS = CATALOG["languages"]
LABELS = CATALOG["labels"]


class Locale:
    def __init__(self, code):
        self.code = code if code in LANGS else "en"
        self.index = list(LANGS).index(self.code)
        self.direction = (
            Qt.RightToLeft if self.code in ("ar", "fa", "ur") else Qt.LeftToRight
        )
        self.locale = QLocale(self.code)

    def __call__(self, text):
        if text in LABELS:
            return LABELS[text][self.index]
        return text
