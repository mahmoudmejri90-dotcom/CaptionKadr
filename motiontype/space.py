"""Pinhole camera and extruded vector glyphs. All dimensions are in canvas pixels."""

from math import ceil, cos, radians, sin

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QLinearGradient, QPen, QTransform


class Camera:
    """Rotate around the caption centre and project parallel glyph slices onto the image."""

    def __init__(self, style, size, bounds, motion, draft=False):
        self.focus = max(2250, max(size) * 1.5)
        self.c = bounds.center()
        self.z = max(
            -5600, min(self.focus * 0.42, style["z"] + motion * style["travel_z"])
        )
        ax, ay = (
            radians(
                max(-83, min(83, style[f"tilt_{a}"] + motion * style[f"swing_{a}"]))
            )
            for a in ("x", "y")
        )
        self.sx, self.cx = sin(ax), cos(ax)
        self.sy, self.cy = sin(ay), cos(ay)
        self.front = self.plane(0)
        self.sides = []
        depth = style["depth"]
        if depth:
            # Subpixel steps avoid stripes along the projected silhouette. The
            # projected displacement grows as the near side approaches the lens.
            back = self.plane(depth)
            distance = max(
                (self.front.map(pt) - back.map(pt)).manhattanLength()
                for pt in (
                    bounds.topLeft(),
                    bounds.topRight(),
                    bounds.bottomLeft(),
                    bounds.bottomRight(),
                )
            )
            count = max(
                1, min(16 if draft else 160, ceil(distance * (0.42 if draft else 1.15)))
            )
            side = QColor(style["side_color"])
            for j in range(count, 0, -1):
                t = j / count
                level = 0.60 + 0.52 * (1 - t) + 0.16 * cos(5 * t)
                self.sides.append((self.plane(depth * t), tinted(side, level)))

    def plane(self, depth):
        # In homogeneous coordinates the divisor is 1 - cameraZ/focalLength.
        # Depth runs behind the front face along the rotated local normal.
        a, b, c, d = self.cy, self.sy * self.sx, 0.0, self.cx
        g, h = self.sy / self.focus, -self.cy * self.sx / self.focus
        k = 1 - (self.z - depth * self.cy * self.cx) / self.focus
        projected = QTransform(
            a,
            c,
            g,
            b,
            d,
            h,
            -depth * self.sy * self.cx,
            depth * self.sx,
            k,
        )
        return (
            QTransform.fromTranslate(-self.c.x(), -self.c.y())
            * projected
            * QTransform.fromTranslate(self.c.x(), self.c.y())
        )


def tinted(color, amount):
    return QColor.fromRgbF(*(min(1.0, comp * amount) for comp in color.getRgbF()[:3]))


def finish(color, rect, material):
    if material == "Flat":
        return color
    ramp = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    if material in ("Prism", "Opal", "Ice"):
        colors = {
            "Opal": ("#fae5ff", "#90fff2", "#fefcda", "#f8c6fe", "#c8cfff"),
            "Prism": ("#46f1ff", "#6e85ff", "#fda3e6", "#ffbf78", "#a1fcff"),
            "Ice": ("#ebfdff", "#72b8d9", "#efffff", "#5283a7", "#bff6fe"),
        }[material]
        ramp = QLinearGradient(rect.topLeft(), rect.bottomRight())
        for i, code in enumerate(colors):
            tint = QColor(code)
            ramp.setColorAt(
                i / 4,
                QColor.fromRgbF(
                    *(
                        a * 0.64 + b * 0.36
                        for a, b in zip(tint.getRgbF()[:3], color.getRgbF()[:3])
                    )
                ),
            )
        return ramp
    stops = {
        "Foil": [
            (0, 0.65),
            (0.14, 1.33),
            (0.23, 0.85),
            (0.38, 1.5),
            (0.45, 0.69),
            (0.65, 1.07),
            (0.84, 0.52),
            (1, 1.39),
        ],
        "Velvet": [(0, 0.42), (0.26, 1.08), (0.54, 0.96), (0.94, 0.46), (1, 0.84)],
        "Enamel": [
            (0, 1.55),
            (0.17, 1.18),
            (0.21, 0.96),
            (0.77, 0.83),
            (0.96, 1.07),
            (1, 0.55),
        ],
        "Satin": [(0, 1.36), (0.28, 1.03), (0.83, 0.79), (1, 0.97)],
        "Chrome": [
            (0, 0.66),
            (0.11, 1.5),
            (0.37, 1.03),
            (0.47, 0.76),
            (0.49, 1.4),
            (0.515, 0.38),
            (0.63, 0.58),
            (0.91, 1.26),
            (1, 0.78),
        ],
        "Glass": [
            (0, 1.55),
            (0.15, 1.1),
            (0.48, 1),
            (0.51, 0.71),
            (0.82, 0.89),
            (1, 1.37),
        ],
    }
    for pos, amount in stops[material]:
        ink = tinted(color, amount)
        if amount > 1:
            mix = min(1.0, (amount - 1) * 1.2)
            ink = QColor.fromRgbF(*(v + (1 - v) * mix for v in ink.getRgbF()[:3]))
        ramp.setColorAt(pos, ink)
    return ramp


def glint(p, path, bounds, progress, power):
    width = max(24, bounds.width() * 0.18)
    center = bounds.left() - width + (bounds.width() + width * 2) * progress
    y = bounds.center().y()
    sweep = QLinearGradient(
        center - width, y + width * 0.26, center + width, y - width * 0.26
    )
    for pos, alpha in (
        (0, 0),
        (0.26, 0.11),
        (0.47, 0.61),
        (0.55, 0.38),
        (0.64, 0.08),
        (1, 0),
    ):
        sweep.setColorAt(pos, QColor(255, 255, 255, round(alpha * power * 2.55)))
    p.fillPath(path, sweep)


def volume(p, camera, path):
    for plane, color in camera.sides:
        p.fillPath(plane.map(path), color)


def bevel(p, token, width):
    # Thin opposed specular edges, clipped inside the visible face
    r = token.rect
    gradient = QLinearGradient(r.topLeft(), r.bottomLeft())
    gradient.setColorAt(0, QColor(255, 255, 255, 205))
    gradient.setColorAt(0.39, QColor(255, 255, 255, 68))
    gradient.setColorAt(0.58, QColor(0, 0, 0, 24))
    gradient.setColorAt(1, QColor(12, 9, 26, 153))
    p.save()
    p.setClipPath(token.path, Qt.IntersectClip)
    p.strokePath(
        token.path, QPen(gradient, 2 * width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    )
    p.restore()
