from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest

from motiontype.i18n import LANGS, Locale
from motiontype.launcher import Launcher, example_project
from motiontype.library import Choice, documents
from motiontype.project import Library, load_json
from motiontype.styles import ROOT, presets
from motiontype.ui import Editor, application


APP = application()


class FirstUse(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(Path(tmp.name))
        self.addCleanup(APP.sendPostedEvents, None, QEvent.DeferredDelete)

    def launch(self, previous=None):
        dialog = Launcher(self.lib, previous)
        self.addCleanup(dialog.deleteLater)
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.resize(792, 502)
        dialog.show()
        APP.processEvents()
        self.assertTrue(dialog.example_btn.isVisible())
        return dialog

    def test_localized_preview_and_cancel_make_no_projects(self):
        lines = load_json(ROOT / "samples.json")
        styles = {s["name"]: s for s in presets()}
        for code, texts in zip(LANGS, lines.values(), strict=True):
            with self.subTest(code=code):
                self.lib.language = code
                dialog = self.launch()
                self.assertTrue(dialog.shortcuts.isVisible())
                self.assertEqual(dialog.example_btn.text(), Locale(code)("Examples"))
                self.assertEqual([c.text for c in dialog.example.cues], texts)
                looks = [c.look for c in dialog.example.cues]
                self.assertEqual(looks, [styles[s["name"]] for s in looks])
                self.assertEqual(len(set(s["effect"] for s in looks)), 3)
                self.assertTrue(any(s["depth"] > 0 for s in looks))
                button = dialog.example_btn
                self.assertTrue(
                    dialog.rect().contains(button.mapTo(dialog, button.rect().bottomRight()))
                )
                dialog.reject()
        self.assertEqual(documents(self.lib), {})
        self.assertFalse(self.lib.session.exists())
        self.assertFalse(self.lib.prefs.exists())

    def test_one_click_opens_a_new_editable_copy_each_time(self):
        self.lib.language = "ar"
        template = example_project(Locale("ar"))
        first = self.launch()
        QTest.mouseClick(first.example_btn, Qt.LeftButton)
        state = first.choice.activate(self.lib)
        self.assertEqual(state.cues, template.cues)
        self.assertTrue(state.local)
        self.assertFalse(state.pristine)
        self.assertEqual(Choice.open(first.choice.path).state, state)
        editor = Editor(self.lib, initial=state)
        self.addCleanup(editor.deleteLater)
        editor.setAttribute(Qt.WA_DontShowOnScreen)
        editor.show()
        editor.edit.setPlainText("تجربة جديدة")
        self.assertTrue(editor.close())
        self.assertEqual(
            Choice.open(first.choice.path).state.cues[0].text, "تجربة جديدة"
        )
        saved = first.choice.path.read_bytes()
        previous = Choice.resume(self.lib)
        second = self.launch(previous)
        self.assertFalse(second.shortcuts.isVisible())
        QTest.mouseClick(second.example_btn, Qt.LeftButton)
        fresh = second.choice.activate(self.lib, previous)
        self.assertEqual(fresh.cues, template.cues)
        self.assertNotEqual(fresh.title, state.title)
        self.assertNotEqual(second.choice.path, first.choice.path)
        self.assertEqual(first.choice.path.read_bytes(), saved)
        self.assertEqual(len(documents(self.lib)), 2)

    def test_example_preserves_previous_recovery_and_handles_write_error(self):
        old = Choice.new(self.lib.drafts, "Cut", 0, 30)
        old.activate(self.lib)
        working = replace(
            old.state, cues=(replace(old.state.cues[0], text="Unsaved changes"),)
        )
        self.lib.checkpoint(working)
        previous = Choice.resume(self.lib)
        before = self.lib.session.read_bytes()
        dialog = self.launch(previous)
        with patch("motiontype.launcher.atomic", side_effect=OSError("No space")):
            dialog.example_btn.click()
        self.assertTrue(dialog.isVisible())
        self.assertIsNone(dialog.choice)
        self.assertIn("No space", dialog.hint.text())
        self.assertEqual(self.lib.session.read_bytes(), before)
        self.assertEqual(list(self.lib.drafts.iterdir()), [old.path.parent])
        dialog.example_btn.click()
        dialog.choice.activate(self.lib, previous)
        copies = list(self.lib.drafts.glob("Recovered-*.motiontype"))
        self.assertEqual(len(copies), 1)
        self.assertEqual(Choice.open(copies[0]).state.cues, working.cues)
        self.assertEqual(Choice.open(old.path).state, old.state)
