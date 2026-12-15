"""Built-in reference plate, painted at monitor size and never passed to export."""

from math import sin
from random import Random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

from .brand import ramp


def landscape(size):
    w, h = size.width(), size.height()
    plate = QPixmap(size)
    plate.fill(QColor("#0c1429"))
    p = QPainter(plate)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    sky = QLinearGradient(0, 0, 0, h)
    for loc, color in [
        (0, "#192747"),
        (0.18, "#576297"),
        (0.34, "#b486a7"),
        (0.47, "#ffb998"),
        (0.53, "#ffce9c"),
        (1, "#251e48"),
    ]:
        sky.setColorAt(loc, QColor(color))
    p.fillRect(plate.rect(), sky)
    x, y = w * 0.68, h * 0.357
    halo = QRadialGradient(x, y, 0.43 * h)
    for pos, color in [
        (0, "#fffee1bd"),
        (0.3, "#93ffb46f"),
        (0.75, "#22ffb7a2"),
        (1, "#00ffb185"),
    ]:
        halo.setColorAt(pos, QColor(color))
    p.fillRect(plate.rect(), halo)
    rnd = Random(931)
    for _ in range(82):
        r = rnd.uniform(0.35, 1.2)
        p.setBrush(QColor(223, 238, 253, rnd.randint(25, 140)))
        p.drawEllipse(QPointF(rnd.random() * w, rnd.random() ** 2 * h * 0.28), r, r)
    sun = min(h * 0.074, w * 0.10)
    p.setBrush(ramp(0, y - sun, 0, y + sun, "#ffffe7", "#ffd6a9"))
    p.drawEllipse(QPointF(x, y), sun, sun)
    for _ in range(28):
        u = rnd.uniform(-0.05, 1) * w
        v = rnd.uniform(0.24, 0.46) * h
        p.setBrush(QColor(252, 202, 185, rnd.randint(10, 36)))
        p.drawEllipse(
            QPointF(u, v), rnd.uniform(0.02, 0.18) * w, rnd.uniform(0.0006, 0.0035) * h
        )

    # Layer silhouettes with a deterministic broken ridge line
    def ridge(points, top, bottom, noise):
        shape = QPainterPath(QPointF(0, h))
        for (a, ya), (b, yb) in zip(points, points[1:]):
            segments = max(2, round((b - a) * w / 2))
            for i in range(segments):
                t = i / segments
                u = a * (1 - t) + b * t
                jitter = noise * (
                    0.43 * sin(u * 106)
                    + 0.24 * sin(u * 217)
                    + 0.16 * sin(u * 432)
                    + 0.22 * rnd.uniform(-1, 1)
                )
                shape.lineTo(w * u, h * ((1 - t) * ya + t * yb + jitter))
        shape.lineTo(w, points[-1][1] * h)
        shape.lineTo(w, h)
        shape.closeSubpath()
        p.fillPath(
            shape,
            ramp(
                0,
                min(a[1] for a in points) * h,
                0,
                max(a[1] for a in points) * h,
                top,
                bottom,
            ),
        )

    ridge(
        [
            (0, 0.37),
            (0.12, 0.31),
            (0.22, 0.42),
            (0.34, 0.35),
            (0.42, 0.41),
            (0.52, 0.38),
            (0.59, 0.44),
            (0.71, 0.485),
            (0.84, 0.405),
            (0.94, 0.46),
            (1, 0.36),
        ],
        "#776890",
        "#e2a1a3",
        0.015,
    )
    ridge(
        [
            (0, 0.31),
            (0.07, 0.355),
            (0.16, 0.403),
            (0.205, 0.394),
            (0.316, 0.485),
            (0.44, 0.44),
            (0.56, 0.50),
            (0.66, 0.53),
            (0.77, 0.48),
            (0.89, 0.438),
            (1, 0.34),
        ],
        "#464e80",
        "#93789d",
        0.012,
    )
    ridge(
        [
            (0, 0.405),
            (0.06, 0.415),
            (0.18, 0.49),
            (0.24, 0.485),
            (0.37, 0.556),
            (0.5, 0.51),
            (0.625, 0.575),
            (0.78, 0.514),
            (0.85, 0.44),
            (0.91, 0.41),
            (1, 0.397),
        ],
        "#253660",
        "#736790",
        0.011,
    )
    lake = h * 0.535
    p.fillRect(
        QRectF(0, lake, w, h - lake),
        ramp(0, lake, 0, h, "#aa899f", "#494d76", "#152338", "#0b1521"),
    )
    for j in range(280):
        d = rnd.random() ** 2
        start = x + rnd.gauss(0, 0.045 + 0.017 * d) * w
        p.fillRect(
            QRectF(
                start,
                lake + d * h * 0.217,
                rnd.uniform(1, w * 0.028),
                0.4 + rnd.random() * 0.8,
            ),
            QColor(255, 211, 165, int((1 - d) * 145)),
        )
    ridge(
        [
            (0, 0.385),
            (0.08, 0.45),
            (0.14, 0.506),
            (0.22, 0.525),
            (0.34, 0.596),
            (0.565, 0.637),
            (0.635, 0.604),
            (0.78, 0.567),
            (0.92, 0.469),
            (1, 0.435),
        ],
        "#1b294d",
        "#344565",
        0.009,
    )
    # A narrow ribbon of reflected light
    channel = QPainterPath(QPointF(0.609 * w, lake))
    channel.cubicTo(0.68 * w, 0.55 * h, 0.44 * w, 0.572 * h, 0.55 * w, 0.60 * h)
    channel.cubicTo(0.75 * w, 0.646 * h, 0.42 * w, 0.66 * h, 0.30 * w, 0.73 * h)
    channel.lineTo(0.48 * w, 0.73 * h)
    channel.cubicTo(0.50 * w, 0.68 * h, 0.77 * w, 0.638 * h, 0.58 * w, 0.596 * h)
    channel.cubicTo(0.50 * w, 0.58 * h, 0.71 * w, 0.56 * h, 0.70 * w, lake)
    p.fillPath(channel, ramp(0, lake, 0, h * 0.73, "#c699a0", "#606189", "#223454"))
    ridge(
        [
            (0, 0.46),
            (0.13, 0.543),
            (0.21, 0.566),
            (0.29, 0.64),
            (0.39, 0.64),
            (0.51, 0.729),
            (0.71, 0.635),
            (0.79, 0.58),
            (0.9, 0.526),
            (1, 0.46),
        ],
        "#14243e",
        "#162844",
        0.012,
    )
    ridge(
        [
            (0, 0.552),
            (0.075, 0.579),
            (0.16, 0.66),
            (0.25, 0.67),
            (0.36, 0.785),
            (0.44, 0.843),
            (0.63, 0.734),
            (0.74, 0.715),
            (0.86, 0.601),
            (1, 0.538),
        ],
        "#0c1d35",
        "#0f1d30",
        0.009,
    )
    p.fillRect(
        plate.rect(), ramp(0, 0.42 * h, 0, h, "#00101930", "#69101b2b", "#db080f1d")
    )
    p.setPen(QPen(QColor(56, 50, 79, 196), max(1, h * 0.0028)))
    for u, v, s in [(0.35, 0.274, 1), (0.39, 0.252, 0.74), (0.415, 0.29, 0.51)]:
        bird = QPainterPath(QPointF(u * w - 9 * s, v * h - 3 * s))
        bird.quadTo(u * w - 3 * s, v * h - 3 * s, u * w, v * h + 1 * s)
        bird.quadTo(u * w + 3 * s, v * h - 4 * s, u * w + 8 * s, v * h - 4 * s)
        p.drawPath(bird)
    p.end()
    return plate
