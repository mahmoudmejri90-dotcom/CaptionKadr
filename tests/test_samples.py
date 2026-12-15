import unittest

from PySide6.QtGui import QFont, QTextLayout

from motiontype.cues import segment, tokens, wrap
from motiontype.render import Renderer
from motiontype.styles import SIZES
from motiontype.ui import Editor, application

app = application()


class Samples(unittest.TestCase):
    def test_twenty_language_matrix(self):
        e = Editor()
        self.assertGreaterEqual(len(e.samples), 20)
        for i, language in enumerate(e.samples, 1):
            e.sample_language(i)
            for c in e.cues:
                layout = QTextLayout(c.text, QFont("Segoe UI", 36, 700))
                layout.beginLayout()
                layout.createLine().setLineWidth(4000)
                layout.endLayout()
                for run in layout.glyphRuns():
                    self.assertNotIn(
                        0, run.glyphIndexes(), f"Install fonts for {language}"
                    )
            for s in e.presets[:5]:
                for size in SIZES.values():
                    with self.subTest(language=language, style=s["name"], size=size):
                        r = Renderer(e.cues, s, size)
                        image = r.frame(1400)
                        self.assertEqual(len(r.tokens), len(e.cues[0].words()))
                        self.assertTrue(all(not t.path.isEmpty() for t in r.tokens))
                        self.assertIn(255, bytes(image.constBits())[3::4])
                        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
        e.dirty = False
        e.close()

    def test_cjk_graphemes(self):
        for line in [
            "日本語の字幕！",
            "北京欢迎你！",
            "映像とVideo 2026",
            "世界你好，今天怎么样？",
        ]:
            pieces = tokens(line)
            self.assertGreater(len(pieces), 1)
            self.assertEqual(
                "".join(wrap(line, 3, 6)).replace(" ", ""), line.replace(" ", "")
            )
            self.assertFalse(any(t in ("！", "？", "，") for t in pieces))
            from motiontype.cues import Cue

            cues = segment([Cue(0, 2400, line)], 2, 4)
            self.assertEqual(cues[-1].end, 2400)
