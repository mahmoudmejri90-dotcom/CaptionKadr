"""Editing acceptance tests with generated local assets, no private projects."""

import json
import subprocess
import unittest
import wave
from array import array
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QImage
from PySide6.QtTest import QTest

from motiontype.cues import Cue, Word, parse_srt, parse_vtt, parse_words, validate
from motiontype.export import Cancelled, export, ffmpeg
from motiontype.project import OUTPUTS, Library
from motiontype.sequence import (
    insert_clip,
    inspect_clip,
    length,
    positions,
    proxy_args,
    relocate_clip,
    split_clip,
    trim_clip,
)
from motiontype.styles import presets
from motiontype.syncops import move_cue, revise_word, word_edit
from motiontype.ui import Editor, application

APP = application()
STYLES = presets()
STYLE = STYLES[240]
ROWS = [
    Cue(120, 800, "Hello world!", (Word("Hello", 120, 340), Word("world!", 390, 800))),
    Cue(850, 1040, "  "),
    Cue(1060, 1520, "كيف الحال؟"),
    Cue(1530, 1790, "Ça va."),
    Cue(1810, 2000, ""),
]


def run(*args):
    return subprocess.run(
        [ffmpeg(), "-nostdin", "-v", "error", *map(str, args)],
        timeout=25,
        check=True,
        capture_output=True,
    ).stdout


def wait(check, timeout=9):
    end = monotonic() + timeout
    while not check() and monotonic() < end:
        QTest.qWait(35)
    return bool(check())


def photo(path, color="#135683"):
    pic = QImage(640, 360, QImage.Format_RGB32)
    pic.fill(color)
    if not pic.save(str(path)):
        raise OSError(path)
    return path


class Timing(unittest.TestCase):
    def test_move_across_dense_cut(self):
        rows = [
            Cue(0, 500, "one"),
            Cue(500, 900, "two", (Word("two", 510, 810),)),
            Cue(900, 1100, "three"),
            Cue(1400, 2000, "four"),
        ]
        moved, i = move_cue(rows, 0, 113)
        self.assertEqual(i, 0)
        self.assertEqual([x.start for x in moved], [113, 613, 1013, 1400])
        self.assertEqual(moved[1].exact[0].start, 623)
        self.assertEqual(
            [x.start for x in move_cue(rows, 1, 110, True)[0]], [0, 610, 1010, 1510]
        )
        for delta in range(-1600, 2400, 31):
            for j in range(len(rows)):
                out, i = move_cue(rows, j, delta)
                validate(out)
                self.assertEqual(rows[j].text, out[i].text)
                self.assertEqual(
                    sorted(c.end - c.start for c in out),
                    sorted(c.end - c.start for c in rows),
                )

    def test_word_edits_keep_untouched_tokens(self):
        first = ROWS[0]
        revised = revise_word(first, 0, "dear", True)
        self.assertEqual(revised.text, "Hello dear world!")
        self.assertEqual(revised.exact[-1], first.exact[-1])
        revised = revise_word(revised, 1, "curious")
        self.assertEqual(revised.text, "Hello curious world!")
        moved = word_edit([revised], 0, 1, 18)[0]
        self.assertEqual(moved.exact[1].start, revised.exact[1].start + 18)
        self.assertEqual(revise_word(moved, 1, "").text, first.text)
        self.assertEqual(revise_word(ROWS[2], 0, "شنوّة").text, "شنوّة الحال؟")
        self.assertEqual(revise_word(Cue(0, 750, "你好世界"), 1, "早").text, "你早世界")

    def test_preset_identity(self):
        self.assertEqual(len(STYLES), 3340)
        self.assertEqual(sum(s["collection"] == "3D" for s in STYLES), 1680)
        self.assertEqual(len(set(s["series"] for s in STYLES[240:340])), 10)
        self.assertEqual(len(set(s["series"] for s in STYLES[340:])), 30)
        self.assertEqual(len(set(s["name"] for s in STYLES)), 3340)


