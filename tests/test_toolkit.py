import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtGui import QFontDatabase, QImage

from motiontype import styles
from motiontype.cues import Cue, parse_srt, parse_words, segment, wrap
from motiontype.export import Cancelled, _native_encoder, export, ffmpeg, subtitle
from motiontype.render import Renderer, ease, frame_count, pop, shape
from motiontype.ui import SAMPLE, Editor, application

app = application()
ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
PRESETS = styles.presets()
BOX = PRESETS[4]
SIZE = (1920, 1080)
WORDS = (EXAMPLES / "words.json").read_text(encoding="utf8")
SRT = (EXAMPLES / "three-languages.srt").read_text(encoding="utf8")


class Captions(unittest.TestCase):
    def test_utf8_bom_crlf_srt(self):
        self.assertEqual(parse_srt("\ufeff" + SRT.replace("\n", "\r\n")), SAMPLE)
        self.assertEqual(parse_srt(subtitle(SAMPLE, BOX, SIZE, "srt")), SAMPLE)

    def test_invalid_empty_overlap(self):
        for s in [
            "",
            " \n",
            "1\nbad",
            SRT.replace("03,000", "72,100"),
            SRT.replace("03,000 -->", "02,700 -->"),
            SRT.replace("00,000", "05,000"),
        ]:
            with self.subTest(s=s), self.assertRaises(ValueError):
                parse_srt(s)

    def test_exact(self):
        a, b = parse_words(WORDS)
        self.assertEqual(a.words()[1].start, 580)
        self.assertTrue(b.exact)
        self.assertFalse(a.edit(0, 500, a.text).exact)
        self.assertFalse(b.edit(b.start, b.end, "ok").exact)
        self.assertEqual(segment([a], 1, 20)[1].exact, a.exact[2:])

    def test_bad_words(self):
        for data in [
            "{}",
            '{"words":[]}',
            WORDS.replace('"start": 580', '"start": 10'),
            WORDS.replace("950", "0.5"),
        ]:
            with self.assertRaises(ValueError):
                parse_words(data)

    def test_long_segmentation(self):
        c = Cue(93, 30971, "très long texte pour اختبار التقسيم " * 18)
        rows = wrap(c.text, 4, 16)
        self.assertTrue(all(len(row) <= 16 and len(row.split()) <= 4 for row in rows))
        seg = segment([c], 4, 16)
        self.assertEqual((seg[0].start, seg[-1].end), (93, 30971))
        self.assertTrue(all(a.end == b.start for a, b in zip(seg, seg[1:])))
        self.assertEqual(" ".join(t.text for t in seg).split(), c.text.split())
        self.assertEqual(wrap("كَلِمَةطويلة", 1, 4), ["كَلِمَةطويلة"])

    def test_estimated_no_overlap(self):
        w = SAMPLE[0].words()
        self.assertFalse(SAMPLE[0].exact)
        self.assertEqual(w[-1].end, SAMPLE[0].end)
        self.assertTrue(all(a.end == b.start for a, b in zip(w, w[1:])))

    def test_user_punctuation(self):
        for text in [
            "كيف حالك؟",
            "Why?",
            "Créativité!",
            "End.",
            "بدون نقطة",
            r"30% & {x}\N",
        ]:
            c = Cue(0, 1500, text)
            self.assertEqual(parse_srt(subtitle([c], BOX, SIZE, "srt"))[0], c)
        self.assertIn("｛x｝＼N", subtitle([c], BOX, SIZE, "ass"))


