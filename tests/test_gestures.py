"""Windows Edit gestures against the real widgets with a zoomed, panned timeline."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest

from motiontype.cues import Cue, Word
from motiontype.project import Library
from motiontype.render import frame_count
from motiontype.sequence import Clip, positions
from motiontype.ui import Editor, application

APP = application()
CTRL, SHIFT = Qt.ControlModifier, Qt.ShiftModifier
NONE = Qt.NoModifier
LEFT = Qt.LeftButton


def line(i):
    a = 2280 * i
    return Cue(
        a,
        a + 1550,
        "line " + str(i),
        (Word("line", a, a + 712), Word(str(i), a + 742, a + 1550)),
    )


class Gestures(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        e = self.e = Editor(Library(Path(tmp.name)))
        e.setAttribute(Qt.WA_DontShowOnScreen)
        e.resize(1370, 828)
        e.media.mute(True)
        e.show()
        self.addCleanup(self.close)
        self.t = t = e.timeline
        self.rows = [line(i) for i in range(63)]
        self.rows[27] = Cue(61570, 62200, "")
        e.cues = self.rows.copy()
        e.refresh(26, frame=1860)
        e.zoom(8)
        t.set_view(55000)
        t.setFocus()
        QTest.qWait(50)
        self.pinned = self.view()

    def close(self):
        self.e.close()
        self.e.deleteLater()
        QTest.qWait(40)
        APP.sendPostedEvents(None, QEvent.DeferredDelete)

    def view(self):
        return self.e.frame, self.t.ms, self.t.zoom, self.t.offset

    def at(self, ms, y=48):
        return QPoint(round(self.t.x(ms)), y)

    def point(self, i):
        return self.at(self.e.cues[i].start + 380)

    def click(self, i, mods=NONE):
        QTest.mouseClick(self.t, LEFT, mods, self.point(i))

    def drag(self, a, b, mods=NONE, button=LEFT):
        QTest.mousePress(self.t, button, mods, a)
        QTest.mouseRelease(self.t, button, mods, b)

    def key(self, k, mods=NONE):
        QTest.keyClick(self.t, k, mods)

    def checked(self, *ids):
        self.assertEqual(self.e.picked, set(ids))
        self.assertEqual(self.t.picked, set(ids))
        self.assertEqual(
            {self.e.list.row(it) for it in self.e.list.selectedItems()}, set(ids)
        )

    def test_ctrl_toggle_range_no_scrub_or_view_drift(self):
        e, t = self.e, self.t
        self.click(25)
        self.click(27, CTRL)
        self.click(30, CTRL)
        self.checked(25, 27, 30)
        self.click(30, CTRL)
        self.checked(25, 27)
        self.click(28, SHIFT)
        self.checked(27, 28)
        self.click(25, SHIFT | CTRL)
        self.checked(25, 26, 27, 28)
        self.assertEqual(self.view(), self.pinned)
        self.assertEqual(e.cues, self.rows)
        self.assertFalse(e.undo_stack)
        self.assertFalse(t.pulse.isActive())
        self.key(Qt.Key_A, CTRL)
        self.checked(*range(63))
        self.assertEqual(self.view(), self.pinned)

    def test_panned_away_from_head_list_timeline_style_history(self):
        e, t = self.e, self.t
        t.set_view(15000)
        anchor = self.view()
        self.click(7)
        self.click(11, CTRL)
        it = e.list.item(40)
        e.list.scrollToItem(it)
        QTest.mouseClick(
            e.list.viewport(), LEFT, CTRL, e.list.visualItemRect(it).center()
        )
        self.checked(7, 11, 40)
        self.assertEqual(self.view(), anchor)
        e.drop_look(11, 243)
        self.assertEqual(self.view(), anchor)
        e.undo()
        self.assertEqual(self.view(), anchor)
        self.checked(7, 11, 40)
        e.redo()
        e.redraw()
        self.assertEqual(self.view(), anchor)

    def test_slop_edges_and_empty_space_never_scrub(self):
        t = self.t
        self.click(26)
        t.set_view(self.e.cues[25].start)
        before = self.view()
        a = QPoint(10, 45)
        self.drag(a, a + QPoint(3, 1), CTRL)
        self.checked(25, 26)
        self.assertFalse(t.pulse.isActive())
        self.drag(self.at(58900), self.at(59000), CTRL)
        self.checked(25, 26)
        self.assertEqual(self.e.cues, self.rows)
        self.assertEqual(self.view(), before)
        self.assertFalse(self.e.undo_stack)

    def test_clear_and_no_hidden_delete(self):
        self.click(25)
        self.click(25, CTRL)
        self.checked()
        self.key(Qt.Key_Delete)
        self.key(Qt.Key_Period)
        self.e.remove_cue()
        self.assertEqual(self.e.cues, self.rows)
        self.assertFalse(self.e.undo_stack)
        self.click(29)
        QTest.mouseClick(self.t, LEFT, NONE, self.at(59000))
        self.checked()
        self.assertEqual(self.view(), self.pinned)

    def test_box_select_both_directions_add_toggle_and_cancel(self):
        a, b = self.at(58900), self.at(68000)
        self.drag(a, b)
        self.checked(26, 27, 28, 29)
        self.drag(self.at(58700), self.at(56500), SHIFT)
        self.checked(25, 26, 27, 28, 29)
        self.drag(self.at(59000), self.at(61510), CTRL)
        self.checked(25, 27, 28, 29)
        QTest.mousePress(self.t, LEFT, NONE, a)
        QTest.mouseMove(self.t, b)
        self.assertIsNotNone(self.t.box)
        self.key(Qt.Key_Escape)
        QTest.mouseRelease(self.t, LEFT, NONE, b)
        self.checked(25, 27, 28, 29)
        self.assertEqual(self.view(), self.pinned)

    def test_moving_from_any_member_one_undo_and_cancel(self):
        e, t = self.e, self.t
        self.click(25)
        self.click(28, CTRL)
        a = self.point(25)
        b = a + QPoint(20, 0)
        QTest.mousePress(t, LEFT, NONE, a)
        QTest.mouseMove(t, b)
        self.key(Qt.Key_Escape)
        QTest.mouseRelease(t, LEFT, NONE, b)
        self.checked(25, 28)
        self.assertFalse(e.undo_stack)
        self.drag(a, b)
        self.checked(25, 28)
        delta = e.cues[25].start - self.rows[25].start
        self.assertGreater(delta, 80)
        self.assertEqual(e.cues[28].exact[0].start - self.rows[28].start, delta)
        self.assertEqual(e.cues[26], self.rows[26])
        self.assertEqual(self.view(), self.pinned)
        self.assertEqual(len(e.undo_stack), 1)
        e.undo()
        self.checked(25, 28)
        self.assertEqual(e.cues, self.rows)
        self.assertEqual(self.view(), self.pinned)

    def test_ruler_scrub_selection_and_double_click(self):
        e, t = self.e, self.t
        self.click(28)
        self.click(29, CTRL)
        self.drag(self.at(56000, 10), self.at(64500, 45))
        self.checked(28, 29)
        self.assertAlmostEqual(t.ms, 64500, delta=29)
        self.assertEqual(t.offset, 55000)
        self.assertFalse(t.scrubbing)
        QTest.mouseDClick(t, LEFT, NONE, self.point(25))
        self.checked(25)
        self.assertTrue(e.cues[25].start <= t.ms < e.cues[25].end)
        self.assertEqual(e.edit.textCursor().selectedText(), "line 25")

    def test_word_lane_does_not_move_head(self):
        e, t = self.e, self.t
        a = self.at(60400, t.lanes["word"][0] + 12)
        QTest.mouseClick(t, LEFT, NONE, a)
        self.assertEqual(t.word_key, (26, 1))
        self.assertEqual(self.view(), self.pinned)
        self.drag(a, a + QPoint(-13, 0))
        self.assertNotEqual(e.cues[26], self.rows[26])
        self.assertEqual(self.view(), self.pinned)

    def test_trim_blade_pointer_shortcuts_and_edit_fields(self):
        e, t = self.e, self.t
        e.mode_buttons["B"].click()
        self.assertEqual(t.mode, "B")
        self.assertTrue(e.mode_buttons["B"].isChecked())
        self.click(25)
        self.assertEqual(len(e.cues), 64)
        self.assertEqual(e.cues[26].start, self.rows[25].exact[1].start)
        self.assertEqual(self.view(), self.pinned)
        e.undo()
        self.key(Qt.Key_T)
        self.assertEqual(t.mode, "T")
        self.assertTrue(e.mode_buttons["T"].isChecked())
        a = self.at(58250)
        self.drag(a, a - QPoint(19, 0))
        self.assertLess(e.cues[25].end, self.rows[25].end)
        self.assertEqual(e.cues[25].start, self.rows[25].start)
        self.assertEqual(self.view(), self.pinned)
        self.key(Qt.Key_A)
        self.key(Qt.Key_N)
        self.assertFalse(t.snap)
        self.assertFalse(e.snap_btn.isChecked())
        self.click(26)
        e.edit.setFocus()
        e.edit.selectAll()
        QTest.keyClicks(e.edit, "abtnjkl")
        self.assertEqual(e.cues[26].text, "abtnjkl")
        self.assertEqual(t.mode, "A")
        self.assertFalse(t.snap)
        self.assertFalse(e.timer.isActive())

    def test_navigation_split_keyboard_and_zoom_restore(self):
        e, t = self.e, self.t
        self.click(25)
        self.key(Qt.Key_Right)
        self.assertEqual(e.frame, 1861)
        self.checked(25)
        self.key(Qt.Key_Left)
        self.key(Qt.Key_Down)
        self.assertEqual(e.frame, frame_count(62200, e.fps))
        self.key(Qt.Key_Up)
        self.assertEqual(e.frame, frame_count(61570, e.fps))
        self.key(Qt.Key_Z, SHIFT)
        self.assertEqual(t.zoom, 1)
        self.key(Qt.Key_Z, SHIFT)
        self.assertEqual((t.zoom, t.offset), (8, 55000))
        e.seek(1800)
        self.key(Qt.Key_B, CTRL)
        self.assertEqual(len(e.cues), 64)
        self.assertEqual(e.cues[26].text, "line")
        self.assertEqual(e.frame, 1800)
        self.key(Qt.Key_Home)
        self.assertEqual(e.frame, 0)
        self.key(Qt.Key_End)
        self.assertEqual(e.frame, e.frames - 1)

    def test_frame_nudge_lift_and_ripple_keep_word_clocks(self):
        e = self.e
        self.click(25)
        self.click(28, CTRL)
        self.key(Qt.Key_Period)
        self.assertEqual(e.cues[25].start, 57033)
        self.assertEqual(e.cues[28].start, self.rows[28].start + 33)
        e.undo()
        self.key(Qt.Key_Backspace)
        self.assertEqual(e.cues[25], self.rows[26])
        self.assertEqual(self.view(), self.pinned)
        e.undo()
        self.checked(25, 28)
        self.key(Qt.Key_Delete)
        self.assertEqual(e.cues[25].start, self.rows[26].start - 1550)
        self.assertEqual(e.cues[27].exact[1].start, self.rows[29].exact[1].start - 3100)
        e.undo()
        self.assertEqual(e.cues, self.rows)
        self.checked(25, 28)

    def test_transport_jkl_and_space(self):
        e = self.e
        self.click(30)
        self.key(Qt.Key_J)
        QTest.qWait(180)
        self.assertLess(e.frame, 1860)
        self.key(Qt.Key_J)
        self.assertEqual(e.shuttle_rate, -2)
        self.key(Qt.Key_K)
        self.assertFalse(e.timer.isActive())
        n = e.frame
        self.key(Qt.Key_L)
        QTest.qWait(160)
        self.assertGreater(e.frame, n)
        self.key(Qt.Key_L)
        self.assertEqual(e.shuttle_rate, 2)
        self.key(Qt.Key_Space)
        self.assertFalse(e.timer.isActive())
        self.checked(30)

    def test_pan_middle_drag_ctrl_wheel_and_alt_anchor(self):
        t = self.t
        at = QPoint(441, 45)
        self.drag(at, at + QPoint(90, 0), button=Qt.MiddleButton)
        self.assertLess(t.offset, 55000)
        self.assertEqual(t.ms, self.pinned[1])

        def wheel(mod):
            ev = QWheelEvent(
                QPointF(at),
                QPointF(t.mapToGlobal(at)),
                QPoint(),
                QPoint(0, 120),
                Qt.NoButton,
                mod,
                Qt.NoScrollPhase,
                False,
            )
            APP.sendEvent(t, ev)

        x = t.offset
        wheel(CTRL)
        self.assertLess(t.offset, x)
        self.assertEqual(t.zoom, 8)
        old = t.time(at.x())
        wheel(Qt.AltModifier)
        self.assertEqual(t.zoom, 16)
        self.assertAlmostEqual(old, t.time(at.x()), delta=1)
        self.assertEqual(t.ms, self.pinned[1])

    def media(self):
        e, t = self.e, self.t
        a = Clip("a" * 32, "photo", 40000, 0, 3000, False, gap=57000)
        b = Clip("b" * 32, "video", 5000, 0, 3000, False, gap=3000)
        v = Clip("c" * 32, "voice", 14000, 0, 14000, True, gap=56000)
        e.set_clips((a, b, v))
        e.undo_stack.clear()
        self.assertEqual(self.view(), self.pinned)
        return a, b, v, t.lanes["video"][0] + 10, t.lanes["audio"][0] + 12

    def test_ctrl_select_move_across_media_and_caption_lanes(self):
        e, t = self.e, self.t
        a, b, v, vy, ay = self.media()
        self.click(25)
        QTest.mouseClick(t, LEFT, CTRL, self.at(58500, vy))
        QTest.mouseClick(t, LEFT, CTRL, self.at(65000, vy))
        QTest.mouseClick(t, LEFT, CTRL, self.at(65000, ay))
        self.checked(25)
        self.assertEqual(t.clip_ids, {a.uid, b.uid, v.uid})
        self.assertEqual(self.view(), self.pinned)
        first = self.at(65000, vy)
        self.drag(first, first + QPoint(23, 0))
        delta = e.cues[25].start - self.rows[25].start
        self.assertGreater(delta, 80)
        self.assertEqual(
            [n for _, _, n, _ in positions(e.clips)],
            [57000 + delta, 63000 + delta, 56000 + delta],
        )
        self.assertEqual(len(e.undo_stack), 1)
        self.assertEqual(self.view(), self.pinned)
        e.undo()
        self.assertEqual(e.clips, (a, b, v))
        self.assertEqual(e.cues, self.rows)
        self.assertEqual(t.clip_ids, {a.uid, b.uid, v.uid})
        e.redo()
        self.assertEqual(e.cues[25].start, self.rows[25].start + delta)

    def trim_setup(self):
        clips = tuple(
            Clip(k * 32, "video", 8000, 1600, 2400, False, gap=57000 if i == 0 else 0)
            for i, k in enumerate("abc")
        )
        self.e.set_clips(clips)
        self.e.undo_stack.clear()
        self.key(Qt.Key_T)
        self.t.snap = False
        return clips

    def test_trim_slip_source_and_slide_between_neighbours(self):
        from motiontype.sequence import length

        e, t = self.e, self.t
        clips = self.trim_setup()
        p = self.at(60600, 79)
        self.assertEqual(t.hit(p)[5], "slip")
        self.drag(p, p + QPoint(18, 0))
        self.assertLess(e.clips[1].start, clips[1].start)
        self.assertEqual(e.clips[1].duration, clips[1].duration)
        self.assertEqual(length(e.clips), length(clips))
        e.undo()
        p = self.at(60600, 96)
        self.assertEqual(t.hit(p)[5], "slide")
        self.drag(p, p + QPoint(18, 0))
        self.assertGreater(e.clips[0].duration, clips[0].duration)
        self.assertEqual(e.clips[1], clips[1])
        self.assertLess(e.clips[2].duration, clips[2].duration)
        self.assertEqual(length(e.clips), length(clips))
        self.assertEqual(self.view(), self.pinned)
        e.undo()
        self.assertEqual(e.clips, clips)

    def test_shared_edge_roll_side_ripple_and_bounds(self):
        from motiontype.sequence import length
        from motiontype.trimtools import smart_trim

        e, t = self.e, self.t
        clips = self.trim_setup()
        edge = self.at(59400, 91)
        self.assertTrue(t.hit(edge)[5].startswith("roll"))
        self.drag(edge, edge + QPoint(24, 0))
        self.assertGreater(e.clips[0].duration, clips[0].duration)
        self.assertLess(e.clips[1].duration, clips[1].duration)
        self.assertEqual(length(e.clips), length(clips))
        e.undo()
        q = edge - QPoint(9, 0)
        self.assertEqual(t.hit(q)[5], "ripple-right")
        self.drag(q, q + QPoint(18, 0))
        self.assertGreater(length(e.clips), length(clips))
        self.assertEqual(e.clips[1:], clips[1:])
        self.assertEqual(self.view(), self.pinned)
        e.undo()
        for op in (
            "roll-left",
            "roll-right",
            "ripple-left",
            "ripple-right",
            "slip",
            "slide",
        ):
            for delta in (-100000, 100000):
                changed = smart_trim(clips, 1, op, delta, 34)
                for clip in changed:
                    self.assertEqual(Clip.decode(clip.encode()), clip)
                    self.assertGreaterEqual(clip.duration, 34)

    def test_split_selected_picture_voice_and_caption_in_one_undo(self):
        e, t = self.e, self.t
        a, b, v, vy, ay = self.media()
        self.click(25)
        QTest.mouseClick(t, LEFT, CTRL, self.at(58500, vy))
        QTest.mouseClick(t, LEFT, CTRL, self.at(59000, ay))
        e.seek(1734)
        pinned = self.view()
        self.key(Qt.Key_B, CTRL)
        self.assertEqual(len(e.clips), 5)
        self.assertEqual(len(t.clip_ids), 2)
        self.assertEqual(len(e.cues), 64)
        self.checked(26)
        self.assertEqual(len(e.undo_stack), 1)
        self.assertEqual(self.view(), pinned)
        e.undo()
        self.assertEqual(e.clips, (a, b, v))
        self.assertEqual(t.clip_ids, {a.uid, v.uid})
        self.checked(25)
        self.assertEqual(self.view(), pinned)

    def test_marquee_media_lift_undo_and_cut(self):
        e, t = self.e, self.t
        a, b, v, vy, ay = self.media()
        self.drag(self.at(55500, vy), self.at(66000, ay))
        self.assertEqual(t.clip_ids, {a.uid, b.uid, v.uid})
        self.checked()
        QTest.mouseClick(t, LEFT, CTRL, self.at(65000, vy))
        self.key(Qt.Key_Backspace)
        self.assertEqual(len(e.clips), 1)
        self.assertEqual(e.clips[0].gap, 63000)
        e.undo()
        self.key(Qt.Key_B)
        QTest.mouseClick(t, LEFT, NONE, self.at(64700, vy))
        self.assertEqual(len(e.clips), 4)
        self.assertEqual(e.clips[1].duration + e.clips[2].duration, 3000)
        self.assertEqual(self.view(), self.pinned)

    def test_clipboard_preserves_relative_times_across_lanes(self):
        e, t = self.e, self.t
        a, b, v, vy, ay = self.media()
        self.click(25)
        QTest.mouseClick(t, LEFT, CTRL, self.at(58500, vy))
        self.key(Qt.Key_C, CTRL)
        e.seek(2070)
        view = self.view()
        self.key(Qt.Key_V, CTRL)
        self.assertEqual(self.view(), view)
        self.assertEqual(len(e.cues), 64)
        self.assertEqual(len(e.clips), 4)
        i = next(iter(e.picked))
        uid = next(iter(t.clip_ids))
        self.assertNotIn(uid, {a.uid, b.uid, v.uid})
        start = next(n for _, clip, n, _ in positions(e.clips) if clip.uid == uid)
        self.assertEqual(start, e.cues[i].start)
        self.assertEqual(e.cues[i].exact[1].start, start + 742)
        self.assertEqual(len(e.undo_stack), 1)
        e.undo()
        self.checked(25)
        self.assertEqual(t.clip_ids, {a.uid})
        self.assertEqual(e.clips, (a, b, v))
        self.assertEqual(e.cues, self.rows)
        self.key(Qt.Key_X, CTRL)
        self.assertEqual(e.clips[0].gap, 63000)
        self.assertEqual(e.cues[25], self.rows[26])
        e.undo()
        self.checked(25)
        self.assertEqual(e.clips, (a, b, v))

    def test_alt_drag_duplicates_with_style_and_single_undo(self):
        e = self.e
        self.click(25)
        e.apply_preset(e.presets[243])
        source = e.cues[25]
        depth = len(e.undo_stack)
        self.drag(self.point(25), self.at(63800), Qt.AltModifier)
        self.assertEqual(self.view(), self.pinned)
        self.assertEqual(len(e.undo_stack), depth + 1)
        self.assertEqual(e.cues[25], source)
        self.assertEqual(e.cues[e.index].look, source.look)
        self.assertEqual(e.cues[e.index].text, source.text)
        self.assertNotEqual(e.index, 25)
        e.undo()
        self.assertEqual(len(e.cues), 63)
        self.checked(25)

    def test_short_reference_cannot_reset_project_clock(self):
        from PySide6.QtGui import QImage

        e = self.e
        path = Path(self.e.library.root) / "short.png"
        image = QImage(80, 60, QImage.Format_RGB32)
        image.fill(Qt.blue)
        self.assertTrue(image.save(str(path)))
        e.attach_files([path])
        self.click(25)
        self.click(27, CTRL)
        for _ in range(160):
            if e.media.ready:
                break
            QTest.qWait(80)
        self.assertTrue(e.media.ready)
        self.assertLess(e.media.duration, self.t.ms)
        self.assertEqual(self.view(), self.pinned)
        self.checked(25, 27)
        QTest.qWait(100)
        self.assertEqual(self.view(), self.pinned)

    def test_ctrl_double_click_stays_in_view(self):
        e, t = self.e, self.t
        self.click(26)
        p = self.point(25)
        QTest.mouseDClick(t, LEFT, CTRL, p)
        QTest.mouseRelease(t, LEFT, CTRL, p)
        self.assertFalse(t.busy)
        self.assertEqual(self.view(), self.pinned)
        it = e.list.item(30)
        e.list.scrollToItem(it)
        QTest.mouseDClick(
            e.list.viewport(), LEFT, CTRL, e.list.visualItemRect(it).center()
        )
        self.assertEqual(self.view(), self.pinned)
        self.assertEqual(e.cues, self.rows)
