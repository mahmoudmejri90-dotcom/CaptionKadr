"""Non-destructive timeline operations, in milliseconds."""

from bisect import bisect_left
from dataclasses import replace

from .cues import Word, tokens, validate
from .editing import shift
from .sequence import LIMIT


def displaced(c, delta):
    return replace(
        c,
        start=c.start + delta,
        end=c.end + delta,
        exact=tuple(
            replace(w, start=w.start + delta, end=w.end + delta) for w in c.exact
        ),
    )


def move_cue(cues, index, delta, ripple=False):
    """Slide freely through empty space, or carry later captions with Shift."""
    c = cues[index]
    delta = round(delta)
    if ripple:
        low = (cues[index - 1].end if index else 0) - c.start
        high = LIMIT - cues[-1].end
        return shift(cues, min(high, max(low, delta)), index), index
    others = list(cues)
    others.pop(index)
    width = c.end - c.start
    target = max(0, min(LIMIT - width, c.start + delta))
    center = target + width / 2
    pos = bisect_left(others, center, key=lambda item: (item.start + item.end) / 2)
    left = others[pos - 1].end if pos else 0
    right = others[pos].start if pos < len(others) else LIMIT
    if target < left or target + width > right:
        # Dense tracks need a real movement even at a shared cut. Push only
        # touching neighbours until a gap absorbs the displacement. Keep all
        # durations intact, including the offsets of manually timed words.
        before = sum(row.end - row.start for row in others[:pos])
        after = sum(row.end - row.start for row in others[pos:])
        start = min(LIMIT - width - after, max(before, target))
        prev = start
        for k in range(pos - 1, -1, -1):
            item = others[k]
            if item.end <= prev:
                break
            others[k] = displaced(item, prev - item.end)
            prev = others[k].start
        end = start + width
        for k in range(pos, len(others)):
            item = others[k]
            if item.start >= end:
                break
            others[k] = displaced(item, end - item.start)
            end = others[k].end
        others.insert(pos, displaced(c, start - c.start))
        return others, pos
    start = max(left, min(target, right - width))
    others.insert(pos, displaced(c, start - c.start))
    return others, pos


def move_selection(cues, chosen, delta):
    """Rigid motion through available gaps, leaving every unselected time alone."""
    low, high = -LIMIT, LIMIT
    for i in chosen:
        if i - 1 not in chosen:
            low = max(low, (cues[i - 1].end if i else 0) - cues[i].start)
        if i + 1 not in chosen:
            high = min(
                high, (cues[i + 1].start if i + 1 < len(cues) else LIMIT) - cues[i].end
            )
    step = max(low, min(round(delta), high))
    result = list(cues)
    if step:
        for i in chosen:
            result[i] = displaced(cues[i], step)
    return result


def word_edit(cues, index, n, delta, edge=None):
    """Move one word, rolling adjacent cuts within the limits of the surrounding words."""
    c = cues[index]
    items = list(c.words())
    if not 0 <= n < len(items) or not delta or any(w.end <= w.start for w in items):
        return list(cues)
    w = items[n]
    prev = items[n - 1] if n else None
    nxt = items[n + 1] if n + 1 < len(items) else None
    floor = (
        prev.start + min(32, (prev.end - prev.start) // 2 + 1)
        if prev
        else (cues[index - 1].end if index else 0)
    )
    ceiling = (
        nxt.end - min(32, (nxt.end - nxt.start) // 2 + 1)
        if nxt
        else (cues[index + 1].start if index + 1 < len(cues) else LIMIT)
    )
    shortest = min(w.end - w.start, 24)
    if edge == "left":
        a, b = max(floor, min(w.start + delta, w.end - shortest)), w.end
    elif edge == "right":
        a, b = w.start, min(ceiling, max(w.end + delta, w.start + shortest))
    else:
        delta = max(floor - w.start, min(delta, ceiling - w.end))
        a, b = w.start + delta, w.end + delta
    if (a, b) == (w.start, w.end):
        return list(cues)
    if prev and (prev.end == w.start or prev.end > a):
        items[n - 1] = replace(prev, end=a)
    if nxt and (nxt.start == w.end or nxt.start < b):
        items[n + 1] = replace(nxt, start=b)
    items[n] = replace(w, start=a, end=b)
    out = list(cues)
    out[index] = replace(
        c,
        exact=tuple(items),
        automatic=False,
        start=a if not prev and w.start == c.start else min(c.start, a),
        end=b if not nxt and w.end == c.end else max(c.end, b),
    )
    return validate(out, drafts=True)


def revise_word(c, n, value, insert=False):
    """Keep timecodes on unaffected words, including punctuation and RTL paragraphs."""
    words = list(c.words())
    if not 0 <= n < len(words) or any(w.start >= w.end for w in words):
        return c
    value = value.strip()
    if value and len(value.split()) != 1:
        raise ValueError("One word")
    if insert and not value:
        return c
    pos = 0
    for w in words[:n]:
        pos = c.text.index(w.text, pos) + len(w.text)
    old = words[n]
    start = c.text.index(old.text, pos)
    end = start + len(old.text)
    if insert:
        if old.end - old.start < 2:
            return c
        split = (old.start + old.end) // 2
        words[n] = replace(old, end=split)
        words.insert(n + 1, Word(value, split, old.end))
        text = c.text[:end] + " " + value + c.text[end:]
    elif value:
        text = c.text[:start] + value + c.text[end:]
        words[n] = replace(old, text=value)
    else:
        words.pop(n)
        if c.text[end : end + 1] == " ":
            end += 1
        elif start and c.text[start - 1 : start] == " ":
            start -= 1
        text = (c.text[:start] + c.text[end:]).strip()
    if [w.text for w in words] not in (tokens(text), text.split()):
        raise ValueError("Word timing")
    return replace(c, text=text, exact=tuple(words), automatic=False)
