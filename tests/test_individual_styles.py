"""Single-caption and explicit group styles through real widgets, save and export."""

import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest

from motiontype.cues import Cue
from motiontype.export import export
from motiontype.gallery import Gallery
from motiontype.project import Library
from motiontype.render import Renderer
from motiontype.selection import ALL, GROUP, SINGLE, TRACK
from motiontype.ui import Editor, application

APP = application()


class IndividualLooks(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.open_window()
        self.initial = self.e.global_style.copy()
        self.addCleanup(self.cleanup)

    def open_window(self):
        e = self.e = Editor(Library(self.root))
        e.setAttribute(Qt.WA_DontShowOnScreen)
        e.resize(1390, 900)
        e.media.mute(True)
        e.show()
        QTest.qWait(40)

    def cleanup(self):
        self.assertTrue(self.e.close())
        self.e.deleteLater()
        QTest.qWait(50)
        APP.sendPostedEvents(None, QEvent.DeferredDelete)

    def click(self, i, mod=Qt.NoModifier, *, on_list=False):
        e = self.e
        if on_list:
            it = e.list.item(i)
            e.list.scrollToItem(it)
            QTest.mouseClick(
                e.list.viewport(),
                Qt.LeftButton,
                mod,
                e.list.visualItemRect(it).center(),
            )
        else:
            c = e.cues[i]
            QTest.mouseClick(
                e.timeline,
                Qt.LeftButton,
                mod,
                QPoint(round(e.timeline.x((c.start + c.end) / 2)), 48),
            )

    def tile(self, n):
        e = self.e
        e.library_tabs.setCurrentIndex(2)
        e.browser.group.setCurrentIndex(0)
        item = e.effects.item(n)
        self.assertFalse(item.isHidden())
        e.effects.scrollToItem(item)
        QTest.qWait(25)
        pt = e.effects.visualItemRect(item).center()
        self.assertIs(e.effects.itemAt(pt), item)
        QTest.mouseClick(e.effects.viewport(), Qt.LeftButton, Qt.NoModifier, pt)
        e.library_tabs.setCurrentIndex(0)

    def assert_choices(self, *choices):
        e = self.e
        self.assertEqual(e.global_style, self.initial)
        self.assertEqual(len(e.cues), len(choices))
        for i, n in enumerate(choices):
            wanted = e.presets[n] if n is not None else None
            self.assertEqual(e.cues[i].look, wanted)
            self.assertEqual(
                e.list.item(i).data(Qt.UserRole + 1), (wanted or self.initial)["name"]
            )
            if wanted:
                self.assertIsNot(e.cues[i].look, wanted)

    def test_first_second_first_actual_preset_clicks_and_reopen(self):
        e = self.e
        self.assertEqual(e.scope.currentIndex(), SINGLE)
        anchor = e.frame, e.timeline.offset, e.timeline.zoom
        self.tile(240)
        self.assert_choices(240, None, None)
        first = e.monitor.image
        self.click(1)
        self.assertEqual(e.style_data, self.initial)
        self.assertIn("CC 2", e.monitor.caption_hint)
        self.assertEqual(e.monitor.image, e.renderer.frame(4000))
        self.tile(245)
        self.assert_choices(240, 245, None)
        self.assertEqual(e.monitor.image, e.renderer.frame(4000))
        self.assertNotEqual(e.monitor.image, first)
        self.click(0, on_list=True)
        self.assertEqual(e.style_data, e.presets[240])
        self.assertEqual(e.effects.currentRow(), 240)
        self.assertEqual(e.monitor.image, first)
        self.assertEqual(anchor, (e.frame, e.timeline.offset, e.timeline.zoom))
        self.click(1, on_list=True)
        self.tile(258)
        self.assert_choices(240, 258, None)
        self.cleanup()
        self.open_window()
        e = self.e
        self.assert_choices(240, 258, None)
        self.assertEqual(e.scope.currentIndex(), SINGLE)
        e.select(2)
        self.tile(56)
        e.select(0)
        self.assert_choices(240, 258, 56)
        self.assertEqual(e.style_data, e.presets[240])

    def test_ruler_navigation_and_gallery_cannot_restyle_previous(self):
        e = self.e
        e.select(0)
        e.apply_preset(e.presets[240])
        t = e.timeline
        QTest.mouseClick(t, Qt.LeftButton, Qt.NoModifier, QPoint(round(t.x(4000)), 13))
        self.assertEqual(e.index, 1)
        self.assertEqual(e.scope.currentIndex(), SINGLE)
        dlg = Gallery(e)
        self.assertEqual(dlg.scope.currentIndex(), SINGLE)
        dlg.cycle.click()
        dlg.cycle.click()
        self.assertEqual(dlg.scope.currentIndex(), SINGLE)
        dlg.query.setText(e.presets[245]["name"])
        dlg.apply_style()
        dlg.deleteLater()
        self.assert_choices(240, 245, None)
        e.select(0)
        self.assertEqual(e.style_data, e.presets[240])
        e.undo()
        self.assert_choices(240, None, None)
        e.redo()
        self.assert_choices(240, 245, None)

    def test_two_disjoint_groups_independent_and_reversible(self):
        e = self.e
        e.cues = [
            Cue(n * 1100, n * 1100 + 1000, f"Line number {n + 1}") for n in range(7)
        ]
        e.refresh(0)
        self.click(0)
        self.click(2, Qt.ControlModifier)
        self.click(5, Qt.ControlModifier)
        self.tile(240)
        first = e.cues.copy()
        self.click(3, on_list=True)
        self.click(4, Qt.ShiftModifier, on_list=True)
        self.assertEqual(e.scope.currentIndex(), GROUP)
        self.tile(258)
        self.assert_choices(240, None, 240, 258, 258, 240, None)
        e.undo()
        self.assertEqual(e.cues, first)
        self.assertEqual(e.picked, {3, 4})
        e.redo()
        self.click(2)
        self.tile(245)
        self.assert_choices(240, None, 245, 258, 258, 240, None)
        self.assertIsNot(e.cues[3].look, e.cues[4].look)
        e.select(4)
        e.controls["size"].setValue(126)
        self.assertEqual(e.cues[4].look["size"], 126)
        self.assertEqual(e.cues[3].look, e.presets[258])
        self.assertTrue(e.commit())
        self.assertEqual(list(Library.open(e.library.path)[0].cues), e.cues)

    def test_all_manual_picks_do_not_change_default_for_added_caption(self):
        e = self.e
        self.click(0)
        self.click(2, Qt.ShiftModifier)
        self.assertEqual(e.scope.currentIndex(), GROUP)
        e.apply_preset(e.presets[125])
        self.assert_choices(125, 125, 125)
        e.add_cue()
        self.assertEqual(e.scope.currentIndex(), SINGLE)
        self.assert_choices(125, 125, 125, None)
        e.apply_preset(e.presets[129])
        self.assert_choices(125, 125, 125, 129)
        e.select_all_captions()
        self.assertEqual(e.scope.currentIndex(), ALL)
        e.apply_preset(e.presets[240])
        self.assertEqual(e.global_style, e.presets[240])
        self.click(2)
        self.assertEqual(e.scope.currentIndex(), SINGLE)
        e.apply_preset(e.presets[124])
        self.assertEqual(e.global_style, e.presets[240])
        self.assertEqual([c.look for c in e.cues], [None, None, e.presets[124], None])

    def test_old_track_mode_template_and_use_track_reset(self):
        e = self.e
        legacy = replace(e.snapshot(), local=False)
        e.restore(legacy)
        self.assertEqual(e.scope.currentIndex(), SINGLE)
        e.apply_preset(e.presets[243])
        self.assert_choices(243, None, None)
        e.unlink()
        self.assertEqual(e.scope.currentIndex(), SINGLE)
        e.apply_preset(e.presets[240])
        self.assert_choices(240, None, None)
        e.scope.setCurrentIndex(TRACK)
        e.apply_preset(e.presets[258])
        self.assertEqual(e.global_style, e.presets[258])
        self.assertEqual(e.cues[0].look, e.presets[240])
        e.select(1)
        self.assertEqual(e.scope.currentIndex(), SINGLE)
        e.new_cut()
        e.add_template(1)
        style = e.cues[0].look.copy()
        e.add_cue()
        self.assertEqual(e.global_style, self.initial)
        self.assertEqual(e.cues[0].look, style)
        self.assertIsNone(e.cues[1].look)

    def test_hover_and_playback_restore_the_right_caption(self):
        e = self.e
        self.click(2)
        e.apply_preset(e.presets[240])
        selected = e.monitor.image
        e.try_style(e.effects.item(247))
        e.show_audition()
        e.finish_audition()
        self.assertEqual(e.monitor.image, selected)
        self.assertIn("CC 3", e.monitor.caption_hint)
        e.begin_drag()
        e.move_text(20, -10)
        e.end_drag()
        self.assertEqual(e.cues[2].look["x"], e.presets[240]["x"] + 20)
        self.assertIsNone(e.cues[0].look)
        e.play()
        self.assertFalse(e.monitor.caption_hint)
        e.stop()
        self.assertEqual(e.monitor.image, e.renderer.frame(e.timeline.ms))
        self.assertEqual(e.frame, 24)
        e.select(1)
        e.apply_preset(e.presets[245])
        self.assertIsNone(e.cues[0].look)
        self.assertEqual(e.cues[2].look["name"], e.presets[240]["name"])

    def test_independent_png_exports_use_saved_styles(self):
        e = self.e
        e.cues = [Cue(n * 1000, (n + 1) * 1000, "Same words") for n in range(3)]
        e.refresh(0)
        e.apply_preset(e.presets[240])
        e.select(1)
        e.apply_preset(e.presets[245])
        e.select(0)
        self.assertTrue(e.commit())
        state = Library.open(e.library.path)[0]
        out = self.root / "Rendered"
        size = (640, 360)
        export(out, "png", state.cues, state.style, size, 30)
        frames = []
        for i, n in enumerate([240, 245, None]):
            frame = QImage(str(out / f"frame_{i * 30 + 15:06d}.png")).convertToFormat(
                QImage.Format_RGBA8888
            )
            self.assertFalse(frame.isNull())
            expected = Renderer(
                [Cue(0, 1000, "Same words")],
                e.presets[n] if n is not None else self.initial,
                size,
            ).frame(500)
            self.assertEqual(frame, expected)
            frames.append(frame)
        self.assertNotEqual(frames[0], frames[1])
        self.assertNotEqual(frames[0], frames[2])
