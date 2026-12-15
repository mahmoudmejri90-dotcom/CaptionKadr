"""Pointer-sensitive source and timeline edits for the two media lanes."""

from dataclasses import replace

from .sequence import LIMIT, length, ordered


def adjacent(clips, left, right):
    return (
        0 <= left < right < len(clips)
        and right == left + 1
        and (clips[left].kind == "voice") == (clips[right].kind == "voice")
        and clips[right].gap == 0
    )


def operation(clips, i, a, b, at, rate, upper):
    """T mode. The center of a shared edit rolls, either side ripples."""
    distance = min(13, (b - a) / rate * 0.25)
    left = at < (a + b) / 2
    d = (at - a if left else b - at) / rate
    if d < distance:
        k = i if left else i + 1
        motion = (
            "roll"
            if d <= min(3, distance / 2) and adjacent(clips, k - 1, k)
            else "ripple"
        )
        return motion + ("-left" if left else "-right")
    return "slip" if upper else "slide"


def _head(c, delta):
    return replace(
        c,
        start=0 if c.kind == "photo" else c.start + delta,
        duration=c.duration - delta,
    )


def _tail(c, delta):
    return replace(c, duration=c.duration + delta)


def _head_limit(c):
    return c.source - c.duration if c.kind == "photo" else c.start


def _tail_limit(c):
    return c.source - c.start - c.duration


def smart_trim(clips, index, mode, delta, minimum):
    result = list(clips)
    current = clips[index]

    def available(c):
        return max(0, c.duration - minimum)

    if mode == "slip":
        if current.kind != "photo":
            start = max(
                0, min(current.source - current.duration, current.start - delta)
            )
            result[index] = replace(current, start=start)
    elif mode == "slide" or mode.startswith("roll-"):
        left = index - 1 if mode in ("slide", "roll-left") else index
        right = index + 1 if mode in ("slide", "roll-right") else index
        if not adjacent(clips, left, left + 1) or not adjacent(clips, right - 1, right):
            return tuple(clips)
        before, after = clips[left], clips[right]
        delta = max(
            -min(available(before), _head_limit(after)),
            min(min(_tail_limit(before), available(after)), delta),
        )
        result[left], result[right] = _tail(before, delta), _head(after, delta)
    elif mode == "ripple-left":
        delta = max(
            -min(_head_limit(current), LIMIT - length(clips)),
            min(delta, available(current)),
        )
        result[index] = _head(current, delta)
    elif mode == "ripple-right":
        delta = max(
            -available(current), min(delta, _tail_limit(current), LIMIT - length(clips))
        )
        result[index] = _tail(current, delta)
    else:
        raise ValueError("Unknown trim operation")
    return ordered(result)
