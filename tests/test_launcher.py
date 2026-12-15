"""Project library startup, recovery, folder safety and categorized styles."""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import QEvent, QStandardPaths, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from main import library_root, select_startup
from motiontype.collections_pack import GROUPS
from motiontype.cues import Cue
from motiontype.gallery import Gallery, fits, sections
from motiontype.i18n import LANGS, Locale
from motiontype.launcher import Launcher, NewProject
from motiontype.library import Choice, documents, valid_name
from motiontype.project import Library, Project, atomic, packed
from motiontype.styles import presets
from motiontype.ui import Editor, application

APP = application()
STYLES = presets()
SAMPLE = Project(
    (
        Cue(0, 1600, "First", look=STYLES[241]),
        Cue(1700, 4500, "Second", look=STYLES[1960]),
    ),
    STYLES[1],
    index=1,
    frame=60,
    title="Tunisia",
    local=True,
    zoom=4,
)


class Startup(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = Library(self.root / "Library")
        self.opened = []

    def show(self, w):
        w.setAttribute(Qt.WA_DontShowOnScreen)
        self.opened.append(w)
        w.show()
        QTest.qWait(100)
        return w

    def tearDown(self):
        for w in reversed(self.opened):
            w.close()
            w.deleteLater()
        QTest.qWait(30)
        APP.sendPostedEvents(None, QEvent.DeferredDelete)

    def saved(self):
        self.lib.assign()
        self.lib.save(SAMPLE)
        self.lib.checkpoint(SAMPLE, clean=True)
        return self.lib.path

    def test_history_beyond_12_and_older_unlisted_drafts(self):
        for i in range(17):
            self.lib.save(
                replace(SAMPLE, title=f"External {i}"), self.root / f"cut{i}.motiontype"
            )
        a = self.lib.drafts / "2019" / "old.motiontype"
        atomic(a, packed(replace(SAMPLE, title="Ancien épisode").encode()))
        old = Library(self.lib.root)
        self.assertEqual(len(old.recent), 12)
        self.assertEqual(len(documents(old)), 18)
        w = self.show(Launcher(old))
        self.assertEqual(w.projects.count(), 18)
        w.search.setText("ancien")
        QTest.qWait(100)
        self.assertEqual(w.current(), a)
        self.assertEqual(w.title.text(), "Ancien épisode")
        self.assertEqual(w.count.text().strip(), "1")
        QTest.mouseClick(w.open_btn, Qt.LeftButton)
        self.assertEqual(w.choice.path, a)
        self.assertEqual(w.choice.state.cues, SAMPLE.cues)
        self.assertEqual(w.choice.state.zoom, 4)

    def test_legacy_import_folder_search_and_bad_files(self):
        p = self.root / "Client" / "B" / "File.motiontype"
        q = self.root / "archive.motiontype"
        for path in (p, q):
            atomic(path, packed(SAMPLE.encode()))
        atomic(self.lib.prefs, packed({"recent": [(str(q), "Tunisia")]}))
        old = Library(self.lib.root)
        w = self.show(Launcher(old))
        self.assertEqual(w.current(), q)
        damaged = p.with_name("Broken.motiontype")
        damaged.write_bytes(b"broken")
        w.include(p.parent.parent)
        w.include(p.parent)
        self.assertEqual(len(documents(Library(self.lib.root))), 2)
        self.assertEqual(w.projects.count(), 2)
        w.search.setText("No matches")
        self.assertIsNone(w.current())
        self.assertTrue(w.empty.isVisible())
        w.search.setText("client")
        self.assertEqual(w.current(), p)
        w.select_path(damaged)
        self.assertIsNone(w.choice)
        self.assertTrue(w.hint.isVisible())
        w.select_path(p)
        self.assertEqual(w.choice.path, p)

    def test_actual_new_button_creates_named_empty_session(self):
        a = self.saved()
        saved = a.read_bytes()
        old = Choice.resume(self.lib)
        chooser = self.show(Launcher(self.lib, old))

        def fill():
            form = APP.activeModalWidget()
            if not isinstance(form, NewProject):
                chooser.reject()
                return
            form.name.setText("مشروع تونس")
            form.location.setText(str(self.root))
            form.ratio.setCurrentIndex(1)
            form.rate.setCurrentIndex(3)
            form.create_btn.click()

        QTimer.singleShot(50, fill)
        with patch.object(NewProject, "exec", lambda form: hidden_exec(form)):
            chooser.new_btn.click()
        choice = chooser.choice
        self.assertIsNotNone(choice)
        state = choice.activate(self.lib, old)
        self.assertEqual(
            choice.path, self.root / "مشروع تونس" / "مشروع تونس.motiontype"
        )
        self.assertEqual(
            (state.cues[0].text, state.frame, state.clips, state.assets),
            ("", 0, (), ()),
        )
        self.assertEqual((state.ratio, state.fps), (1, 60))
        self.assertEqual(Library(self.lib.root).restore(), state)
        self.assertEqual(a.read_bytes(), saved)
        self.assertEqual(len(documents(Library(self.lib.root))), 2)

    def test_collision_cancel_and_restricted_folder_names(self):
        for bad in (
            "",
            "NUL",
            "AUX.txt",
            "..",
            "../Outside",
            "May?",
            "C:/Docs",
            "name.",
            "a:b",
            "a\\b",
        ):
            self.assertFalse(valid_name(bad))
        prior = self.saved()
        data = prior.read_bytes()
        before = self.lib.session.read_bytes()
        w = self.show(NewProject(self.lib))
        w.name.setText("Old")
        folder = self.lib.drafts / "Old"
        folder.mkdir()
        other = folder / "Old.motiontype"
        other.write_bytes(b"original")
        w.create_btn.click()
        self.assertTrue(w.isVisible())
        self.assertIsNone(w.choice)
        self.assertEqual(other.read_bytes(), b"original")
        w.reject()
        self.assertEqual(prior.read_bytes(), data)
        self.assertEqual(before, self.lib.session.read_bytes())

    def test_captionkadr_preserves_project_location_and_icon(self):
        self.assertEqual(APP.applicationName(), "CaptionKadr")
        self.assertEqual(APP.applicationDisplayName(), "CaptionKadr")
        with patch("main.QStandardPaths") as paths:
            paths.writableLocation.return_value = str(self.root)
            self.assertEqual(library_root(), self.root / "MOTIONTYPE")
        self.assertEqual(
            library_root(),
            Path(
                QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)
            ).parent
            / "MOTIONTYPE",
        )
        saved = self.saved()
        original = saved.read_bytes()
        previous = Choice.resume(self.lib)
        dialog = self.show(Launcher(self.lib, previous))
        self.assertIn("CaptionKadr", dialog.windowTitle())
        self.assertEqual(dialog.findChild(QLabel, "brand").text(), "CaptionKadr")
        self.assertEqual(dialog.current(), saved)
        dialog.open_btn.click()
        state = dialog.choice.activate(self.lib, previous)
        editor = self.show(Editor(self.lib, initial=state))
        self.assertEqual(
            editor.findChild(QLabel, "brand").text().strip(), "CaptionKadr"
        )
        self.assertTrue(editor.windowTitle().endswith("CaptionKadr   11.15"))
        self.assertEqual(
            dialog.windowIcon().pixmap(64).toImage(),
            editor.windowIcon().pixmap(64).toImage(),
        )
        self.assertEqual(editor.cues, list(SAMPLE.cues))
        self.assertEqual(saved.read_bytes(), original)

    def test_startup_cancel_does_not_write_last_project(self):
        path = self.saved()
        before = self.lib.session.read_bytes(), path.read_bytes()
        with patch.object(Launcher, "exec", lambda w: w.reject()):
            self.assertIsNone(select_startup(self.lib))
        self.assertEqual(before, (self.lib.session.read_bytes(), path.read_bytes()))

    def test_resume_and_enter_older_project_through_editor(self):
        other = Choice.new(self.lib.drafts, "Cinema", 2, 24)
        saved = self.saved()
        lib = Library(self.lib.root)
        with patch.object(Launcher, "exec", lambda w: hidden_exec(w)):

            def pick():
                chooser = APP.activeModalWidget()
                if not isinstance(chooser, Launcher):
                    APP.closeAllWindows()
                    return
                QTest.keyClick(chooser.projects, Qt.Key_Return)

            QTimer.singleShot(55, pick)
            state = select_startup(lib)
        self.assertEqual(state, SAMPLE)
        self.assertEqual(lib.path, saved)
        editor = self.show(Editor(lib, initial=state))
        self.assertEqual(editor.cues, list(SAMPLE.cues))
        self.assertEqual(editor.frame, 60)
        self.assertEqual(editor.style_data, STYLES[1960])
        editor.edit.setPlainText("New text")
        with patch.object(Launcher, "exec", lambda w: hidden_exec(w)):

            def previous():
                w = APP.activeModalWidget()
                w.search.setText("Cinema")
                w.choose()

            QTimer.singleShot(50, previous)
            editor.choose_project()
        self.assertEqual(editor.library.path, other.path)
        self.assertEqual(Library.open(saved)[0].cues[1].text, "New text")
        self.assertEqual(editor.cues[0].text, "")
        self.assertEqual(editor.rate_value, 24)

    def test_choose_new_after_crash_protects_unsaved_work(self):
        saved = self.saved()
        before = saved.read_bytes()
        crash = replace(
            SAMPLE,
            zoom=8,
            cues=(replace(SAMPLE.cues[0], text="New recording"), SAMPLE.cues[1]),
        )
        self.lib.checkpoint(crash)
        lib = Library(self.lib.root)
        old = Choice.resume(lib)
        self.assertTrue(old.recovered)
        w = self.show(Launcher(lib, old))
        self.assertEqual(w.tag.text(), "Recovered")
        w.open_btn.click()
        self.assertEqual(w.choice.state, crash)
        new = Choice.new(lib.drafts, "Fresh", 0, 30)
        new.activate(lib, old)
        self.assertEqual(saved.read_bytes(), before)
        copies = list(lib.drafts.glob("Recovered-*.motiontype"))
        self.assertEqual(len(copies), 1)
        self.assertEqual(Library.open(copies[0])[0].cues, crash.cues)
        self.assertEqual(len(documents(Library(lib.root))), 3)

    def test_empty_and_all_interface_languages(self):
        for lang in LANGS:
            self.lib.language = lang
            w = Launcher(self.lib)
            with self.subTest(lang=lang):
                self.assertIsNone(w.current())
                self.assertTrue(w.open_btn.isEnabled())
                self.assertTrue(w.new_btn.text())
                self.assertEqual(
                    w.layoutDirection() == Qt.RightToLeft, lang in ("ar", "fa", "ur")
                )
            w.deleteLater()
        APP.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertFalse(self.lib.session.exists())

    def test_metadata_and_files_without_duplicates(self):
        p = self.saved()
        self.lib.record("Tunisia")
        self.assertEqual(list(documents(self.lib)), [p])
        self.assertNotIn("catalog", json.loads(p.read_bytes()))
        self.assertEqual(Choice.open(p).state, SAMPLE)


