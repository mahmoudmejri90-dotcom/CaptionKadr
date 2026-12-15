"""Resolution-independent application mark for the editor and Windows shell."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)


def ramp(x1, y1, x2, y2, *stops):
    gradient = QLinearGradient(x1, y1, x2, y2)
    for i, color in enumerate(stops):
        gradient.setColorAt(i / (len(stops) - 1), QColor(color))
    return gradient


def mark(size):
    # Supersample even at the smallest icon sizes
    img = QPixmap(512, 512)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2, 2)
    tile = QPainterPath()
    tile.addRoundedRect(QRectF(5, 5, 246, 246), 55, 55)
    p.fillPath(tile, ramp(40, 5, 207, 251, "#242f48", "#0c142b", "#19182f"))
    p.setClipPath(tile)
    for x, y, ink in [(1, 17, "#7633d5bb"), (224, 250, "#783c27cb")]:
        soft = QRadialGradient(x, y, 200)
        soft.setColorAt(0, QColor(ink))
        soft.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillPath(tile, soft)
    p.setClipping(False)
    p.setPen(QPen(ramp(8, 2, 187, 256, "#94eeda", "#3c4d6a", "#514393"), 3.2))
    p.drawPath(tile)
    p.setPen(Qt.NoPen)

    def shard(points, brush, radius=5):
        path = QPainterPath(QPointF(*points[0]))
        for point in points[1:]:
            path.lineTo(*point)
        path.closeSubpath()
        p.setPen(QPen(brush, radius, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(brush)
        p.drawPath(path)

    # Folded M with a subtitle baseline
    shard(
        [(178, 61), (216, 61), (191, 171), (154, 171)],
        ramp(160, 75, 190, 170, "#6b53d6", "#aca0ff"),
    )
    shard(
        [(76, 61), (105, 61), (134, 115), (112, 148)],
        ramp(84, 60, 117, 145, "#72f5d3", "#0ea69f", "#0c827f"),
    )
    shard(
        [(112, 148), (178, 61), (216, 61), (147, 148)],
        ramp(119, 146, 205, 60, "#36eac6", "#62dcfa", "#a49dff"),
    )
    shard(
        [(62, 61), (101, 61), (73, 171), (35, 171)],
        ramp(62, 61, 75, 171, "#a2ffdf", "#2be2bd"),
    )
    if size >= 24:
        p.setPen(Qt.NoPen)
        p.setBrush(ramp(38, 199, 107, 199, "#36e2bd", "#68dcee"))
        p.drawRoundedRect(35, 190, 70, 13, 6.5, 6.5)
        p.setBrush(ramp(116, 199, 188, 199, "#73ceed", "#bc9dff"))
        p.drawRoundedRect(116, 190, 72, 13, 6.5, 6.5)
    p.end()
    return img.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def logo():
    icon = QIcon()
    for size in (16, 24, 28, 32, 40, 48, 64, 96, 128, 256):
        icon.addPixmap(mark(size))
    return icon


def build_ico(path):
    """Write a multi-resolution PNG-compressed ICO without an image dependency."""
    import struct

    from PySide6.QtCore import QBuffer, QIODevice

    sizes = (16, 20, 24, 28, 32, 40, 48, 64, 96, 128, 256)
    header = struct.pack("<HHH", 0, 1, len(sizes))
    images = b""
    for size in sizes:
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        if not mark(size).save(buf, "PNG"):
            raise ValueError("PNG codec unavailable")
        data = bytes(buf.data())
        header += struct.pack(
            "<BBBBHHII",
            size % 256,
            size % 256,
            0,
            0,
            1,
            32,
            len(data),
            6 + 16 * len(sizes) + len(images),
        )
        images += data
    path.write_bytes(header + images)


if __name__ == "__main__":
    from pathlib import Path

    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    build_ico(Path(__file__).resolve().parents[1] / "docs" / "app.ico")
