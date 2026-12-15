"""Timeline, transcription and materials. No network, external credentials or weights in CI."""

import json
import subprocess
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from PySide6.QtCore import QEvent, QPoint, Qt, QUrl
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from motiontype.align import align, groups, heard
from motiontype.binview import ShotList
from motiontype.cues import Cue, Word, parse_words
from motiontype.export import export, ffmpeg
from motiontype.i18n import LABELS, LANGS
from motiontype.project import Library, Project
from motiontype.render import Renderer
from motiontype.sequence import inspect_clip, length, ordered
from motiontype.speech import SyncDialog, file_key, transcript
from motiontype.styles import presets
from motiontype.ui import Editor, application

APP = application()
LOOKS = presets()
DATA = [
    [" Every", 100, 400, 0.98],
    [" picture", 400, 890, 0.98],
    [" matters.", 890, 1270, 0.55],
    [" Why?", 1600, 1920, 0.31],
]


def until(check, timeout=9):
    end = monotonic() + timeout
    while not check() and monotonic() < end:
        QTest.qWait(35)
    return bool(check())


class SpeechTests(unittest.TestCase):
    def test_cues_and_interchange(self):
        words = heard(DATA, 2000)
        cues, flags = groups(words, 6, 50)
        self.assertEqual([c.text for c in cues], ["Every picture matters", "Why?"])
        self.assertEqual(flags, [(), ("Why?",)])
        self.assertEqual(transcript(cues, "txt"), "Every picture matters\nWhy?")
        timed = parse_words(transcript(cues, "json"))
        self.assertEqual(
            [w for c in timed for w in c.exact], [w for c in cues for w in c.exact]
        )
        self.assertEqual(len(groups(words, 1, 99)[0]), 4)

    def test_existing_script_preserves_style_and_punctuation(self):
        for text, record in [
            ("كُلّ لقطة تحكي حكاية؟", "كل لقطة تحكي حكاية"),
            ("Chaque été compte!", "chaque ete compte"),
            ("Every frame matters.", "every frame matters"),
        ]:
            data = [
                (w, i * 300, 300 + i * 300, 0.9) for i, w in enumerate(record.split())
            ]
            original = Cue(3400, 7800, text, look=LOOKS[123])
            revised, flags, matched = align([original], heard(data, 5000), 5000)
            self.assertEqual(revised[0].text, text)
            self.assertEqual(revised[0].look, original.look)
            self.assertEqual(matched, len(data))
            self.assertEqual(flags, [()])
            self.assertEqual(revised[0].start, 0)
            self.assertEqual(revised[0].end, len(data) * 300)

    def test_uncertain_words_and_refusal(self):
        spoken = heard(DATA, 2000)
        cues = [Cue(10, 2300, "Every single picture matters"), Cue(2400, 3000, "Why?")]
        result, flags, n = align(cues, spoken, 2000)
        self.assertEqual(n, 4)
        self.assertIn("single", flags[0])
        self.assertTrue(flags[1])
        Project.decode(Project(tuple(result), LOOKS[2]).encode())
        with self.assertRaises(ValueError):
            align([Cue(0, 1000, "Completely different audio")], spoken, 2000)
        self.assertEqual(heard([], 200), [])

    def test_cjk_and_repeated_words(self):
        for raw in [
            [(" 世界你好。", 0, 550, 0.85)],
            [(" Hola", 0, 230, 0.88), (" hola!", 230, 550, 0.99)],
        ]:
            out, _ = groups(heard(raw, 700), 7, 48)
            Project.decode(Project(tuple(out), LOOKS[2]).encode())
            self.assertEqual(len(out[0].words()), 4 if len(raw) == 1 else 2)

    def test_presets_and_new_labels(self):
        self.assertGreaterEqual(len(LOOKS), 240)
        self.assertGreaterEqual(sum(s["collection"] == "3D" for s in LOOKS), 120)
        self.assertGreaterEqual(len({s["material"] for s in LOOKS}), 10)
        for key in (
            "Clips",
            "Auto sync",
            "Check language",
            "Transcribe",
            "Keep script",
            "Voice priority",
            "No match",
            "Shine",
            "Orbit",
            "Audio",
            "Speech hint",
        ):
            self.assertEqual(len(LABELS[key]), len(LANGS))
        style = LOOKS[120]
        r = Renderer([Cue(0, 4000, "Glint")], style, (720, 404))
        self.assertNotEqual(r.frame(1500), r.frame(2400))
        self.assertEqual(r.frame(1510), r.frame(1510))


class TimelineTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.e = Editor(Library(self.root))
        self.e.media.mute(True)
        self.e.setAttribute(Qt.WA_DontShowOnScreen)
        self.e.resize(1250, 820)
        self.e.show()
        self.addCleanup(self.close)

    def close(self):
        self.e.close()
        self.e.deleteLater()
        QTest.qWait(130)
        APP.sendPostedEvents(None, QEvent.DeferredDelete)
        APP.processEvents()

    def photo(self, name, color):
        pic = QImage(400, 228, QImage.Format_RGB32)
        pic.fill(QColor(color))
        p = self.root / name
        self.assertTrue(pic.save(str(p)))
        return p

    def media(self, name):
        path = self.root / name
        cmd = [ffmpeg(), "-v", "error", "-nostdin"]
        if name.endswith(".mp4"):
            cmd += [
                "-f",
                "lavfi",
                "-i",
                "color=red:s=320x180:r=30:d=1",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=400:duration=1",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
            ]
        else:
            cmd += ["-f", "lavfi", "-i", "sine=frequency=520:duration=2.5"]
        subprocess.run([*cmd, str(path)], check=True, timeout=20)
        return path

    def test_word_preview_apply_cancel_undo_and_search(self):
        e = self.e
        e.media.duration = 2000
        before = e.snapshot()
        dialog = SyncDialog(e)
        dialog.receive({"language": "en", "words": DATA})
        self.assertEqual(dialog.table.rowCount(), 4)
        dialog.search.setText("picture")
        self.assertTrue(dialog.table.isRowHidden(0))
        self.assertFalse(dialog.table.isRowHidden(1))
        dialog.table.item(1, 3).setText("frame")
        dialog.count.setValue(3)
        self.assertEqual(dialog.proposal[0].text, "Every frame matters")
        dialog.reject()
        self.assertEqual(before, e.snapshot())
        dialog = SyncDialog(e)
        dialog.receive({"language": "en", "words": DATA})
        dialog.apply()
        self.assertTrue(e.cues[0].automatic)
        self.assertEqual(e.cues[0].exact[1], Word("picture", 400, 890))
        self.assertTrue(e.commit())
        self.assertTrue(Library.open(e.library.path)[0].cues[0].automatic)
        e.undo()
        self.assertEqual(e.cues, list(before.cues))
        e.redo()
        self.assertEqual(e.cues[-1].text, "Why?")
        e.media.duration = 0

    def test_language_review_and_repeated_word_flags(self):
        e = self.e
        e.media.duration = 2600
        d = SyncDialog(e)
        data = {
            "language": "fr",
            "language_probability": 0.99,
            "detected": True,
            "words": [[" oui", 50, 260, 0.96], [" oui", 280, 480, 0.14]],
        }
        d.receive(data)
        self.assertIn(e.trx("Check language"), d.status.text())
        self.assertEqual(d.table.item(0, 4).text(), "✓")
        self.assertEqual(d.table.item(1, 4).text(), "⚠")
        e.media.duration = 12000
        d.receive(data)
        self.assertNotIn(e.trx("Check language"), d.status.text())
        d.receive(data | {"language_probability": 0.32})
        self.assertIn(e.trx("Check language"), d.status.text())
        d.reject()
        e.media.duration = 0

    def test_local_voice_options_follow_the_recording(self):
        e = self.e
        path = self.root / "track.wav"
        path.write_bytes(b"test")
        model = self.root / "model.bin"
        model.write_bytes(b"test")
        e.media.path = path
        e.auto_cache = ((file_key(path), file_key(model), "ar"), {})
        d = SyncDialog(e)
        self.assertEqual(d.lang.currentText(), LANGS["ar"])
        self.assertEqual(d.models.currentData(), str(self.root))
        d.reject()
        path.write_bytes(b"different audio")
        d = SyncDialog(e)
        self.assertEqual(d.lang.currentIndex(), 0)
        d.reject()
        e.auto_cache = None
        e.media.path = None

    def test_silent_and_cancelled_jobs(self):
        e = self.e
        e.media.duration = 2500
        d = SyncDialog(e)
        d.receive({"language": "", "words": []})
        self.assertFalse(d.apply_btn.isEnabled())
        source = self.media("speech.wav")
        e.media.path = source
        model = self.root / "test"
        model.mkdir()
        (model / "model.bin").write_bytes(b"test")
        d.models.addItem("test", str(model))
        d.models.setCurrentIndex(d.models.count() - 1)
        with patch("motiontype.speech.engine", return_value=Path("python.exe")):
            d.start()
            folder = Path(d.temp.name)
            d.reject()
        self.assertIsNone(d.proc)
        self.assertFalse(folder.exists())
        e.media.duration = 0
        e.media.path = None

    def test_gallery_track_order_and_private_relink(self):
        e = self.e
        f = self.photo("Snow cover.png", "white")
        g = self.photo("لقطة.png", "blue")
        self.assertEqual(
            e.drop_paths([QUrl.fromLocalFile(str(s)) for s in [f, g]]), (f, g)
        )
        e.import_files([f, g])
        self.assertTrue(until(lambda: e.media.picture is not None))
        self.assertEqual(length(e.clips), 6000)
        self.assertFalse(e.media.has_audio)
        self.assertEqual(e.timeline.height(), 144)
        e.seek(105)
        self.assertTrue(until(lambda: e.media.last_video_ms >= 3400))
        self.assertGreater(e.media.picture.pixelColor(200, 160).blue(), 200)
        self.assertLess(e.media.picture.pixelColor(200, 160).red(), 30)
        e.move_clip(0, 1)
        self.assertEqual(e.clips[0].path, g)
        e.undo()
        self.assertEqual(e.clips[0].path, f)
        e.redo()
        self.assertTrue(e.commit())
        path = e.library.path
        self.assertNotIn(b"Snow cover", path.read_bytes())
        self.assertNotIn(b"Snow cover", e.library.session.read_bytes())
        self.assertTrue(Library(self.root).media_links)
        e.new_cut()
        e.load_path(path)
        self.assertEqual(e.clips[0].path, g)
        self.assertTrue(until(lambda: e.media.ready))
        e.detach_media()
        e.undo()
        self.assertEqual(len(e.clips), 2)

    def test_manual_clip_controls_and_drag(self):
        e = self.e
        a, b = [
            self.photo(f"view {i}.png", c) for i, c in enumerate(("orange", "blue"))
        ]
        e.import_files([a, b])
        panel = ShotList(e)
        panel.span.setValue(4000)
        panel.duplicate()
        panel.move(1)
        panel.delete()
        panel.apply()
        self.assertEqual(e.clips[0].duration, 4000)
        self.assertEqual(len(e.clips), 2)
        self.assertTrue(until(lambda: e.media.ready))
        t = e.timeline
        QTest.mousePress(
            t, Qt.LeftButton, Qt.NoModifier, QPoint(int(t.width() * 0.2), 89)
        )
        QTest.mouseRelease(
            t, Qt.LeftButton, Qt.NoModifier, QPoint(int(t.width() * 0.61), 89)
        )
        self.assertEqual(e.clips[0].path, b)
        e.undo()
        self.assertEqual(e.clips[0].path, a)

    def test_trimmed_voice_and_mixed_audio_review(self):
        e = self.e
        shot = inspect_clip(self.media("raw.mp4"))
        card = replace(inspect_clip(self.photo("still.png", "blue")), duration=550)
        first = replace(shot, start=110, duration=500)
        second = replace(shot.duplicate(), duration=650)
        vo = inspect_clip(self.media("voice.wav"))
        self.assertEqual(length(ordered([vo, vo.duplicate()])), 2 * vo.duration)
        for clips in [(first, card, second), (first, card, second, vo)]:
            e.set_clips(clips)
            self.assertTrue(until(lambda: e.media.ready and e.media.peaks))
            ref = (e.media.path, True, True, length(clips), clips, "#181821")
            with self.assertRaises(ValueError):
                export(
                    shot.path,
                    "review",
                    e.cues,
                    e.global_style,
                    (320, 180),
                    30,
                    reference=ref,
                )
            dest = self.root / f"v{len(clips)}.mp4"
            e.cues = [Cue(0, 1100, "Test")]
            e.refresh(0)
            export(
                dest, "review", e.cues, e.global_style, (320, 180), 30, reference=ref
            )
            info = json.loads(
                subprocess.check_output(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-show_streams",
                        "-of",
                        "json",
                        str(dest),
                    ]
                )
            )
            self.assertEqual(
                [s["codec_name"] for s in info["streams"]], ["h264", "aac"]
            )
            self.assertEqual(
                int(info["streams"][0]["nb_frames"]), round(length(clips) * 0.03)
            )
            frame = subprocess.check_output(
                [
                    ffmpeg(),
                    "-v",
                    "error",
                    "-ss",
                    "0.700",
                    "-i",
                    str(dest),
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ]
            )
            self.assertGreater(frame[(320 * 30 + 34) * 3 + 2], 170)
            self.assertLess(frame[(320 * 30 + 34) * 3], 55)
            samples = subprocess.check_output(
                [
                    ffmpeg(),
                    "-v",
                    "error",
                    "-ss",
                    "0.66",
                    "-t",
                    "0.18",
                    "-i",
                    str(dest),
                    "-map",
                    "0:a:0",
                    "-ac",
                    "1",
                    "-ar",
                    "8000",
                    "-f",
                    "u8",
                    "pipe:1",
                ]
            )
            self.assertEqual(max(samples) > 132, len(clips) == 4)

    def test_external_project_cannot_select_local_file(self):
        e = self.e
        c = inspect_clip(self.photo("my picture.png", "red"))
        obj = replace(e.snapshot(), clips=(c,)).encode()
        self.assertIsNone(Project.decode(obj).clips[0].path)
        obj["clips"][0]["path"] = str(c.path)
        with self.assertRaises(ValueError):
            Project.decode(obj)