class Motion(unittest.TestCase):
    def test_eases_and_pop(self):
        for mode in styles.EASES:
            self.assertAlmostEqual(ease(mode, 0), 0)
            self.assertAlmostEqual(ease(mode, 1), 1)
        for t, k in [(0, 0.85), (0.6, 1.08), (1.0, 1.0)]:
            self.assertAlmostEqual(pop(t, "Ease Out"), k)
        self.assertAlmostEqual(ease("Linear", 0.3), 0.3)

    def test_script_and_mixed_layout(self):
        self.assertTrue(QFontDatabase.families())
        for text in [
            "Crème brûlée à Tunis",
            "Ready to go!",
            "الْعَرَبِيَّةُ جميلة",
            "مونتاج Video 2026 بالعربي؟",
            "A & B — 42%",
        ]:
            tokens, b = shape(text, BOX, SIZE)
            self.assertEqual([t.text for t in tokens], text.split())
            self.assertTrue(all(not t.path.isEmpty() for t in tokens))
            self.assertTrue(0 < b.left() < b.right() < 1920)
        rtl, _ = shape("أهلا بالعالم", BOX, SIZE)
        self.assertGreater(rtl[0].rect.x(), rtl[1].rect.x())
        for word in ("سلام", "سَلَام"):
            t, _ = shape(word, BOX, SIZE)
            self.assertEqual(len(t), 1)
        self.assertGreater(
            t[0].path.elementCount(), shape("سلام", BOX, SIZE)[0][0].path.elementCount()
        )

    def test_every_preset(self):
        self.assertGreaterEqual(len(PRESETS), 5)
        for s in PRESETS:
            with self.subTest(effect=s["effect"]):
                r = Renderer(SAMPLE, s, SIZE)
                a = r.frame(100)
                b = r.frame(1650)
                self.assertNotEqual(a, b)
                self.assertEqual(b, r.frame(1650))
                self.assertEqual(b.pixelColor(0, 0).alpha(), 0)
                self.assertIn(255, bytes(b.constBits())[3::4])
                self.assertNotEqual(b, r.frame(3095))
                self.assertEqual(r.frame(9000).pixelColor(50, 50).alpha(), 0)

    def test_exact_active_word_color(self):
        r = Renderer(parse_words(WORDS), PRESETS[1], SIZE)
        for ms, index in [(300, 0), (610, 1), (980, 2)]:
            image = r.frame(ms)
            rect = r.tokens[index].rect.toAlignedRect()
            self.assertIn(bytes.fromhex("ffdd45ff"), pixels(image.copy(rect)))

    def test_custom_style(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "custom.json"
            style = BOX | {
                "glow": 8,
                "blur": 3,
                "rotation": -7,
                "font": "Arial",
                "name": "موج",
            }
            styles.save(p, style)
            self.assertEqual(styles.load(p), style)
            self.assertNotEqual(
                Renderer(SAMPLE, style, SIZE).frame(500),
                Renderer(SAMPLE, BOX, SIZE).frame(500),
            )
            for change in [
                {"evil": 1},
                {"glow": 999},
                {"color": "blue"},
                {"effect": "code"},
            ]:
                with self.assertRaises(ValueError):
                    styles.checked(style | change)

    def test_ui_preview_png(self):
        editor = Editor()
        editor.seek(27)
        with TemporaryDirectory() as d:
            dest = Path(d) / "sequence"
            export(dest, "png", [Cue(0, 1000, SAMPLE[0].text)], BOX, SIZE, 30)
            editor.cues = [Cue(0, 1000, SAMPLE[0].text)]
            editor.refresh(0)
            editor.seek(12)
            image = QImage(str(dest / "frame_000012.png")).convertToFormat(
                QImage.Format_RGBA8888
            )
            self.assertEqual(image, editor.monitor.image)
            self.assertEqual(len(list(dest.glob("*.png"))), 30)
        editor.close()

    def test_real_edit_and_reject_overlap(self):
        editor = Editor()
        editor.refresh(0)
        editor.edit.setPlainText("تجربة!")
        editor.duration.setValue(2100)
        editor.change_time()
        editor.start.setText("00:00:00,400")
        editor.change_time()
        self.assertEqual(editor.cues[0], Cue(400, 2500, "تجربة!"))
        with patch.object(editor, "error") as error:
            editor.duration.setValue(4000)
            editor.change_time()
            error.assert_called_once()
        self.assertEqual(editor.cues[0].end, 2500)
        editor.dirty = False
        editor.close()

    def test_imported_content_survives_title(self):
        e = Editor()
        with patch(
            "motiontype.ui.QFileDialog.getOpenFileNames",
            return_value=([str(EXAMPLES / "three-languages.srt")], ""),
        ):
            e.open_file()
        e.add_template(2)
        self.assertEqual(e.cues[:-1], SAMPLE)
        e.dirty = False
        e.close()

    def test_templates_undo_and_scrub(self):
        for i in range(1, 4):
            e = Editor()
            e.add_template(i)
            self.assertEqual(len(e.cues), 1)
            self.assertTrue(e.cues[0].text)
            e.undo()
            self.assertEqual(e.cues, SAMPLE)
            e.scrub(0.85)
            self.assertEqual(e.index, 2)
            e.toggle_word("begin?")
            self.assertEqual(e.controls["emphasis"].text(), "begin?")
            e.try_style(e.effects.item(2))
            e.show_audition()
            e.finish_audition()
            e.dirty = False
            e.close()


def pixels(image):
    return bytes(image.constBits())


class Output(unittest.TestCase):
    def test_chocolatey_uses_the_encoder_instead_of_a_launcher(self):
        with TemporaryDirectory() as d, patch.dict("os.environ", ChocolateyInstall=d):
            root = Path(d).resolve()
            shim = root / "bin" / "ffmpeg.exe"
            shim.parent.mkdir()
            shim.touch()
            package = root / "lib" / "ffmpeg" / "tools"
            native = package / "ffmpeg-8.0-essentials_build" / "bin" / "ffmpeg.exe"
            native.parent.mkdir(parents=True)
            native.touch()
            self.assertEqual(_native_encoder(str(shim)), str(shim))
            native.with_name("ffprobe.exe").touch()
            self.assertEqual(_native_encoder(str(shim)), str(native))
            other = str(root / "other" / "ffmpeg.exe")
            self.assertEqual(_native_encoder(other), other)
            with patch("os.get_exec_path", return_value=[str(shim.parent)]), patch(
                "shutil.which", return_value=str(shim)
            ):
                if sys.platform == "win32":
                    self.assertEqual(ffmpeg(), str(native))
            extra = package / "other"
            extra.mkdir()
            for name in ("ffmpeg.exe", "ffprobe.exe"):
                (extra / name).touch()
            self.assertEqual(_native_encoder(str(shim)), str(shim))

    def test_cancel_keeps_original_and_removes_partial(self):
        for kind in ("mp4", "png"):
            with TemporaryDirectory() as d:
                path = Path(d) / "test"
                if kind == "mp4":
                    path.write_bytes(b"original")
                progress = []
                with self.assertRaises(Cancelled):
                    export(
                        path,
                        kind,
                        SAMPLE,
                        BOX,
                        SIZE,
                        24,
                        progress.append,
                        lambda p=progress: len(p) >= 2,
                    )
                self.assertFalse(list(Path(d).glob(".motiontype-*")))
                if kind == "mp4":
                    self.assertEqual(path.read_bytes(), b"original")
                else:
                    self.assertFalse(path.exists())

    def test_missing_ffmpeg(self):
        with (
            patch("os.get_exec_path", return_value=[]),
            self.assertRaisesRegex(RuntimeError, "FFmpeg"),
        ):
            ffmpeg()

    def test_encoded_metadata_and_alpha(self):
        cases = [
            ("mov", SIZE, 24),
            ("mov", (1080, 1920), 60),
            ("mp4", (1080, 1080), 25),
            ("mp4", SIZE, 30),
        ]
        with TemporaryDirectory() as d:
            for kind, size, fps in cases:
                with self.subTest(kind=kind, size=size, fps=fps):
                    path = Path(d) / ("clip." + kind)
                    progress = []
                    export(
                        path,
                        kind,
                        [Cue(0, 401, "مرحبًا Paris")],
                        BOX,
                        size,
                        fps,
                        progress.append,
                    )
                    self.assertEqual(progress[-1], 100)
                    data = json.loads(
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
                    )["streams"][0]
                    self.assertEqual((data["width"], data["height"]), size)
                    self.assertEqual(int(data["nb_frames"]), frame_count(401, fps))
                    self.assertAlmostEqual(
                        float(data["duration"]), frame_count(401, fps) / fps, places=5
                    )
                    self.assertEqual(data["avg_frame_rate"], f"{fps}/1")
                    if kind == "mov":
                        self.assertEqual(data["profile"], "4444")
                        self.assertTrue(data["pix_fmt"].startswith("yuva"))
                        mask = subprocess.check_output(
                            [
                                ffmpeg(),
                                "-v",
                                "error",
                                "-ss",
                                "0.2",
                                "-i",
                                str(path),
                                "-vf",
                                "alphaextract,format=gray",
                                "-frames:v",
                                "1",
                                "-f",
                                "rawvideo",
                                "pipe:1",
                            ]
                        )
                        self.assertEqual(mask[0], 0)
                        self.assertEqual(max(mask), 255)
                        self.assertGreater(len(set(mask)), 10)
                    else:
                        self.assertEqual(data["codec_name"], "h264")
                        self.assertEqual(data["pix_fmt"], "yuv420p")
