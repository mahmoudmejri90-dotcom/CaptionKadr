"""Selection and scrubbing against the real editor. No user media or preferences."""

import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest

from motiontype.cues import Cue, Word
from motiontype.gallery import Gallery
from motiontype.project import Library
from motiontype.scrub import ScrubSpin
from motiontype.selection import ALL, GROUP, SINGLE
from motiontype.syncops import move_selection
from motiontype.ui import Editor, application

APP = application()
CTRL = Qt.ControlModifier
SHIFT = Qt.ShiftModifier


class Selected(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        e = self.e = Editor(Library(Path(self.tmp.name)))
        e.setAttribute(Qt.WA_DontShowOnScreen)
        e.resize(1420, 945)
        e.show()
        self.addCleanup(self.close)
        self.rows = [
            Cue(
                i * 1400 + 75,
                i * 1400 + 1175,
                "word " + str(i),
                (
                    Word("word", i * 1400 + 75, i * 1400 + 680),
                    Word(str(i), i * 1400 + 700, i * 1400 + 1120),
                ),
            )
            for i in range(7)
        ]
        e.cues = self.rows.copy()
        e.refresh(0)
        QTest.qWait(70)

    def close(self):
        self.e.close()
        self.e.deleteLater()
        QTest.qWait(70)
        APP.sendPostedEvents(None, QEvent.DeferredDelete)

    def click(self, i, mods=Qt.NoModifier, lane=False):
        e = self.e
        if lane:
            t = e.timeline
            QTest.mouseClick(
                t, Qt.LeftButton, mods, QPoint(round(t.x(e.cues[i].start + 450)), 41)
            )
        else:
            it = e.list.item(i)
            e.list.scrollToItem(it)
            QTest.mouseClick(
                e.list.viewport(),
                Qt.LeftButton,
                mods,
                e.list.visualItemRect(it).center(),
            )

    def check(self, *ids):
        e = self.e
        self.assertEqual(e.picked, set(ids))
        self.assertEqual(e.timeline.picked, e.picked)
        self.assertEqual({e.list.row(it) for it in e.list.selectedItems()}, set(ids))
        self.assertIn(e.index, e.picked)
        self.assertEqual(e.list.currentRow(), e.index)

    def test_list_timeline_keyboard_and_escape(self):
        e = self.e
        self.click(1)
        self.assertEqual(e.scope.currentIndex(), SINGLE)
        self.click(4, CTRL)
        self.check(1, 4)
        self.click(5, CTRL, True)
        self.check(1, 4, 5)
        self.click(4, CTRL)
        self.check(1, 5)
        self.click(3, SHIFT, True)
        self.check(3, 4, 5)
        self.click(1, CTRL | SHIFT)
        self.check(1, 2, 3, 4, 5)
        QTest.keyClick(e.list, Qt.Key_A, CTRL)
        self.check(*range(7))
        QTest.keyClick(e.list, Qt.Key_Escape)
        self.check(e.index)
        self.click(2, lane=True)
        QTest.keyClick(e.timeline, Qt.Key_A, CTRL)
        self.check(*range(7))
        self.click(2, lane=True)
        self.check(2)
        QTest.keyClick(e.edit, Qt.Key_A, CTRL)
        self.assertEqual(e.edit.textCursor().selectedText(), "word 2")
        self.check(2)
        e.all_button.click()
        self.check(*range(7))
        e.all_button.click()
        self.check(2)

    def test_selective_looks_drop_and_copy(self):
        e = self.e
        shared = e.global_style
        self.click(0)
        self.click(3, CTRL)
        self.click(6, CTRL)
        e.browser.apply(e.effects.item(240))
        e.copy_style()
        self.click(1, lane=True)
        self.click(2, SHIFT, True)
        e.drop_look(2, 268)
        self.assertEqual(
            [c.look and c.look["name"] for c in e.cues],
            [
                "Northern Gate",
                e.presets[268]["name"],
                e.presets[268]["name"],
                "Northern Gate",
                None,
                None,
                "Northern Gate",
            ],
        )
        self.assertEqual(shared, e.global_style)
        self.assertEqual([replace(c, look=None) for c in e.cues], self.rows)
        self.click(0)
        e.select_same()
        self.check(0, 3, 6)
        self.click(4, lane=True)
        self.click(5, CTRL, True)
        e.paste_style()
        before = e.cues.copy()
        self.assertEqual(e.cues[5].look, e.cues[6].look)
        e.select_all_captions()
        e.apply_preset(e.presets[240])
        self.assertTrue(all(c.look is None for c in e.cues))
        self.assertEqual(e.global_style, e.presets[240])
        e.undo()
        self.assertEqual(e.cues, before)
        self.check(*range(7))
        e.redo()
        self.assertEqual(e.global_style, e.presets[240])
        e.undo()
        self.assertTrue(e.commit())
        self.assertEqual(list(Library.open(e.library.path)[0].cues), before)

    def test_selection_in_gallery_keep_positions(self):
        e = self.e
        e.cues[3] = replace(e.cues[3], look=e.presets[20] | {"x": 101})
        e.refresh(0)
        self.click(1)
        self.click(3, CTRL)
        dlg = Gallery(e)
        self.assertEqual(dlg.scope.currentIndex(), GROUP)
        dlg.query.setText("Northern Gate")
        dlg.keep.setChecked(True)
        dlg.apply_style()
        dlg.deleteLater()
        self.assertEqual(e.cues[3].look["x"], 101)
        self.assertEqual(e.cues[1].look["x"], e.global_style["x"])
        self.assertEqual(e.cues[3].look["name"], "Northern Gate")
        self.assertIsNone(e.cues[0].look)
        e.undo()
        self.check(1, 3)
        self.assertIsNone(e.cues[1].look)
        e.change_language(1)
        self.check(1, 3)
        e.change_language(2)
        self.check(1, 3)
        self.assertEqual(e.scope.currentIndex(), GROUP)

    def test_mixed_properties_undo_delete_and_reopen(self):
        e = self.e
        e.cues[0] = replace(self.rows[0], look=e.presets[214])
        e.cues[4] = replace(self.rows[4], look=e.presets[260])
        e.refresh(0)
        self.click(0)
        self.click(4, CTRL)
        before = e.cues.copy()
        e.controls["size"].setValue(156)
        self.assertEqual(e.cues[0].look, before[0].look | {"size": 156})
        self.assertEqual(e.cues[4].look, before[4].look | {"size": 156})
        self.assertEqual(e.cues[3], before[3])
        e.undo()
        self.check(0, 4)
        self.assertEqual(e.cues, before)
        QTest.keyClick(e.list, Qt.Key_Delete)
        self.assertEqual(e.cues, before[1:4] + before[5:])
        e.undo()
        self.check(0, 4)
        self.assertEqual(e.cues, before)
        e.all_button.click()
        e.controls["size"].setValue(193)
        self.assertEqual(e.cues[4].look["name"], before[4].look["name"])
        self.assertEqual(e.global_style["size"], 193)
        self.assertEqual(e.cues[0].look["size"], 193)
        e.select(4)
        e.style_everywhere()
        self.assertEqual(e.global_style["name"], before[4].look["name"])
        self.assertTrue(all(not c.look for c in e.cues))

    def test_group_move_and_nudge(self):
        e = self.e
        self.click(1, lane=True)
        self.click(4, CTRL, True)
        self.check(1, 4)
        t = e.timeline
        QTest.keyClick(t, Qt.Key_Right, CTRL)
        self.assertEqual(e.cues, move_selection(self.rows, {1, 4}, 1))
        self.check(1, 4)
        a = QPoint(round(t.x(6100)), 43)
        b = a + QPoint(15, 0)
        QTest.mousePress(t, Qt.LeftButton, CTRL, a)
        QTest.mouseRelease(t, Qt.LeftButton, CTRL, b)
        self.check(1, 4)
        delta = e.cues[1].start - self.rows[1].start
        self.assertGreater(delta, 60)
        self.assertEqual(e.cues, move_selection(self.rows, {1, 4}, delta))
        self.assertEqual(e.cues[4].exact[1].start - self.rows[4].exact[1].start, delta)
        e.undo()
        e.undo()
        self.assertEqual(e.cues, self.rows)
        self.check(1, 4)

    def drag_field(self, field, dx, mods=Qt.NoModifier, hold=False, cancel=False):
        self.assertIsInstance(field, ScrubSpin)
        q = field.lineEdit()
        a = q.rect().center()
        QTest.mousePress(q, Qt.LeftButton, mods, a)
        if hold:
            QTest.qWait(230)
        for off in [dx // 2, dx]:
            b = a + QPoint(off, 0)
            event = QMouseEvent(
                QEvent.MouseMove,
                QPointF(b),
                QPointF(q.mapToGlobal(b)),
                Qt.NoButton,
                Qt.LeftButton,
                mods,
            )
            APP.sendEvent(q, event)
        if cancel:
            QTest.keyClick(field, Qt.Key_Escape)
        QTest.mouseRelease(q, Qt.LeftButton, mods, b)

    def test_hold_drag_one_undo_and_typing(self):
        e = self.e
        self.click(0)
        self.click(2, CTRL)
        e.tabs.setCurrentIndex(3)
        w = e.controls["depth"]
        self.assertTrue(w.isVisible())
        before = w.value()
        self.drag_field(w, 21, hold=True)
        self.assertEqual(w.value(), before + 21)
        self.assertEqual(e.cues[2].look["depth"], before + 21)
        self.assertEqual(e.cues[0].look["depth"], before + 21)
        self.assertIsNone(e.cues[1].look)
        self.assertEqual(len(e.undo_stack), 1)
        self.drag_field(w, -10)
        self.assertEqual(w.value(), before + 11)
        e.undo()
        self.assertEqual(w.value(), before + 21)
        e.undo()
        self.assertEqual(w.value(), before)
        self.assertEqual(self.rows, e.cues)
        self.check(0, 2)
        w.setFocus()
        w.selectAll()
        QTest.keyClicks(w, "32")
        QTest.keyClick(w, Qt.Key_Return)
        self.assertEqual(e.cues[2].look["depth"], 32)
        self.assertEqual(e.cues[0].look["depth"], 32)
        e.undo()
        self.assertEqual(self.rows, e.cues)

    def test_scrub_speed_cancel_and_rtl(self):
        e = self.e
        e.select_all_captions()
        e.tabs.setCurrentIndex(3)
        w = e.controls["travel_z"]
        original = w.value()
        self.drag_field(w, 20, SHIFT)
        self.assertEqual(w.value(), original + 20)
        self.drag_field(w, 10, CTRL)
        self.assertEqual(w.value(), original + 270)
        before = e.snapshot()
        self.drag_field(w, -39, cancel=True)
        self.assertEqual(before, e.snapshot())
        self.assertEqual(len(e.undo_stack), 2)
        self.check(*range(7))
        e.change_language(1)
        w = e.controls["swing_y"]
        original = w.value()
        self.drag_field(w, 18)
        self.assertEqual(w.value(), original + 18)
        self.assertEqual(e.global_style["swing_y"], w.value())
        self.drag_field(w, 450)
        self.assertEqual(w.value(), 90)

    def test_choose_several_styles_in_order(self):
        e = self.e
        e.cues[3] = Cue(4310, 4950, "")
        e.refresh(1)
        self.click(1)
        self.click(5, SHIFT)
        baseline = e.cues.copy()
        g = Gallery(e)
        g.setAttribute(Qt.WA_DontShowOnScreen)
        g.show()
        g.cycle.click()
        self.assertFalse(g.apply_btn.isEnabled())
        ids = [343, 345, 341]
        g.group.setCurrentIndex(g.group.findData("New"))
        QTest.qWait(120)
        for i in ids:
            item = g.tiles.item(i)
            g.tiles.scrollToItem(item)
            QTest.mouseClick(
                g.tiles.viewport(),
                Qt.LeftButton,
                Qt.NoModifier,
                g.tiles.visualItemRect(item).center(),
            )
        self.assertEqual(g.rotation, ids)
        self.assertTrue(g.apply_btn.isEnabled())
        self.assertEqual(g.scope.currentIndex(), GROUP)
        g.apply_btn.click()
        g.deleteLater()
        self.check(1, 2, 3, 4, 5)
        self.assertEqual(e.cues[3], baseline[3])
        self.assertEqual(
            [c.look and c.look["name"] for c in e.cues],
            [
                None,
                e.presets[343]["name"],
                e.presets[345]["name"],
                None,
                e.presets[341]["name"],
                e.presets[343]["name"],
                None,
            ],
        )
        self.assertEqual(len(e.undo_stack), 1)
        self.assertEqual([replace(c, look=None) for c in e.cues], baseline)
        e.undo()
        self.assertEqual(e.cues, baseline)
        e.redo()
        self.assertTrue(e.commit())
        self.assertTrue(Library.open(e.library.path)[0].local)
        self.assertEqual(list(Library.open(e.library.path)[0].cues), e.cues)

    def test_cycle_filter_clear_and_cancel(self):
        e = self.e
        before = e.snapshot()
        g = Gallery(e)
        g.cycle.click()
        self.assertEqual(g.scope.currentIndex(), ALL)
        g.add_cycle(g.tiles.item(130))
        g.query.setText("Northern Gate")
        g.add_cycle(g.tiles.item(240))
        self.assertEqual(g.rotation, [130, 240])
        g.add_cycle(g.tiles.item(130))
        self.assertEqual(g.rotation, [240])
        self.assertEqual(g.tiles.item(240).data(Qt.UserRole + 1), 1)
        g.clear_cycle()
        self.assertFalse(g.apply_btn.isEnabled())
        g.cycle.click()
        self.assertTrue(g.scope.model().item(0).isEnabled())
        g.reject()
        g.deleteLater()
        self.assertEqual(e.snapshot(), before)
        self.check(0)

    def test_session_selection_default(self):
        e = self.e
        self.assertTrue(e.windowTitle().endswith("CaptionKadr   11.15"))
        self.assertEqual(e.scope.currentIndex(), SINGLE)
        for c in (
            e.controls[k] for k in ("weight", "size", "z", "tilt_x", "bevel", "depth")
        ):
            self.assertIsInstance(c, ScrubSpin)
        e.scope.setCurrentIndex(ALL)
        self.check(*range(7))
        e.scope.setCurrentIndex(SINGLE)
        self.check(0)