class Assets(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_export_interchange(self):
        exact = [w for c in ROWS for w in c.words()]
        for kind in ("srt", "words", "ass", "json", "txt", "vtt"):
            p = self.root / (kind + ".data")
            export(p, kind, ROWS, STYLE, (1280, 720), 25)
            s = p.read_text(encoding="utf-8-sig")
            self.assertNotIn("00:00:00,850", s)
            if kind == "txt":
                self.assertEqual(s, "Hello world!\nكيف الحال؟\nÇa va.\n")
            elif kind == "json":
                self.assertEqual([w for c in parse_words(s) for w in c.exact], exact)
            elif kind == "ass":
                self.assertEqual(s.count("Dialogue:"), 3)
            elif kind == "words":
                self.assertEqual(
                    [Word(c.text, c.start, c.end) for c in parse_srt(s)], exact
                )
            else:
                fn = parse_vtt if kind == "vtt" else parse_srt
                self.assertEqual(
                    [(c.text, c.start, c.end) for c in fn(s)],
                    [(c.text, c.start, c.end) for c in ROWS if c.text.strip()],
                )

    def test_overlay_preserves_true_alpha_and_gaps(self):
        p = self.root / "subtitles.mov"
        source = photo(self.root / "blue.png")
        clip = replace(inspect_clip(source), duration=2000)
        for kind, path in (("mov", p), ("png", self.root / "frames")):
            export(
                path,
                kind,
                ROWS,
                STYLE,
                (480, 270),
                25,
                reference=(source, True, False, 2000, (clip,), "#eeeeee"),
            )
            if kind == "mov":
                probe = json.loads(
                    subprocess.check_output(
                        [
                            "ffprobe",
                            "-v",
                            "error",
                            "-show_streams",
                            "-of",
                            "json",
                            str(path),
                        ]
                    )
                )["streams"]
                self.assertEqual(len(probe), 1)
                self.assertEqual(probe[0]["profile"], "4444")
                self.assertEqual(int(probe[0]["nb_frames"]), 50)
                raw = run(
                    "-i",
                    p,
                    "-vf",
                    "alphaextract",
                    "-pix_fmt",
                    "gray",
                    "-f",
                    "rawvideo",
                    "-",
                )
                n = 480 * 270
                self.assertEqual(len(raw), n * 50)
                layers = [raw[i * n : (i + 1) * n] for i in range(50)]
            else:
                self.assertEqual(len(list(path.glob("*.png"))), 50)
                layers = []
                for file in sorted(path.glob("*.png")):
                    pic = QImage(str(file)).convertToFormat(QImage.Format_RGBA8888)
                    layers.append(bytes(pic.constBits())[3::4])
            self.assertTrue(all(layer[0] == 0 for layer in layers))
            for fr in (0, 1, 22, 24, 46, 49):
                self.assertEqual(max(layers[fr]), 0, (kind, fr))
            self.assertGreater(max(layers[14]), 170)
            self.assertGreater(max(layers[34]), 140)

    def test_splice_slide_trim_and_reorder(self):
        a = replace(inspect_clip(photo(self.root / "1.png")), duration=1500)
        b = replace(a.duplicate(), duration=650)
        rows = insert_clip([a], b, 520)
        self.assertEqual(
            [(i, j) for _, _, i, j in positions(rows)],
            [(0, 520), (520, 1170), (1170, 2150)],
        )
        self.assertEqual(len({c.uid for c in rows}), 3)
        self.assertEqual(relocate_clip(rows, 0, 17)[0].gap, 17)
        self.assertEqual(relocate_clip(rows, 1, 0)[0].uid, b.uid)
        shorter = trim_clip(rows, 1, False, -120)
        self.assertEqual(shorter[2].gap, 120)
        self.assertEqual(length(shorter), 2150)
        self.assertEqual(trim_clip(shorter, 1, True, 40)[1].gap, 40)

    def test_multiple_voices_sync_and_clean_cut(self):
        p = self.root / "sound.wav"
        run("-f", "lavfi", "-i", "sine=f=880:sample_rate=48000:duration=2", p)
        base = inspect_clip(p)
        a, b = split_clip(base, 650)
        a = replace(a, gap=150)
        b = replace(b, gap=200, gain=50, duration=800)
        self.assertEqual(b.start, 650)
        proxy = self.root / "audio.wav"
        run(*proxy_args((a, b), (320, 180), 25, proxy))
        with wave.open(str(proxy), "rb") as sound:
            self.assertEqual(sound.getnframes(), 86400)
            samples = array("h", sound.readframes(86400))[::2]
        self.assertEqual(max(samples[:7000]), 0)
        self.assertEqual(max(samples[39000:47000]), 0)
        self.assertAlmostEqual(
            max(samples[10000:30000]) / max(samples[50000:80000]), 2, delta=0.01
        )
        shot = replace(
            inspect_clip(photo(self.root / "plate.png")), duration=1300, gap=160
        )
        ref = (shot.path, True, True, 1800, (shot, a, b), "#222222")
        frames = []
        for kind in ("clean", "review"):
            dest = self.root / (kind + ".mp4")
            progress = []
            export(
                dest, kind, ROWS, STYLE, (480, 270), 25, progress.append, reference=ref
            )
            self.assertEqual(progress[-1], 100)
            frames.append(
                run(
                    "-ss",
                    "0.55",
                    "-i",
                    dest,
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "-",
                )
            )
            streams = json.loads(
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
            )["streams"]
            self.assertEqual([s["codec_name"] for s in streams], ["h264", "aac"])
            self.assertEqual(int(streams[0]["nb_frames"]), 45)
            self.assertAlmostEqual(float(streams[1]["duration"]), 1.8, delta=0.03)
        self.assertLess(max(frames[0]), 155)
        self.assertGreater(max(frames[1]), 175)
        old = dest.read_bytes()
        with self.assertRaises(Cancelled):
            export(
                dest,
                "clean",
                ROWS,
                STYLE,
                (480, 270),
                25,
                cancel=lambda: True,
                reference=ref,
            )
        self.assertEqual(dest.read_bytes(), old)


class Desk(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.e = Editor(Library(self.root))
        self.e.media.mute(True)
        self.e.setAttribute(Qt.WA_DontShowOnScreen)
        self.e.resize(1360, 820)
        self.e.show()
        self.addCleanup(self.close)
        QTest.qWait(95)

    def close(self):
        self.e.close()
        self.e.deleteLater()
        QTest.qWait(140)
        APP.sendPostedEvents(None, QEvent.DeferredDelete)
        APP.processEvents()

    def drop(self, target, mime, x=60, y=40):
        at = QPoint(round(x), round(y))
        args = (Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        enter = QDragEnterEvent(at, *args)
        target.dragEnterEvent(enter)
        self.assertTrue(enter.isAccepted())
        drop = QDropEvent(QPointF(at), *args)
        target.dropEvent(drop)
        self.assertTrue(drop.isAccepted())

    def slide(self, start, end, lane="cue"):
        t = self.e.timeline
        y, h = t.lanes[lane]

        def q(ms):
            return QPoint(round(t.x(ms)), y + h // 2)

        QTest.mousePress(t, Qt.LeftButton, Qt.ControlModifier, q(start))
        QTest.mouseMove(t, q(end))
        QTest.mouseRelease(t, Qt.LeftButton, Qt.ControlModifier, q(end))

    def test_empty_28_no_modal_no_time_drift(self):
        e = self.e
        expected = [Cue(n * 2280, n * 2280 + 1280, f"Line {n + 1}") for n in range(63)]
        expected[27] = Cue(61570, 62200, "  ")
        e.cues = expected.copy()
        e.refresh(1)
        e.zoom(8)
        e.scan()
        self.assertTrue(e.blank_btn.isVisible())
        self.assertIn("#28", e.blank_btn.text())
        e.blank_btn.click()
        self.assertEqual(e.index, 27)
        self.assertEqual(e.cues[27].start, 61570)
        dst = self.root / "Edit.srt"
        with (
            patch.object(e, "pick_path", return_value=dst),
            patch.object(e, "error") as error,
        ):
            e.split()
            e.export_captions("srt")
            self.assertTrue(wait(lambda: e.job is None))
            error.assert_not_called()
        self.assertEqual(
            parse_srt(dst.read_text(encoding="utf-8-sig")),
            expected[:27] + expected[28:],
        )
        self.assertEqual(e.cues, expected)
        e.clear_empty()
        self.assertEqual(len(e.cues), 62)
        e.undo()
        self.assertEqual(e.cues, expected)
        e.redo()
        self.assertEqual(e.cues, expected[:27] + expected[28:])

    def test_pool_drop_split_delete_undo_and_persistence(self):
        e = self.e
        e.library_tabs.setCurrentIndex(1)
        pic = photo(self.root / "photo.png")
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(pic))])
        self.drop(e.pool.items, mime)
        self.assertEqual(len(e.assets), 1)
        self.assertFalse(e.clips)
        t = e.timeline
        self.drop(t, e.pool.items.mimeData([e.pool.items.item(0)]), t.x(800))
        self.assertEqual(len(e.clips), 1)
        self.assertAlmostEqual(e.clips[0].gap, 800, delta=6)
        self.assertTrue(wait(lambda: e.media.ready))
        self.slide(1900, 2200, "video")
        self.assertAlmostEqual(e.clips[0].gap, 1100, delta=15)
        self.slide(4090, 3540, "video")
        self.assertAlmostEqual(e.clips[0].duration, 2450, delta=26)
        e.seek(70)
        e.timeline_action("Split")
        self.assertEqual(len(e.clips), 2)
        QTest.keyClick(t, Qt.Key_Delete)
        self.assertEqual(len(e.clips), 1)
        e.undo()
        self.assertEqual(len(e.clips), 2)
        e.pool.items.setCurrentRow(0)
        e.pool.remove()
        self.assertTrue(pic.exists())
        self.assertEqual(len(e.clips), 2)
        self.assertFalse(e.assets)
        self.assertTrue(e.commit())
        self.assertFalse(Library(self.root).restore().assets)
        e.undo()
        self.assertEqual(e.assets[0].path, pic)
        self.assertTrue(e.commit())
        self.assertEqual(len(Library(self.root).restore().assets), 1)
        self.assertNotIn("photo.png", e.library.path.read_text(encoding="utf8"))

    def test_drop_preset_and_word_movement(self):
        e = self.e
        e.library_tabs.setCurrentIndex(2)
        e.browser.group.setCurrentIndex(e.browser.group.findData("New"))
        self.assertEqual(
            sum(not e.effects.item(i).isHidden() for i in range(e.effects.count())),
            3000,
        )
        t = e.timeline
        before = e.cues.copy()
        self.drop(t, e.effects.mimeData([e.effects.item(240)]), t.x(3580))
        self.assertIsNotNone(e.cues[1].look)
        self.assertEqual(e.cues[0], before[0])
        e.undo()
        self.assertEqual(e.cues, before)
        self.slide(950, 1200)
        self.assertAlmostEqual(e.cues[0].start, 250, delta=7)
        e.undo()
        e.toggle_words()
        w = e.cues[0].words()[1]
        middle = (w.start + w.end) / 2
        self.slide(middle, middle + 92, "word")
        self.assertAlmostEqual(e.cues[0].exact[1].start, w.start + 92, delta=7)
        QTest.keyClick(t, Qt.Key_Delete)
        self.assertNotIn(w.text, e.cues[0].text.split())
        e.undo()
        self.assertEqual(e.cues[0].text, before[0].text)

    def test_captions_menu_independent_from_active_media(self):
        e = self.e
        pic = photo(self.root / "plate.png")
        e.attach_files([pic])
        self.assertTrue(wait(lambda: e.media.ready))
        e.cues = ROWS.copy()
        e.refresh(0)
        actions = {a.data(): a for a in e.caption_export.menu().actions() if a.data()}
        self.assertEqual(
            set(actions), {"txt", "words", "srt", "json", "vtt", "ass", "png", "mov"}
        )
        for kind in ("srt", "json", "txt", "words", "vtt", "ass"):
            dest = self.root / (kind + ".out")
            e.format.setCurrentIndex(OUTPUTS.index("review"))
            with (
                patch.object(e, "pick_path", return_value=dest) as pick,
                patch.object(e, "error") as error,
            ):
                actions[kind].trigger()
                self.assertIsNone(e.job.reference)
                self.assertTrue(wait(lambda: e.job is None))
                error.assert_not_called()
                pick.assert_called_once_with(
                    "Captions only", "srt" if kind == "words" else kind
                )
            self.assertTrue(dest.stat().st_size)
            self.assertEqual(e.snapshot().output, kind)
        for kind in ("mov", "png"):
            with (
                patch.object(e, "pick_path", return_value=self.root / "out.mov"),
                patch(
                    "motiontype.ui.QFileDialog.getExistingDirectory",
                    return_value=str(self.root),
                ),
                patch("motiontype.ui.export") as send,
            ):
                actions[kind].trigger()
                self.assertTrue(wait(lambda: e.job is None))
                self.assertIsNone(send.call_args.kwargs["reference"])
        self.assertEqual(e.clips[0].path, pic)
