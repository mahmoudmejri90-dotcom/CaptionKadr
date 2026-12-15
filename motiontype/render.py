"""CPU renderer. Shape entire lines once and animate their positioned glyphs."""

from bisect import bisect_right
from dataclasses import dataclass
from math import pi, sin
from unicodedata import bidirectional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QTextLayout,
    QTextOption,
    QTransform,
)

from .cues import tokens as split_tokens
from .cues import wrap
from .space import Camera, bevel, finish, glint, volume


def clamp(x):
    return max(0.0, min(1.0, x))


def ease(name, x):
    x = clamp(x)
    if name == "Ease In":
        return x * x * x
    if name == "Ease Out":
        return 1 - (1 - x) ** 3
    if name == "Ease In Out":
        return x * x * (3 - 2 * x)
    if name == "Back Out":
        return 1 + 2.70158 * (x - 1) ** 3 + 1.70158 * (x - 1) ** 2
    if name == "Bounce":
        for limit, center, add in [
            (1, 0, 0),
            (2, 1.5, 0.75),
            (2.5, 2.25, 0.9375),
            (3, 2.625, 0.984375),
        ]:
            if x * 2.75 < limit:
                return (x * 2.75 - center) ** 2 + add
    return x


def pop(t, easing):
    if t < 0.6:
        return 0.85 + 0.23 * clamp(ease(easing, t / 0.6))
    return 1.08 - 0.08 * ease("Ease In Out", (t - 0.6) / 0.4)


def frame_count(end, fps):
    return (end * fps + 999) // 1000


def frame_ms(frame, fps):
    return frame * 1000 / fps


@dataclass
class Token:
    path: QPainterPath
    rect: QRectF
    text: str


def shape(text, s, size, exact=False):
    w, h = size
    mx, my = w * s["margin"] / 100, h * s["margin"] / 100
    font = QFont(s["font"])
    font.setPixelSize(s["size"])
    font.setWeight(QFont.Weight(s["weight"]))
    metrics = QFontMetricsF(font)
    maxwidth = max(1, w - 2 * mx - 2 * (s["padding"] + s["outline"]))
    lines = wrap(
        text,
        s["words"],
        s["chars"],
        lambda row: metrics.horizontalAdvance(row) <= maxwidth,
        exact=exact,
    )
    tokens = []
    bounds = QRectF()
    y = 0.0
    for row in lines:
        layout = QTextLayout(row, font)
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapMode.NoWrap)
        opt.setTextDirection(
            {
                "Auto": Qt.LayoutDirectionAuto,
                "RTL": Qt.RightToLeft,
                "LTR": Qt.LeftToRight,
            }[s["direction"]]
        )
        layout.setTextOption(opt)
        layout.beginLayout()
        line = layout.createLine()
        line.setLineWidth(100000)
        layout.endLayout()
        width = line.naturalTextWidth()
        x = {"Left": 0, "Center": -width / 2, "Right": -width}[
            s["align"]
        ] - line.naturalTextRect().left()
        start = 0
        pos = 0
        for word in split_tokens(row, exact):
            if row[pos : pos + 1] == " ":
                start += 1
                pos += 1
            # Qt's text offsets count UTF-16 code units, including surrogate pairs.
            length = len(word.encode("utf-16-le")) // 2
            path = QPainterPath()
            path.setFillRule(Qt.WindingFill)
            for run in layout.glyphRuns(start, length):
                raw = run.rawFont()
                for glyph_pos, index in zip(run.positions(), run.glyphIndexes()):
                    path.addPath(
                        raw.pathForGlyph(index).translated(glyph_pos + QPointF(x, y))
                    )
            rect = path.boundingRect()
            if not rect.isEmpty():
                bounds = bounds.united(rect)
            tokens.append(Token(path, rect, word))
            start += length
            pos += len(word)
        y += line.height() * s["spacing"] / 100
    ratio = min(
        1.0,
        maxwidth / max(1.0, bounds.width()),
        max(1, h - 2 * my - 2 * s["padding"]) / max(1.0, bounds.height()),
    )
    bw, bh = bounds.width() * ratio, bounds.height() * ratio
    inset = mx + s["padding"] + s["outline"]
    cx = {"Left": inset + bw / 2, "Right": w - inset - bw / 2, "Center": w / 2}[
        s["align"]
    ] + s["x"]
    edge = my + bh / 2 + s["padding"]
    cy = max(edge, min(h - edge, h * s["y"] / 100))
    transform = (
        QTransform()
        .translate(cx, cy)
        .scale(ratio, ratio)
        .translate(-bounds.center().x(), -bounds.center().y())
    )
    for tok in tokens:
        tok.path = transform.map(tok.path)
        tok.rect = tok.path.boundingRect()
    return tokens, transform.mapRect(bounds)


