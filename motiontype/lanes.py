"""Paint only visible captions and use the same clock as pointer hit-testing."""

from bisect import bisect_right
from math import ceil, log10

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF

from .brand import ramp
from .cues import stamp
from .selection import tint as style_tint
from .sequence import positions
from .timeline import pretty_font


def draw_lanes(t, p):
    p.setRenderHint(QPainter.Antialiasing)
    w = t.width() - 9
    rate = t.rate

    def x(ms):
        return 9 + (ms - t.offset) / rate

    brushes = {}
    end = t.offset + t.span
    cues, clips = t.cues, t.clips
    picked, ids = t.pending_set if t.pending_set is not None else (t.picked, t.clip_ids)
    if t.trial:
        lane, items, i, j = t.trial
        if lane == "copy":
            pass
        elif lane == "group":
            cues, clips = items
        elif lane in ("video", "audio"):
            clips = items
        else:
            cues = items
            if len(picked) < 2:
                picked = {i}
    for name, (y, h) in t.lanes.items():
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#111825" if name != "audio" else "#1d2036"))
        p.drawRoundedRect(QRectF(8, y, w - 7, h), 5, 5)
    p.setFont(pretty_font(11, False, True))
    raw = max(1000 / t.fps, t.rate * 94)
    power = 10 ** (ceil(log10(raw)) - 1)
    step = next(n * power for n in (1, 2, 5, 10) if n * power >= raw)
    tick = (t.offset // step) * step
    while tick < end:
        if 7 <= x(tick) < w - 59:
            m, sec = divmod(tick / 1000, 60)
            txt = (
                f"{int(m):02}:{sec:06.3f}"
                if step < 1000
                else f"{int(m):02}:{int(sec):02}"
            )
            p.setPen(QColor("#a0b1c9"))
            p.drawText(QPointF(x(tick) + 2, 14), txt)
        for j in range(5):
            xx = x(tick + j * step / 5)
            if xx < 8 or xx > w:
                continue
            p.setPen(QColor("#495776" if not j else "#343e54"))
            p.drawLine(QPointF(xx, 22 if j else 18), QPointF(xx, 26))
            if not j:
                p.setPen(QColor(117, 148, 180, 30))
                p.drawLine(QPointF(xx, 29), QPointF(xx, t.height() - 2))
        tick += step

    def block(lane, i, j, a, b, title, selected, shade, mark, empty=False, tag=None):
        left = max(9, x(a))
        right = min(w, x(b))
        if right <= left:
            return
        y, h = t.lanes[lane]
        wide = right - left
        r = QRectF(left, y + 1, max(1, wide - 2), h - 2)
        hot = t.hover is not None and t.hover[:3] == (lane, i, j)
        key = lane, shade
        if key not in brushes:
            brushes[key] = QBrush(ramp(0, y, 0, y + h, *shade))
        brush = brushes[key]
        if wide <= 1 and not (selected or hot):
            # A subpixel cue has no legible corners or text. Keep the same
            # one-pixel minimum, translucent edges and vertical gradient.
            p.fillRect(r, brush)
            return
        active = a <= t.ms < b
        if selected or hot:
            p.setPen(QPen(QColor("#ffffff" if hot else mark), 1.25))
        else:
            p.setPen(Qt.NoPen)
        p.setBrush(brush)
        p.drawRoundedRect(r, min(5, wide / 4), min(5, wide / 4))
        if wide < 6:
            return
        p.save()
        p.setClipRect(r)
        if lane != "word" and wide > 12:
            p.fillRect(QRectF(left + 2, y + 6, 2, h - 12), QColor(mark))
        if selected or hot:
            for side in (left + 4, right - 7):
                if wide > 16:
                    p.fillRect(QRectF(side, y + h * 0.31, 1.5, h * 0.38), QColor(mark))
        if lane == "cue" and cues[i].look and wide > 18:
            p.fillRect(
                QRectF(left + 6, y + h - 4, min(wide - 12, 42), 2),
                QColor(style_tint(cues[i].look)),
            )
        if lane == "video" and wide > 116 and clips[i].path in getattr(t, "thumbs", {}):
            pix = t.thumbs[clips[i].path].pixmap(88, 52)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawPixmap(QRectF(left + 7, y + 3, 43, 24), pix, QRectF(pix.rect()))
            r = r.adjusted(47, 0, 0, 0)
            wide -= 47
        if wide > 12:
            isword = lane == "word"
            p.setFont(
                pretty_font(
                    11 if isword or wide < 59 else 12, selected or active or empty
                )
            )
            p.setPen(
                QColor(
                    "#ffce82"
                    if empty
                    else "#0b1821"
                    if isword and active
                    else "#eef8ff"
                    if selected or active
                    else "#d4e2fa"
                )
            )
            inset = 8 if wide > 50 else 4
            available = int(wide - 2 * inset - 3)
            text = p.fontMetrics().elidedText(
                " ".join(title.split()), Qt.ElideRight, max(1, available)
            )
            if empty and wide < 60:
                text = "!"
            p.drawText(
                r.adjusted(inset, 0, -inset, 0),
                Qt.AlignVCenter
                | (Qt.AlignLeft if wide > 60 and not isword else Qt.AlignHCenter),
                text,
            )
            if tag and available > p.fontMetrics().horizontalAdvance(title) + 56:
                p.setFont(pretty_font(10, True, True))
                p.setPen(QColor(mark))
                p.drawText(
                    r.adjusted(0, 0, -11, 0), Qt.AlignRight | Qt.AlignVCenter, tag
                )
        p.restore()

    start = bisect_right(cues, t.offset, key=lambda c: c.end)
    for i in range(start, len(cues)):
        c = cues[i]
        if c.start >= end:
            break
        empty = not c.text.strip()
        selected = i in picked and (t.pending_set is not None or not t.word_key)
        active = c.start <= t.ms < c.end
        colors = (
            ("#74452d", "#4d312a")
            if empty
            else ("#235b61", "#194148")
            if selected
            else ("#324f78", "#253e64")
            if active
            else ("#403863", "#2f2b4c")
            if c.look
            else ("#2a4160", "#213550")
        )
        ink = (
            "#ffb565"
            if i in t.issues or empty
            else "#55f2d0"
            if selected
            else style_tint(c.look)
            if c.look
            else "#78b5ff"
        )
        block(
            "cue",
            i,
            None,
            c.start,
            c.end,
            ("⚠  " + t.t("Empty")) if empty else c.text,
            selected,
            colors,
            ink,
            empty,
            f"{(c.end - c.start) / 1000:.2f}s",
        )
        if "word" in t.lanes:
            for j, word in enumerate(c.words()):
                on = word.start <= t.ms < word.end
                sel = t.word_key == (i, j)
                block(
                    "word",
                    i,
                    j,
                    word.start,
                    word.end,
                    word.text,
                    sel,
                    ("#91f8d6", "#4ce1be")
                    if on
                    else ("#20615c", "#174e4f")
                    if sel
                    else ("#243c44", "#1d313b"),
                    "#75f3d6",
                )
    if "audio" in t.lanes:
        y, h = t.lanes["audio"]
        p.setPen(Qt.NoPen)
        p.setBrush(ramp(0, y, 0, y + h, "#292643", "#20233a"))
        p.drawRoundedRect(QRectF(9, y, max(0, min(w, x(t.media_ms)) - 9), h), 5, 5)
        p.setRenderHint(QPainter.Antialiasing, False)
        for col in range(9, int(min(w, x(t.media_ms))), 2):
            k = round((t.offset + t.rate * (col - 9)) / 20)
            if k >= len(t.peaks):
                break
            peak = max(
                t.peaks[k : max(k + 1, round((t.offset + t.rate * (col - 7)) / 20))],
                default=0,
            )
            amp = round((peak / 255) ** 0.58 * (h * 0.46))
            p.setPen(QColor("#70decd" if col < x(t.ms) else "#baa9fd"))
            p.drawLine(col, y + h // 2 - amp, col, y + h // 2 + amp)
        p.setRenderHint(QPainter.Antialiasing)
    for i, c, a, b in positions(clips):
        if a >= end or b < t.offset:
            continue
        on = c.uid in ids
        if c.kind == "voice" and "audio" in t.lanes:
            y, h = t.lanes["audio"]
            left = max(9, x(a))
            right = min(w, x(b))
            p.setPen(QPen(QColor("#ffda84" if on else "#7062a9"), 1.5 if on else 1))
            p.setBrush(QColor(137, 111, 250, 22) if on else Qt.NoBrush)
            p.drawRoundedRect(
                QRectF(left, y + 1, max(1, right - left - 1), h - 2), 4, 4
            )
            if right - left > 80:
                p.setFont(pretty_font(11, True))
                txt = p.fontMetrics().elidedText(
                    "♫  " + c.title + (f"   {c.gain}%" if c.gain != 100 else ""),
                    Qt.ElideMiddle,
                    int(min(180, right - left - 25)),
                )
                badge = QRectF(
                    left + 5, y + 4, p.fontMetrics().horizontalAdvance(txt) + 14, 20
                )
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(23, 22, 47, 215))
                p.drawRoundedRect(badge, 4, 4)
                p.setPen(QColor("#e3dcff"))
                p.drawText(badge, Qt.AlignCenter, txt)
        elif c.kind != "voice" and "video" in t.lanes:
            tag = "▧" if c.kind == "photo" else "▶"
            block(
                "video",
                i,
                None,
                a,
                b,
                f" {tag}   {c.title}",
                on,
                ("#3c3657", "#312d4e") if c.kind == "photo" else ("#1b4664", "#1a3455"),
                "#ffda84" if on else "#72b9ff",
                not c.path,
                f"{c.duration / 1000:.2f}s",
            )
    trim_hit = t.drag or t.hover
    if t.mode == "T" and trim_hit and trim_hit[0] in ("video", "audio"):
        lane, i, _, a, b, op = trim_hit
        y, h = t.lanes[lane]
        left, right = max(8, x(a)), min(w, x(b))
        name = t.t(op.split("-")[0].title() + " tool")
        if op == "slip" and t.trial and t.trial[0] in ("video", "audio"):
            name += "   " + stamp(clips[i].start)
        p.setFont(pretty_font(11, True))
        if op.endswith(("left", "right")):
            xx = x(a if op.endswith("left") else b)
            p.fillRect(QRectF(xx - 2, y, 4, h), QColor("#ffba74"))
        if right - left > p.fontMetrics().horizontalAdvance(name) + 12:
            rect = QRectF(left + 3, y + 3, right - left - 6, h - 6)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(13, 25, 36, 232))
            p.drawRoundedRect(rect, 3, 3)
            p.setPen(QColor("#ffcc8a"))
            p.drawText(rect, Qt.AlignCenter, name)
    if t.box is not None:
        p.setPen(QPen(QColor("#86c5ff"), 1.25))
        p.setBrush(QColor(92, 175, 255, 52))
        p.drawRoundedRect(t.box, 2, 2)
    if t.blade and t.blade[1] in t.lanes:
        pos, lane = t.blade
        y, h = t.lanes[lane]
        p.setPen(QPen(QColor("#ff9a7f"), 1.8, Qt.DashLine))
        p.drawLine(QPointF(pos, y), QPointF(pos, y + h))
    if t.offset <= t.ms <= end:
        pos = x(t.ms)
        p.setPen(QPen(QColor("#67f6d0"), 1.7))
        p.drawLine(QPointF(pos, 4), QPointF(pos, t.height() - 2))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#67f6d0"))
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(pos + dx, y)
                    for dx, y in [(-6, 1), (6, 1), (6, 10), (0, 17), (-6, 10)]
                ]
            )
        )
    if t.hint or t.drop is not None:
        ms, delta = t.hint if t.hint else (t.drop, None)
        pos = x(ms)
        tint = QColor("#ffcb7b" if delta is not None else "#75e0ff")
        p.setPen(QPen(tint, 1.6, Qt.DashLine))
        p.drawLine(QPointF(pos, 5), QPointF(pos, t.height() - 1))
        box = QRectF(max(1, min(w - 186, pos - 93)), 0, 186, 24)
        p.setPen(Qt.NoPen)
        p.setBrush(tint)
        p.drawRoundedRect(box, 5, 5)
        p.setFont(pretty_font(12, True, True))
        p.setPen(QColor("#111526"))
        p.drawText(
            box,
            Qt.AlignCenter,
            stamp(ms) + (f"   {delta:+} ms" if delta is not None else ""),
        )
