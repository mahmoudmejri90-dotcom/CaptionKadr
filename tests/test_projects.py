import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QImage
from PySide6.QtTest import QSignalSpy, QTest

from motiontype.cues import Cue, parse_vtt, parse_words
from motiontype.editing import divide, find_changes, merge, problems, shift, trim
from motiontype.export import export, subtitle
from motiontype.i18n import LABELS, LANGS
from motiontype.project import Library, Project, atomic
from motiontype.render import Renderer
from motiontype.styles import presets
from motiontype.translate import (
    FREE_HOST,
    Translation,
    TranslationError,
    post,
    translate,
)
from motiontype.ui import SAMPLE, Editor, application

app = application()
ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "words.json"
CUES = parse_words(EXAMPLE.read_text(encoding="utf8"))
LOOK = presets()[1]
DEFAULT = Project(tuple(CUES), LOOK)


class Files(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.lib = Library(self.root)
        self.lib.restore()

    def test_project_roundtrip(self):
        styled = replace(CUES[1], look=presets()[4])
        state = Project(
            (CUES[0], styled, Cue(5200, 6000, "")),
            LOOK,
            1,
            94,
            2,
            60,
            "ass",
            "Reels",
            False,
            True,
            8,
            True,
            False,
            "Café في تونس",
        )
        self.lib.save(state)
        self.lib.checkpoint(state, clean=True)
        other = Library(self.root)
        self.assertEqual(other.restore(), state)
        self.assertFalse(other.recovered)
        self.assertEqual(other.recent[0][0], self.lib.path)
        self.assertEqual(Library.open(self.lib.path)[0], state)

    def test_previous_snapshot_fallback(self):
        self.lib.checkpoint(DEFAULT)
        self.lib.checkpoint(replace(DEFAULT, zoom=2))
        self.lib.session.write_bytes(b"{broken")
        other = Library(self.root)
        self.assertEqual(other.restore(), DEFAULT)
        self.assertTrue(other.recovered)

    def test_atomic_failure_and_modified_file_conflict(self):
        self.lib.save(DEFAULT)
        before = self.lib.path.read_bytes()
        with (
            patch("motiontype.project.os.replace", side_effect=OSError("disk error")),
            self.assertRaises(OSError),
        ):
            atomic(self.lib.path, b"partial")
        self.assertEqual(before, self.lib.path.read_bytes())
        self.lib.path.write_text("edited elsewhere", encoding="utf8")
        with self.assertRaises(OSError):
            self.lib.save(DEFAULT)
        self.assertEqual(self.lib.path.read_text(), "edited elsewhere")

    def test_invalid_project_rejected(self):
        for mods in (
            {"schema": "other"},
            {"fps": 0},
            {"index": -3},
            {"cues": []},
            {"guide": "missing"},
            {"style": {}},
            {
                "cues": [
                    {
                        "start": 0,
                        "end": 400,
                        "text": "hi",
                        "words": [{"text": "hi", "start": 3, "end": 600}],
                    }
                ]
            },
        ):
            with self.subTest(changes=mods), self.assertRaises(ValueError):
                Project.decode(DEFAULT.encode() | mods)

    def test_recent_limit(self):
        for i in range(14):
            self.lib.assign()
            self.lib.save(replace(DEFAULT, title=str(i)))
        self.assertEqual(len(Library(self.root).recent), 12)
        self.assertEqual(self.lib.recent[0][1], "13")

    def test_preserve_external_file_if_recovery_conflict(self):
        self.lib.save(DEFAULT)
        self.lib.checkpoint(replace(DEFAULT, zoom=4))
        atomic(
            self.lib.path,
            json.dumps(replace(DEFAULT, title="New version").encode()).encode(),
        )
        other = Library(self.root)
        self.assertEqual(other.restore().zoom, 4)
        self.assertNotEqual(other.path, self.lib.path)


class Tools(unittest.TestCase):
    def test_webvtt_plain_text_roundtrip(self):
        original = "WEBVTT\n\nNOTE Test\n\nA\n00:01.245 --> 00:03.900 align:center\n<v Lynn>One &amp; &lt;two&gt;?\n\n00:04.200 --> 00:05.200\n<i>نعم!</i>\n"
        cues = [Cue(1245, 3900, "One & <two>?"), Cue(4200, 5200, "نعم!")]
        self.assertEqual(parse_vtt(original), cues)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.vtt"
            export(path, "vtt", cues, LOOK, (1920, 1080), 30)
            self.assertEqual(path.read_bytes().splitlines()[0], b"WEBVTT")
            self.assertEqual(parse_vtt(path.read_text(encoding="utf8")), cues)
        for data in (
            "INVALID",
            "WEBVTT\n\n00:00.002 --> \nX",
            original.replace("04.200", "01.250"),
        ):
            with self.assertRaises(ValueError):
                parse_vtt(data)

    def test_trim_clamps_gaps_and_rolls_shared_edges(self):
        self.assertEqual(trim(SAMPLE, 1, True, 2400), SAMPLE)
        self.assertEqual(trim(SAMPLE, 0, False, 4200), SAMPLE)
        cues = trim(SAMPLE, 0, False, 4100, True)
        self.assertEqual((cues[0].end, cues[1].start), (4100, 4100))
        self.assertEqual(trim(cues, 1, True, 3000, True), SAMPLE)
        self.assertEqual(trim(CUES, 0, True, 0)[0].exact, CUES[0].exact)
        self.assertFalse(trim(CUES, 0, False, 450)[0].exact)

    def test_split_merge_and_shift_keep_exact_times(self):
        a, b = divide(CUES[0], 570)
        self.assertEqual(a.end, 580)
        self.assertEqual(merge(a, b), CUES[0])
        shifted = shift([a, b], 270)
        self.assertEqual(shifted[1].exact[0].start, 850)
        with self.assertRaises(ValueError):
            shift(CUES, -500)
        with self.assertRaises(ValueError):
            shift([a, b], -250, 1)

    def test_find_replace_and_checks(self):
        result, count = find_changes(SAMPLE, "frame", r"A\B")
        self.assertEqual(count, 1)
        self.assertIn(r"A\B", result[0].text)
        self.assertIn("Fast", problems(Cue(0, 400, "Too much to read"), LOOK, 30))
        self.assertIn("Empty", problems(Cue(0, 100, ""), LOOK, 30))
        self.assertIn("Short", problems(Cue(0, 10, "A"), LOOK, 30))
        self.assertEqual(problems(SAMPLE[0], LOOK, 30), [])

    def test_multistyle_render_and_export(self):
        with TemporaryDirectory() as d:
            local = presets()[4] | {"size": 142, "y": 30}
            cues = [Cue(0, 200, "Text"), Cue(200, 400, "Text", look=local)]
            frames = Path(d) / "png"
            export(frames, "png", cues, LOOK, (1080, 1080), 30)
            image = QImage(str(frames / "frame_000009.png")).convertToFormat(
                QImage.Format_RGBA8888
            )
            expected = Renderer([Cue(0, 200, "Text")], local, (1080, 1080)).frame(100)
            self.assertEqual(image, expected)
            self.assertNotEqual(Renderer(cues, LOOK, (1080, 1080)).frame(100), image)

    def test_ass_applies_and_reuses_local_styles(self):
        local = presets()[4] | {"size": 142, "y": 30}
        cues = [
            SAMPLE[0],
            replace(SAMPLE[1], look=local),
            replace(SAMPLE[2], look=local),
        ]
        script = subtitle(cues, LOOK, (1920, 1080), "ass")
        self.assertEqual(script.count("Style: "), 2)
        self.assertEqual(script.count(",Local2,,"), 2)
        self.assertIn(",Default,,", script)
        self.assertEqual(script.count(r"\pos(960,324)"), 2)

    def test_translation_chunk_and_punctuation(self):
        def stub(service, data, key):
            return {
                "translations": [
                    {"text": s + "." if i == 0 else s}
                    for i, s in enumerate(data["text"])
                ]
            }

        events = []
        output = translate(
            ["Bonjour"] * 42, 1, "auto", "de", "", events.append, lambda: False, stub
        )
        self.assertEqual(events, [40, 42])
        self.assertEqual(output, ["Bonjour"] * 42)

    def test_offline_translation_and_cancellation(self):
        def stub(service, data, key):
            return {"translatedText": ["سلام", "مرحبا!"]}

        output = translate(
            ["Hi", "Hi!"], 0, "en", "ar", "", lambda _: None, lambda: False, stub
        )
        self.assertEqual(output, ["سلام", "مرحبا!"])
        self.assertFalse(
            translate(["Hi"], 0, "en", "fr", "", lambda _: None, lambda: True, stub)
        )
        with self.assertRaises(TranslationError):
            translate(["Hi"], 0, "en", "fr", "", lambda _: None, lambda: False, stub)

    def test_fixed_provider_no_redirect_no_echo(self):
        with patch("motiontype.translate.http.client.HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value.status = 302
            with self.assertRaises(TranslationError) as err:
                post(1, {"text": ["Hello"]}, "fake-secret")
            self.assertNotIn("fake-secret", str(err.exception))
            self.assertEqual(conn.call_args.args[0], FREE_HOST)
            req = conn.return_value.request.call_args.args
            self.assertEqual(req[1], "/v2/translate")
            self.assertNotIn(b"fake-secret", req[2])
            self.assertEqual(req[3]["Authorization"], "DeepL-Auth-Key fake-secret")
            self.assertEqual(conn.call_count, 1)


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.e = Editor(Library(self.root))
        self.addCleanup(self.close)
        self.e.resize(1100, 690)
        self.e.ensurePolished()
        self.e.grab()

    def close(self):
        self.e.close()
        self.e.deleteLater()
        app.processEvents()

    def test_shortcuts_in_text_and_number_field(self):
        e = self.e
        e.edit.selectAll()
        QTest.keyClicks(e.edit, "hello")
        self.assertEqual(e.cues[0].text, "hello")
        QTest.keyClick(e.edit, Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual(e.cues, SAMPLE)
        QTest.keyClick(e.edit, Qt.Key_Y, Qt.ControlModifier)
        self.assertEqual(e.cues[0].text, "hello")
        original = e.controls["size"].value()
        e.controls["size"].setValue(132)
        QTest.keyClick(e.controls["size"], Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual(e.controls["size"].value(), original)
        QTest.keyClick(
            e.controls["size"], Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier
        )
        self.assertEqual(e.controls["size"].value(), 132)
        e.undo()
        e.add_cue()
        self.assertFalse(e.redo_stack)

    def test_scope_copy_paste_and_project_undo(self):
        e = self.e
        e.scope.setCurrentIndex(1)
        e.set_value("size", 162)
        e.copy_style()
        e.select(1)
        self.assertNotEqual(e.style_data["size"], 162)
        e.paste_style()
        self.assertEqual(e.cues[1].look["size"], 162)
        self.assertIsNone(e.cues[2].look)
        e.undo()
        self.assertIsNone(e.cues[1].look)
        e.redo()
        self.assertEqual(e.cues[1].look["size"], 162)
        e.unlink()
        self.assertIsNone(e.cues[1].look)
        e.rate.setCurrentIndex(3)
        e.ratio.setCurrentIndex(1)
        e.undo()
        self.assertEqual(e.resolution, (1920, 1080))
        e.undo()
        self.assertEqual(e.fps, 30)

    def test_save_as_name_survives_history(self):
        e = self.e
        e.edit.setPlainText("A new opening")
        self.assertTrue(e.commit(self.root / "Stories.motiontype"))
        for operation in (e.undo, e.redo):
            operation()
            self.assertEqual(e.title, "Stories")
            self.assertEqual(e.library.path.stem, "Stories")

    def test_typed_size_on_close(self):
        e = self.e
        e.setAttribute(Qt.WA_DontShowOnScreen)
        e.show()
        app.processEvents()
        size = e.controls["size"]
        size.setFocus()
        size.selectAll()
        QTest.keyClicks(size, "124")
        self.assertTrue(e.close())
        saved = Library(self.root).restore()
        self.assertEqual(saved.cues[0].look["size"], 124)
        self.assertIsNone(saved.cues[1].look)
        self.assertNotEqual(saved.style["size"], 124)

    def test_autosave_and_clean_exit(self):
        e = self.e
        self.assertEqual(e.autosave.interval(), 30000)
        e.load_path(EXAMPLE)
        e.rate.setCurrentIndex(3)
        e.guides.setCurrentIndex(2)
        e.select(1)
        e.alpha.setChecked(False)
        e.zoom(4)
        e.auto_commit()
        self.assertTrue(e.library.path.exists())
        self.assertFalse(e.dirty)
        e.edit.setPlainText("Dernière modification")
        state = e.snapshot()
        self.assertTrue(e.close())
        lib = Library(self.root)
        self.assertEqual(lib.restore(), state)
        self.assertFalse(lib.recovered)

    def test_typing_does_not_postpone_recovery_or_rewrite_idle_snapshots(self):
        e = self.e
        self.assertTrue(e.commit())
        original = e.library.path.read_bytes()
        timer = e.recovery_timer
        self.assertTrue(timer.isSingleShot())
        timer.setInterval(150)
        ticks = QSignalSpy(timer.timeout)
        e.edit.setPlainText("First edit")
        self.assertTrue(timer.isActive())
        pending = timer.timerId()
        # Restarting a QTimer allocates a new id and pushes its deadline back.
        e.edit.setPlainText("Next edit")
        self.assertEqual(timer.timerId(), pending)
        with patch.object(e.library, "checkpoint", wraps=e.library.checkpoint) as save:
            self.assertTrue(ticks.wait(3000))
            QTest.qWait(200)
            save.assert_called_once()
            self.assertFalse(timer.isActive())
            lib = Library(self.root)
            self.assertEqual(lib.restore(), e.snapshot())
            self.assertTrue(lib.recovered)
            self.assertTrue(e.dirty)
            self.assertEqual(e.library.path.read_bytes(), original)
            e.edit.setPlainText("One more edit")
            self.assertTrue(timer.isActive())
            self.assertTrue(ticks.wait(3000))
            self.assertEqual(save.call_count, 2)
            self.assertEqual(Library(self.root).restore(), e.snapshot())
            e.edit.setPlainText("Final edit")
            self.assertTrue(timer.isActive())
            e.auto_commit()
            self.assertFalse(timer.isActive())
            self.assertEqual(Library.open(e.library.path)[0], e.snapshot())

    def test_lost_session_restored_and_new_project(self):
        e = self.e
        e.edit.setPlainText("حكاية")
        e.checkpoint()
        lib = Library(self.root)
        state = lib.restore()
        self.assertEqual(state.cues[0].text, "حكاية")
        self.assertTrue(lib.recovered)
        e.new_cut()
        self.assertEqual(e.cues[0].text, "")
        e.load_path(e.library.recent[0][0])
        self.assertEqual(e.cues[0].text, "حكاية")

    def test_drag_drop(self):
        e = self.e
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(EXAMPLE))])
        drag = QDragEnterEvent(
            QPoint(3, 7), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier
        )
        e.dragEnterEvent(drag)
        self.assertTrue(drag.isAccepted())
        drop = QDropEvent(
            QPointF(3, 7), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier
        )
        e.dropEvent(drop)
        self.assertTrue(e.cues[0].exact)
        e.undo()
        self.assertEqual(e.cues, SAMPLE)

    def test_preview_modes_restore_and_leave_buffer_unchanged(self):
        e = self.e
        original = e.monitor.image
        self.assertTrue(e.scenery.isChecked())
        e.alpha.click()
        self.assertTrue(e.monitor.checker)
        self.assertFalse(e.monitor.landscape)
        e.alpha.click()
        self.assertFalse(e.monitor.checker)
        self.assertFalse(e.monitor.landscape)
        e.scenery.click()
        e.change_language(1)
        self.assertTrue(e.monitor.landscape)
        self.assertFalse(e.monitor.checker)
        self.assertEqual(original, e.monitor.image)
        e.commit()
        self.assertTrue(Library(self.root).restore().scene)

    def test_preview_reference_never_baked_into_export(self):
        e = self.e
        img = QImage(50, 50, QImage.Format_RGB32)
        img.fill(Qt.red)
        name = self.root / "reference.png"
        self.assertTrue(img.save(str(name)))
        before = e.snapshot()
        preview = e.monitor.grab().toImage()
        e.load_path(name)
        self.assertTrue(e.photo_btn.isChecked())
        self.assertFalse(e.alpha.isEnabled())
        self.assertNotEqual(e.monitor.grab().toImage(), preview)
        self.assertEqual(e.snapshot(), before)
        self.assertEqual(e.monitor.image.pixelColor(0, 0).alpha(), 0)
        e.commit()
        self.assertNotIn(b"reference.png", e.library.session.read_bytes())
        e.photo_btn.click()
        self.assertIsNone(e.monitor.plate)
        self.assertTrue(e.alpha.isEnabled())

    def test_mouse_trim_undo_and_alt_roll(self):
        e = self.e
        t = e.timeline
        boundary = round(9 + (t.width() - 18) / 3) - 4
        left = QPoint(boundary, 52)
        QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, left)
        QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, left - QPoint(50, 0))
        self.assertLess(e.cues[0].end, 3000)
        self.assertEqual(e.cues[1].start, 3000)
        self.assertEqual(len(e.undo_stack), 1)
        e.undo()
        self.assertEqual(e.cues, SAMPLE)
        QTest.mousePress(t, Qt.LeftButton, Qt.AltModifier, left)
        QTest.mouseRelease(t, Qt.LeftButton, Qt.AltModifier, left + QPoint(50, 0))
        self.assertGreater(e.cues[0].end, 3000)
        self.assertEqual(e.cues[0].end, e.cues[1].start)

    def test_full_preview_and_save_frame(self):
        e = self.e
        e.setAttribute(Qt.WA_DontShowOnScreen)
        e.show()
        e.full_preview()
        self.assertTrue(e.focus_mode)
        self.assertTrue(all(w.isHidden() for w in e.panes))
        QTest.keyClick(e, Qt.Key_Escape)
        self.assertFalse(e.focus_mode)
        self.assertFalse(any(w.isHidden() for w in e.panes))
        path = self.root / "title.png"
        e.plate = QImage(100, 100, QImage.Format_RGB32)
        e.plate.fill(Qt.white)
        e.monitor.plate = e.plate
        e.guides.setCurrentIndex(2)
        with patch.object(e, "pick_path", return_value=path):
            e.save_frame()
        out = QImage(str(path)).convertToFormat(e.monitor.image.format())
        self.assertEqual(out, e.monitor.image)
        self.assertEqual(out.pixelColor(0, 0).alpha(), 0)

    def test_guides_zoom_and_drag_preview(self):
        e = self.e
        image = e.monitor.image
        e.guides.setCurrentIndex(1)
        self.assertEqual(e.monitor.guide, "Reels")
        self.assertEqual(image, e.monitor.image)
        e.zoom(8, 0.5)
        self.assertEqual(e.timeline.zoom, 8)
        e.pan(100000)
        self.assertAlmostEqual(e.timeline.offset, 7875.0)
        e.begin_drag()
        e.move_text(50, -10)
        e.move_text(75, -15)
        e.end_drag()
        self.assertNotEqual(image, e.monitor.image)
        self.assertEqual(len(e.undo_stack), 1)
        e.undo()
        self.assertEqual(image, e.monitor.image)

    def test_ui_languages_do_not_edit_content(self):
        e = self.e
        e.edit.setPlainText("A · ع · É")
        before = e.snapshot()
        for i, code in enumerate(LANGS):
            e.change_language(i)
            self.assertEqual(e.snapshot(), before)
            self.assertEqual(e.trx.code, code)
            self.assertEqual(
                e.layoutDirection() == Qt.RightToLeft, code in ("ar", "ur", "fa")
            )
            self.assertEqual(e.export_button.text(), LABELS["Export"][i])
            self.assertEqual(e.tabs.tabText(2), LABELS["Motion"][i])
            app.processEvents()
        self.assertEqual(Library(self.root).language, "ko")
        self.assertEqual(len(e.undo_stack), 1)
        e.undo()
        self.assertEqual(e.cues, SAMPLE)

    def test_translation_preview_no_credentials_saved(self):
        e = self.e
        d = Translation(e)
        d.service.setCurrentIndex(1)
        d.key.setText("FAKE-KEY")
        d.scope.setCurrentIndex(1)
        e.commit()
        self.assertNotIn(b"FAKE-KEY", e.library.path.read_bytes())
        self.assertNotIn(b"FAKE-KEY", e.library.session.read_bytes())
        with patch("motiontype.translate.translate", return_value=["Une histoire"]):
            d.begin()
            self.assertTrue(d.worker.wait(3000))
            app.processEvents()
            self.assertEqual(e.cues, SAMPLE)
            self.assertTrue(d.apply_button.isEnabled())
            d.apply_result()
        self.assertEqual(e.cues[0].text, "Une histoire")
        self.assertEqual(e.cues[0].end, SAMPLE[0].end)
        e.undo()
        self.assertEqual(e.cues, SAMPLE)
        d.deleteLater()