def softened(image, radius):
    # Resample only for explicitly requested soft focus.
    factor = 1 + radius
    small = image.scaled(
        max(1, image.width() // factor),
        max(1, image.height() // factor),
        Qt.IgnoreAspectRatio,
        Qt.SmoothTransformation,
    )
    return small.scaled(image.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def stroke(p, path, color, width):
    pen = QPen(color)
    pen.setWidthF(width)
    pen.setJoinStyle(Qt.RoundJoin)
    p.strokePath(path, pen)


def paint_text(p, token, s, color):
    path = token.path
    if s["shadow"]:
        d = s["shadow"]
        p.fillPath(path.translated(d * 0.45, d), QColor(0, 0, 0, 145))
    if s["glow"]:
        light = QColor(color)
        for i in range(6, 0, -1):
            light.setAlpha(12 + (6 - i) * 5)
            stroke(p, path, light, i * s["glow"] / 3)
    if s["outline"]:
        stroke(p, path, QColor(s["outline_color"]), 2 * s["outline"])
    p.fillPath(path, finish(color, token.rect, s["material"]))
    if s["bevel"]:
        bevel(p, token, s["bevel"])


def from_right(text, style):
    if style["direction"] != "Auto":
        return style["direction"] == "RTL"
    for c in text:
        direction = bidirectional(c)
        if direction in ("AL", "R", "L"):
            return direction != "L"
    return False


def box(p, s, rect):
    pad = s["padding"]
    c = QColor(s["background"])
    c.setAlphaF(s["background_opacity"] / 100)
    p.setBrush(c)
    p.setPen(Qt.NoPen)
    path = QPainterPath()
    path.addRoundedRect(rect.adjusted(-pad, -pad, pad, pad), s["radius"], s["radius"])
    p.drawPath(path)
    return path


class Renderer:
    def __init__(self, cues, style, size):
        self.cues = tuple(cues)
        self.starts = [c.start for c in cues]
        self.base = style.copy()
        self.s = self.base
        self.size = size
        self.cached = None
        self.hold = self.hold_key = None

    def frame(self, ms, solid=False, *, draft=False):
        key = None
        factor = 0.5 if draft else 1.0
        dimensions = tuple(round(d * factor) for d in self.size)
        image = QImage(*dimensions, QImage.Format_RGBA8888_Premultiplied)
        image.fill(Qt.transparent)
        i = bisect_right(self.starts, ms) - 1
        if i >= 0 and ms < self.cues[i].end and self.cues[i].text.strip():
            c = self.cues[i]
            if c != self.cached:
                self.s = c.look or self.base
                self.tokens, self.bounds = shape(
                    c.text, self.s, self.size, c.spaced_timing
                )
                self.words = c.words()
                self.camera_key = self.camera = self.hold = self.hold_key = None
                self.cached = c
            s = self.s
            if not (s["orbit"] or s["sheen"]) and s["effect"] in (
                "pop",
                "cinematic",
                "wipe",
                "reveal",
                "kinetic",
            ):
                # The static portion of a title can be reused without sampling
                # either the entrance or the exit at a different point in time.
                stagger = (
                    (len(self.words) - 1) * s["stagger"]
                    if s["effect"] in ("kinetic", "reveal", "pop")
                    else 0
                )
                if (
                    ms - c.start
                    >= (s["delay"] + s["duration"] + stagger) * 100 / s["speed"]
                    and c.end - ms >= s["exit"] * 100 / s["speed"]
                ):
                    key = (solid, draft)
                    if key == self.hold_key and self.hold is not None:
                        return QImage(self.hold)
            p = QPainter(image)
            try:
                p.scale(factor, factor)
                p.setRenderHint(QPainter.Antialiasing)
                self.compose(p, c, ms)
            finally:
                p.end()
            if self.s["blur"]:
                image = softened(image, self.s["blur"])
        if solid:
            p = QPainter(image)
            p.setCompositionMode(QPainter.CompositionMode_DestinationOver)
            p.fillRect(image.rect(), QColor(self.base["canvas"]))
            p.end()
        result = image.convertToFormat(QImage.Format_RGBA8888)
        if key is not None:
            self.hold_key, self.hold = key, QImage(result)
        return result

    def compose(self, p, c, ms):
        s = self.s
        fx = s["effect"]
        separate = fx in ("pop", "kinetic", "wave", "reveal", "flip")
        span = c.end - c.start
        unit = 100 / s["speed"]
        delay = min(span * 0.35, s["delay"] * unit)
        elapsed = ms - c.start - delay
        if elapsed < 0:
            return
        available = (span - delay) * 0.8
        total = s["duration"] + (len(self.tokens) - 1) * s["stagger"] * separate
        unit = min(unit, available / total)
        leave = min((span - delay) * 0.35, s["exit"] * 100 / s["speed"])
        out = ease("Ease In Out", (c.end - ms) / leave) if leave else 1.0
        duration = s["duration"] * unit
        amount = s["intensity"] / 100
        progress = ease(s["ease"], elapsed / duration) if span >= 84 else 1.0
        movement = 1 - out + (0 if separate else 1 - progress)
        center = self.bounds.center()
        p.translate(center)
        p.translate(
            s["travel_x"] * movement * amount, s["travel_y"] * movement * amount
        )
        p.rotate(s["rotation"] + movement * s["spin"] * amount)
        p.scale(s["scale"] / 100, s["scale"] / 100)
        p.translate(-center)
        base = p.worldTransform()
        if any(
            s[k]
            for k in (
                "z",
                "depth",
                "tilt_x",
                "tilt_y",
                "travel_z",
                "swing_x",
                "swing_y",
                "orbit",
            )
        ):
            # Camera motion covers a phrase even if the glyphs arrive in sequence.
            motion = (
                (2 - out - progress) * amount
                if any(s[k] for k in ("travel_z", "swing_x", "swing_y"))
                else 0.0
            )
            draft = p.device().width() < self.size[0]
            phase = 2 * pi * elapsed / max(1, span - delay)
            swing = s["orbit"] * amount
            dy = swing * sin(phase)
            dx = swing * 0.58 * sin(phase + pi * 0.5)
            key = (motion, draft, dx, dy)
            if key != self.camera_key:
                current = (
                    s
                    if not swing
                    else s
                    | dict(
                        tilt_y=s["tilt_y"] + dy,
                        tilt_x=s["tilt_x"] + dx,
                        z=s["z"] + swing * 5 * sin(phase - pi * 0.5),
                    )
                )
                self.camera = Camera(current, self.size, self.bounds, motion, draft)
                self.camera_key = key
            p.setWorldTransform(self.camera.front * base)
        alpha = s["opacity"] / 100 * out
        p.setOpacity(alpha * clamp(progress))
        active = next(
            (i for i, w in enumerate(self.words) if w.start <= ms < w.end), -1
        )
        clip = None
        if fx == "wipe":
            r = self.bounds.adjusted(
                -s["padding"] - 15,
                -s["padding"] - 15,
                s["padding"] + 15,
                s["padding"] + 15,
            )
            if from_right(c.text, s):
                r.setLeft(r.right() - r.width() * clamp(progress))
            else:
                r.setWidth(r.width() * clamp(progress))
            p.setClipRect(r)
        if s["background_opacity"]:
            if fx != "box":
                box(p, s, self.bounds)
            elif active >= 0:
                word = self.words[active]
                rect = self.tokens[active].rect
                if active and word.start == self.words[active - 1].end:
                    old = self.tokens[active - 1].rect
                    t = clamp(
                        ease(
                            s["ease"],
                            (ms - word.start)
                            / min(duration, (word.end - word.start) * 0.55),
                        )
                    )

                    rect = QRectF(
                        *(
                            a + (b - a) * t
                            for a, b in zip(old.getRect(), rect.getRect())
                        )
                    )
                clip = box(p, s, rect)
        emphasis = s["emphasis"].casefold().split()
        for i, token in enumerate(self.tokens):
            p.save()
            if self.camera and self.camera.sides:
                p.setWorldTransform(base)
            if separate:
                t = (
                    clamp((elapsed - i * s["stagger"] * unit) / duration)
                    if span >= 84
                    else 1.0
                )
                if t == 0:
                    p.restore()
                    continue
                u = ease(s["ease"], t)
                p.setOpacity(alpha * clamp(t * 2.5))
                d = (1 - u) * amount
                mid = token.rect.center()
                p.translate(mid)
                p.translate(d * s["travel_x"], d * s["travel_y"])
                p.rotate(d * s["spin"])
                if fx == "wave":
                    p.translate(
                        0,
                        amount
                        * sin((ms - c.start) * 0.005 - i * 0.83)
                        * s["size"]
                        * 0.093,
                    )
                if fx == "flip":
                    p.scale(1, max(0.035, 1 - 0.965 * d))
                    p.shear(0.24 * d, 0)
                if fx == "pop":
                    k = 1 + (pop(t, s["ease"]) - 1) * amount
                    p.scale(k, k)
                p.translate(-mid)
            word = self.words[i]
            word_progress = clamp((ms - word.start) / max(1, word.end - word.start))
            if fx == "build":
                if ms < word.start:
                    p.restore()
                    continue
                attack = clamp(
                    (ms - word.start)
                    / max(1, min(duration, (word.end - word.start) * 0.52))
                )
                p.setOpacity(alpha * (0.25 + 0.75 * attack))
                p.translate(
                    0, (1 - ease("Ease Out", attack)) * s["size"] * 0.19 * amount
                )
            if fx == "lift" and active == i:
                rise = amount * sin(pi * word_progress)
                p.translate(0, -0.165 * s["size"] * rise)
                mid = token.rect.center()
                p.translate(mid)
                p.rotate(-3 * rise)
                p.scale(1 + 0.045 * rise, 1 + 0.045 * rise)
                p.translate(-mid)
            if fx == "trail":
                p.save()
                for copy in (3, 2, 1):
                    p.save()
                    p.setOpacity(alpha * (0.21 - 0.043 * copy))
                    offset = (
                        (0.041 + 0.09 * (1 - clamp(progress)))
                        * s["size"]
                        * amount
                        * copy
                    )
                    p.translate(
                        offset * (-1 if from_right(c.text, s) else 1), offset * 0.68
                    )
                    p.fillPath(token.path, QColor(s["active"]))
                    p.restore()
                p.restore()
            if fx == "track" and active == i:
                r = token.rect
                p.save()
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(s["active"]))
                radius = max(2.6, s["size"] * 0.05)
                u = 1 - word_progress if from_right(token.text, s) else word_progress
                p.drawEllipse(
                    QPointF(r.left() + u * r.width(), r.bottom() + radius * 1.9),
                    radius,
                    radius,
                )
                p.restore()
            if fx == "pulse" and active == i:
                mid = token.rect.center()
                scale = 1 + 0.108 * amount * sin(pi * word_progress)
                p.translate(mid)
                p.scale(scale, scale)
                p.translate(-mid)
            if self.camera and self.camera.sides:
                # Draw the glyph's back-to-front cross sections in camera space.
                transform = p.worldTransform()
                volume(p, self.camera, token.path)
                p.setWorldTransform(self.camera.front * transform)
            if fx == "reveal" and t < 1:
                region = token.rect.adjusted(-10, -10, 10, 10)
                region.setTop(region.bottom() - region.height() * clamp(u))
                p.setClipRect(region, Qt.IntersectClip)
            highlight = (
                (
                    fx
                    in ("viral", "pulse", "underline", "wave", "lift", "track", "build")
                    and active == i
                )
                or (fx == "karaoke" and ms >= word.end)
                or token.text.casefold() in emphasis
            )
            paint_text(p, token, s, QColor(s["active" if highlight else "color"]))
            if s["sheen"]:
                phase = clamp((elapsed / max(1, span - delay) - 0.09) / 0.83)
                glint(
                    p,
                    token.path,
                    self.bounds,
                    1 - phase if from_right(c.text, s) else phase,
                    s["sheen"],
                )
            if active == i and fx in ("karaoke", "underline"):
                right = from_right(token.text, s)
                rect = QRectF(token.rect)
                factor = (
                    word_progress
                    if fx == "karaoke"
                    else 0.12 + 0.88 * ease(s["ease"], word_progress)
                )
                if right:
                    rect.setLeft(rect.right() - factor * rect.width())
                else:
                    rect.setWidth(factor * rect.width())
                if fx == "karaoke":
                    p.setClipRect(rect, Qt.IntersectClip)
                    p.fillPath(
                        token.path,
                        finish(QColor(s["active"]), token.rect, s["material"]),
                    )
                else:
                    bar = QRectF(
                        rect.left(),
                        rect.bottom() + max(3, s["size"] * 0.065),
                        rect.width(),
                        max(2.0, s["size"] * 0.056),
                    )
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(s["active"]))
                    p.drawRoundedRect(bar, bar.height() * 0.5, bar.height() * 0.5)
            if clip and clip.boundingRect().intersects(token.rect):
                # Keep letters legible as the rounded highlight sweeps between words.
                p.setClipPath(clip)
                p.fillPath(token.path, QColor(s["active"]))
            p.restore()