class StudioCollections(TestCase):
    def test_preset_terms_match_the_displayed_effect_and_series(self):
        t = Locale("en")

        def matches(query):
            return {i for i, s in enumerate(STYLES) if fits(s, query, "All", (), t)}

        for effect, queries in (
            ("wave", ("Wave", "Vague", "موجة")),
            ("build", ("word-by-word", "MOT A MOT", "كلمة بكلمة")),
            ("track", ("Follow dot", "point mobile", "نقطة متابعة")),
        ):
            expected = {i for i, s in enumerate(STYLES) if s["effect"] == effect}
            for query in queries:
                with self.subTest(query=query):
                    self.assertEqual(matches(query), expected)
        for query in ("3D · Liquid metal", "metal liquide", "معدن سائل"):
            self.assertEqual(
                matches(query),
                {i for i, s in enumerate(STYLES) if s["series"] == "3D · Liquid metal"},
            )
        self.assertEqual(matches("cinetique"), matches("Cinétique"))
        self.assertEqual(matches("التوهّج"), matches("التوهج"))
        self.assertEqual(len(matches("ثلاثي الأبعاد")), 1680)
        self.assertEqual(len(matches("New")), 3000)

    def test_both_search_boxes_and_live_favorites(self):
        e = Editor()
        self.addCleanup(e.close)
        b = e.browser
        g = Gallery(e)
        self.addCleanup(g.reject)
        b.star.click()
        self.assertFalse(b.empty_favorites.isHidden())
        b.star.click()
        self.assertTrue(b.empty_favorites.isHidden())
        for query in ("3D, Chrome", "3d، كروم", "Chrome 3D"):
            b.query.setText(query)
            g.query.setText(query)
            self.assertEqual(b.number.text(), "223 / 3340")
            self.assertEqual(b.number.text(), g.total.text())
        b.query.setText("Favorites")
        self.assertEqual(b.number.text(), "0 / 3340")
        g.star.click()
        self.assertEqual(b.number.text(), "1 / 3340")
        g.query.setText("Favorites")
        self.assertEqual(b.number.text(), g.total.text())
        g.star.click()
        self.assertIsNone(g.choice)
        self.assertEqual(b.number.text(), "0 / 3340")

    def test_3000_studio_presets(self):
        from motiontype.styles import DEFAULT

        counts = sections(STYLES, set())
        self.assertEqual(counts["New"], 3000)
        self.assertEqual(counts["All"], 3340)
        self.assertEqual(counts["3D"], 1680)
        self.assertEqual(counts["Original"], 5)
        self.assertEqual(len(GROUPS), 30)
        self.assertEqual(
            Counter(s["series"] for s in STYLES[340:]),
            Counter({n: 100 for n in GROUPS}),
        )
        keys = sorted(
            set(DEFAULT)
            - {
                "name",
                "series",
                "collection",
                "active",
                "color",
                "background",
                "side_color",
                "canvas",
                "outline_color",
            }
        )
        self.assertEqual(len({tuple(s[k] for k in keys) for s in STYLES}), len(STYLES))
        self.assertEqual({s["series"] for s in STYLES[340:370]}, GROUPS)
        for series in GROUPS:
            self.assertEqual(
                len({s["effect"] for s in STYLES if s["series"] == series}), 5
            )
        self.assertEqual(sum(s["depth"] > 0 for s in STYLES[340:]), 1500)
        self.assertEqual(presets(), STYLES)

    def test_filter_last_preset_apply_gallery_and_local_save(self):
        e = Editor()
        e.setAttribute(Qt.WA_DontShowOnScreen)
        e.show()
        self.addCleanup(e.close)
        e.library_tabs.setCurrentIndex(2)
        b = e.browser
        b.fresh.click()
        self.assertEqual(b.number.text(), "3000 / 3340")
        b.group.setCurrentIndex(b.group.findData("Podcast"))
        self.assertEqual(b.number.text(), "100 / 3340")
        b.query.setText(STYLES[-1]["name"])
        self.assertEqual(b.number.text(), "1 / 3340")
        item = e.effects.item(3339)
        self.assertFalse(item.isHidden())
        QTest.qWait(420)
        self.assertIn(3339, e.previews)
        b.apply(item)
        self.assertEqual(e.cues[0].look, STYLES[-1])
        g = Gallery(e)
        g.setAttribute(Qt.WA_DontShowOnScreen)
        g.show()
        g.group.setCurrentIndex(g.group.findData("3D · Liquid metal"))
        self.assertEqual(g.total.text(), "100 / 3340")
        g.query.setText(STYLES[340]["name"])
        self.assertEqual(g.total.text(), "1 / 3340")
        g.apply_style()
        g.deleteLater()
        self.assertEqual(e.cues[0].look, STYLES[340])
        self.assertIsNone(e.cues[1].look)
        self.assertEqual(Project.decode(e.snapshot().encode()).cues, tuple(e.cues))
        e.undo()
        self.assertEqual(e.cues[0].look, STYLES[-1])
        self.assertLessEqual(len(e.previews), 192)


def hidden_exec(w):
    from PySide6.QtWidgets import QDialog

    w.setAttribute(Qt.WA_DontShowOnScreen)
    QTimer.singleShot(5000, w, w.reject)
    return QDialog.exec(w)
