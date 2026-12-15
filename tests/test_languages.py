"""Run the same acceptance checks for each supported language."""

import unittest
from pathlib import Path

from motiontype.cues import parse_srt, parse_words
from motiontype.export import subtitle
from motiontype.render import Renderer, shape
from motiontype.styles import SIZES, presets
from motiontype.ui import application

app = application()
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class Languages(unittest.TestCase):
    def check_language(self, language):
        cues = parse_srt((EXAMPLES / f"{language}.srt").read_text(encoding="utf8"))
        words = parse_words((EXAMPLES / f"{language}.json").read_text(encoding="utf8"))
        self.assertEqual([c.text for c in cues], [c.text for c in words])
        self.assertEqual(cues[-1].end, 9000)
        for style in presets()[:5]:
            for size in SIZES.values():
                with self.subTest(language=language, effect=style["effect"], size=size):
                    renderer = Renderer(words, style, size)
                    for cue in words:
                        tokens, bounds = shape(cue.text, style, size)
                        self.assertEqual(len(tokens), len(cue.exact))
                        self.assertTrue(all(t.path.elementCount() > 0 for t in tokens))
                        self.assertTrue(bounds.left() > 0 and bounds.right() < size[0])
                        self.assertTrue(bounds.top() > 0 and bounds.bottom() < size[1])
                        image = renderer.frame(cue.start + 1200)
                        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
                        self.assertIn(255, bytes(image.constBits())[3::4])
                    saved = parse_srt(subtitle(cues, style, size, "srt"))
                    self.assertEqual(
                        [c.text.split() for c in saved], [c.text.split() for c in cues]
                    )

    def test_english(self):
        self.check_language("English")

    def test_arabic(self):
        self.check_language("Arabic")

    def test_french(self):
        self.check_language("French")
