"""Regression tests for 0.2 preset browsing, projection and local media."""

import json
import subprocess
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QRectF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest

from motiontype.cues import Cue
from motiontype.export import export, ffmpeg
from motiontype.gallery import Gallery, fits, proof
from motiontype.i18n import LANGS, Locale
from motiontype.project import Library, Project
from motiontype.render import Renderer, from_right
from motiontype.rhythm import Rhythm, move_onset
from motiontype.space import Camera
from motiontype.styles import CHOICES, SPACE, checked, presets
from motiontype.ui import SAMPLE, Editor, application

APP = application()
STYLES = presets()


def until(condition, wait=5):
    end = monotonic() + wait
    while not condition() and monotonic() < end:
        QTest.qWait(30)
    return bool(condition())


class Catalog(unittest.TestCase):
    def test_catalog_has_distinct_settings(self):
        self.assertGreaterEqual(len(STYLES), 120)
        self.assertGreaterEqual(sum(s["collection"] == "3D" for s in STYLES), 20)
        self.assertEqual(len({s["name"] for s in STYLES}), len(STYLES))
        keys = set(STYLES[0]) - {
            "name",
            "collection",
            "color",
            "active",
            "background",
            "canvas",
            "side_color",
            "outline_color",
        }
        signatures = {tuple(s[k] for k in sorted(keys)) for s in STYLES}
        self.assertEqual(len(signatures), len(STYLES))
        self.assertEqual(set(CHOICES["effect"]), {s["effect"] for s in STYLES})
        for s in STYLES:
            self.assertEqual(checked(s), s)
            self.assertFalse(proof(s).isNull())

    def test_old_style_no_new_defaults_required(self):
        s = checked({"effect": "pop", "name": "201"})
        self.assertFalse(s["depth"] or s["z"])
        for k, v in [
            ("tilt_x", 100),
            ("z", 8000),
            ("side_color", "oops"),
            ("material", "invalid"),
        ]:
            with self.assertRaises(ValueError):
                checked(s | {k: v})
        self.assertEqual(
            Project.decode(Project(tuple(SAMPLE), STYLES[5]).encode()).style, STYLES[5]
        )

    def test_camera_projection_and_extrusion(self):
        style = STYLES[4]
        bounds = QRectF(300, 240, 500, 240)
        p = QPointF(800, 360)

        def camera(**adjust):
            return Camera(style | adjust, (1920, 1080), bounds, 0)

        self.assertEqual(camera().front.map(p), p)
        self.assertGreater(camera(z=550).front.map(p).x(), p.x())
        self.assertLess(camera(z=-550).front.map(p).x(), p.x())
        cam = camera(tilt_y=28, tilt_x=-23, depth=24)
        self.assertGreater(len(cam.sides), 5)
        self.assertNotEqual(cam.front.map(p), cam.sides[0][0].map(p))
        self.assertEqual(cam.front.map(bounds.center()), bounds.center())

    def test_cached_title_and_draft_use_separate_frames(self):
        r = Renderer(SAMPLE, STYLES[5], (1920, 1080))
        one = r.frame(1700)
        self.assertEqual(one, r.frame(1800))
        self.assertNotEqual(one, r.frame(1800, True))
        self.assertEqual(r.frame(1800, draft=True).width(), 960)
        self.assertEqual(one, r.frame(1800))
        self.assertNotEqual(one, r.frame(50))
        self.assertEqual(one, r.frame(1800))
        self.assertEqual(r.frame(11000).pixelColor(0, 0).alpha(), 0)
        self.assertNotEqual(
            one, Renderer(SAMPLE, STYLES[5] | {"depth": 0}, (1920, 1080)).frame(1700)
        )

    def test_writing_direction_and_material_search(self):
        self.assertTrue(from_right("2026 بداية", STYLES[0]))
        self.assertFalse(from_right("Élan", STYLES[0]))
        self.assertFalse(from_right("سفر", STYLES[0] | {"direction": "LTR"}))
        self.assertTrue(fits(STYLES[5], "chrome 3d", "3D", set(), Locale("en")))
        for code in LANGS:
            t = Locale(code)
            for label in (
                "Depth",
                "Compare",
                "Keep position",
                "Media",
                "Mute",
                "Favorites",
            ):
                self.assertTrue(t(label))

    def test_arabic_karaoke_sweep(self):
        c = Cue(0, 2000, "سلام")
        style = STYLES[0] | dict(
            effect="karaoke",
            color="#ffffff",
            font="Segoe UI",
            active="#ff0000",
            shadow=0,
            duration=50,
            travel_y=0,
        )
        r = Renderer([c], style, (720, 404))
        frame = r.frame(1000)
        rect = r.tokens[0].rect.toAlignedRect()
        left = frame.copy(rect.x(), rect.y(), rect.width() // 2 - 2, rect.height())
        right = frame.copy(
            rect.center().x() + 3, rect.y(), rect.width() // 2 - 3, rect.height()
        )
        self.assertIn(bytes.fromhex("ff0000ff"), bytes(right.constBits()))
        self.assertNotIn(bytes.fromhex("ff0000ff"), bytes(left.constBits()))


class Studio(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.e = Editor(Library(self.root))
        self.e.setAttribute(Qt.WA_DontShowOnScreen)
        self.e.media.mute(True)
        self.addCleanup(self.close)

    def close(self):
        self.e.close()
        self.e.deleteLater()
        QTest.qWait(100)
        APP.sendPostedEvents(None, QEvent.DeferredDelete)
        APP.processEvents()

    def test_gallery_favorite_cancel_apply_undo(self):
        e = self.e
        before = e.snapshot()
        g = Gallery(e)
        g.query.setText("Titanium")
        self.assertEqual(g.choice["name"], "Titanium")
        g.toggle_star()
        g.group.setCurrentIndex(g.group.findData("Favorites"))
        self.assertEqual(g.total.text(), f"1 / {len(STYLES)}")
        g.query.setText("Missing preset XYZ")
        self.assertIsNone(g.choice)
        self.assertFalse(g.apply_btn.isEnabled())
        g.query.clear()
        g.compare.setChecked(True)
        g.tick()
        self.assertNotEqual(g.before.image, g.after.image)
        g.reject()
        self.assertEqual(e.snapshot(), before)
        self.assertIn("Titanium", Library(self.root).favorites)
        g = Gallery(e)
        g.query.setText("Amber Alloy")
        g.keep.setChecked(True)
        g.scope.setCurrentIndex(1)
        g.apply_style()
        self.assertEqual(e.style_data["y"], before.style["y"])
        self.assertEqual(e.style_data["name"], "Amber Alloy")
        self.assertIsNone(e.cues[1].look)
        self.assertEqual(e.tabs.currentIndex(), 3)
        e.reset_3d()
        self.assertFalse(e.style_data["depth"])
        e.undo()
        self.assertGreater(e.style_data["depth"], 0)
        e.undo()
        self.assertEqual(e.cues, SAMPLE)

    def test_text_axes_round_trip(self):
        e = self.e
        e.apply_preset(STYLES[8], 1)
        e.controls["z"].setValue(92)
        e.controls["tilt_y"].setValue(-15)
        ref = e.monitor.image
        self.assertTrue(e.commit())
        e.copy_style()
        e.select(1)
        e.paste_style()
        self.assertEqual(e.style_data["z"], 92)
        saved = Library.open(e.library.path)[0]
        self.assertEqual(saved.cues[0].look["tilt_y"], -15)
        self.assertEqual(set(SPACE) - saved.cues[0].look.keys(), set())
        e.restore(saved)
        self.assertEqual(e.monitor.image, ref)

    def test_add_here_and_roll(self):
        e = self.e
        e.seek(39)
        e.add_here()
        self.assertEqual(e.cues[1].start, 1300)
        self.assertEqual(e.cues[0].end, 1300)
        e.seek(42)
        e.mark_edge(True)
        self.assertEqual(e.cues[1].start, 1400)
        self.assertEqual(e.cues[0].end, 1400)
        e.undo()
        e.undo()
        self.assertEqual(e.cues, SAMPLE)

    def fixture(self, name="source.mp4"):
        media = self.root / name
        args = [ffmpeg(), "-nostdin", "-v", "error"]
        if name.endswith(".mp4"):
            args += ["-f", "lavfi", "-i", "testsrc2=s=352x198:r=30:d=2"]
        args += ["-f", "lavfi", "-i", "sine=frequency=244:duration=2"]
        if name.endswith(".mp4"):
            args += ["-c:v", "libx264", "-c:a", "aac"]
        subprocess.run([*args, str(media)], check=True, timeout=35)
        return media

    def test_seek_play_waveform_restore_and_detach(self):
        e = self.e
        src = self.fixture()
        e.cues = [Cue(0, 720, "Été")]
        e.refresh(0)
        e.load_path(src)
        self.assertTrue(until(lambda: e.media.picture and len(e.media.peaks) > 95))
        self.assertEqual(e.timeline.length, 2000)
        self.assertTrue(e.media.video and e.media.has_audio)
        self.assertEqual(e.timeline.height(), 144)
        e.seek(39)
        self.assertTrue(until(lambda: abs(e.media.last_video_ms - 1300) < 34))
        e.change_language(2)
        self.assertEqual(e.frame, 39)
        e.seek(10)
        e.play()
        self.assertTrue(until(lambda: e.frame > 17))
        e.stop()
        self.assertLess(abs(e.timeline.ms - e.media.last_video_ms), 100)
        e.seek(38)
        self.assertTrue(e.media.seek_timer.isActive())
        e.commit()
        path = e.library.path
        self.assertNotIn(b"source.mp4", path.read_bytes())
        e.new_cut()
        self.assertFalse(e.media.seek_timer.isActive())
        e.load_path(path)
        self.assertTrue(until(lambda: e.media.ready and e.frame == 38))
        self.assertEqual(e.media.path, src)
        e.eject_btn.click()
        self.assertIsNone(e.media.path)
        self.assertNotIn(str(path), Library(self.root).references)
        self.assertEqual(e.timeline.height(), 74)

    def test_timing_drag_tap_history_and_round_trip(self):
        e = self.e
        e.cues = [Cue(3000, 6000, "كلّ لحظة حكاية")]
        e.refresh(0)
        panel = Rhythm(e)
        panel.setAttribute(Qt.WA_DontShowOnScreen)
        panel.show()
        QTest.qWait(70)
        start = QPoint(round(panel.track.x(panel.words[1].start)), 12)
        QTest.mousePress(panel.track, Qt.LeftButton, Qt.NoModifier, start)
        QTest.mouseMove(panel.track, QPoint(start.x() + 25, 30))
        QTest.mouseMove(panel.track, QPoint(start.x() + 50, 30))
        QTest.mouseRelease(
            panel.track, Qt.LeftButton, Qt.NoModifier, QPoint(start.x() + 50, 30)
        )
        self.assertGreater(panel.words[1].start, panel.original[1].start)
        self.assertEqual(panel.words[0].end, panel.words[1].start)
        self.assertEqual(len(panel.undo_stack), 1)
        panel.history(panel.undo_stack, panel.redo_stack)
        self.assertEqual(panel.words, panel.original)
        panel.history(panel.redo_stack, panel.undo_stack)
        self.assertNotEqual(panel.words, panel.original)
        panel.reset()
        for t in [3120, 4180, 5070]:
            panel.seek(t)
            panel.tap()
        self.assertEqual([w.start for w in panel.words], [3120, 4180, 5070])
        panel.nudge(-10)
        self.assertEqual(panel.words[2].start, 5060)
        self.assertFalse(e.cues[0].exact)
        panel.apply()
        self.assertEqual(e.cues[0].exact, panel.words)
        self.assertEqual(Project.decode(e.snapshot().encode()), e.snapshot())
        e.undo()
        self.assertFalse(e.cues[0].exact)
        e.redo()
        self.assertEqual(e.cues[0].exact, panel.words)

    def test_timing_ripple_and_continuous_text(self):
        for text in [
            "Où vas-tu demain",
            "今天天气很好！",
            "日本語の字幕！",
            "Hello from here",
        ]:
            c = Cue(0, 3000, text)
            new = move_onset(c.words(), 0, 2550, c.end, True)
            self.assertEqual(new[0].start, 2550)
            self.assertEqual(new[-1].end, c.end)
            cue = replace(c, exact=new)
            state = Project((cue,), STYLES[82])
            self.assertEqual(Project.decode(state.encode()), state)
            renderer = Renderer([cue], STYLES[82], (720, 404))
            renderer.frame(2710)
            self.assertEqual(len(renderer.tokens), len(new))

    def test_two_files_drop_and_timing_playback(self):
        e = self.e
        media = self.fixture()
        sub = self.root / "track.srt"
        sub.write_text(
            "1\n00:00:00,000 --> 00:00:01,000\nBonjour à tous\n", encoding="utf-8"
        )
        mime = QMimeData()
        urls = [QUrl.fromLocalFile(str(p)) for p in (media, sub)]
        self.assertEqual(e.drop_paths(urls), (sub, media))
        self.assertEqual(e.drop_paths(urls[:1] * 2), ())
        mime.setUrls(urls)
        e.dropEvent(
            QDropEvent(QPointF(3, 7), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        )
        self.assertTrue(until(lambda: e.media.picture and len(e.media.peaks) > 95))
        self.assertEqual(e.cues[0].text, "Bonjour à tous")
        panel = Rhythm(e)
        panel.play()
        self.assertTrue(until(lambda: panel.pos > 100))
        panel.tap()
        self.assertTrue(until(lambda: not panel.timer.isActive()))
        self.assertEqual(panel.pos, 999)
        panel.reject()
        self.assertFalse(e.cues[0].exact)
        self.assertEqual(e.media.wanted, round(e.timeline.ms))

    def test_invalid_media_releases_clock(self):
        path = self.root / "damaged.mp4"
        path.write_bytes(b"broken")
        e = self.e
        e.load_path(path)
        self.assertTrue(until(lambda: e.media.player is None))
        self.assertEqual(e.missing_reference, path)
        f = e.frame
        e.play()
        self.assertTrue(until(lambda: e.frame > f))
        e.stop()

    def test_muted_preview_can_restore_audio_and_reopen(self):
        e = self.e
        src = self.fixture()
        e.load_path(src)
        self.assertTrue(until(lambda: e.media.picture and e.media.has_audio))
        self.assertIsNone(e.media.player.audioOutput())
        e.media.mute(False)
        output = e.media.player.audioOutput()
        self.assertIsNotNone(output)
        self.assertFalse(output.isMuted())
        output.setVolume(0)
        e.play()
        self.assertTrue(until(lambda: e.frame >= 4))
        e.stop()
        e.media.mute(True)
        self.assertTrue(output.isMuted())
        e.seek(36)
        e.new_cut()
        e.load_path(src)
        self.assertTrue(until(lambda: e.media.picture and e.media.has_audio))
        self.assertIsNone(e.media.player.audioOutput())

    def test_audio_only(self):
        e = self.e
        src = self.fixture("voice.wav")
        e.load_path(src)
        self.assertTrue(until(lambda: len(e.media.peaks) > 90))
        self.assertTrue(e.media.has_audio)
        self.assertFalse(e.media.video)
        self.assertIsNone(e.monitor.video)
        e.seek(0)
        e.play()
        self.assertTrue(until(lambda: e.frame >= 4))
        e.stop()
        e.detach_media()

    def test_composite_has_audio_full_length_and_original_safe(self):
        src = self.fixture()
        ref = (src, True, True, 2000)
        before = src.read_bytes()
        out = self.root / "review.mp4"
        cues = [replace(SAMPLE[1], start=250, end=1290)]
        with self.assertRaises(ValueError):
            export(src, "review", cues, STYLES[4], (360, 640), 30, reference=ref)
        export(out, "review", cues, STYLES[4], (360, 640), 30, reference=ref)
        probe = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out)]
        )
        streams = json.loads(probe)["streams"]
        self.assertEqual([s["codec_name"] for s in streams], ["h264", "aac"])
        self.assertEqual(int(streams[0]["nb_frames"]), 60)
        self.assertEqual((streams[0]["width"], streams[0]["height"]), (360, 640))
        self.assertEqual(src.read_bytes(), before)
