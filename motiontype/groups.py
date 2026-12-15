"""Edits spanning CC, V1 and A1. Gaps are absolute until the final encode."""

from dataclasses import dataclass, replace

from .cues import validate
from .sequence import LIMIT, ordered, positions
from .syncops import displaced


def _lanes(clips):
    picture, voice = [], []
    for _, clip, a, b in positions(clips):
        (voice if clip.kind == "voice" else picture).append((clip.uid, clip, a, b))
    return picture, voice


def _bounds(items, selected):
    low, high = -LIMIT, LIMIT
    previous, moving = 0, False
    for key, _, a, b in items:
        if key in selected:
            if not moving:
                low = max(low, previous - a)
            moving = True
        else:
            if moving:
                high = min(high, a - previous)
            moving = False
        previous = b
    if moving:
        high = min(high, LIMIT - previous)
    return low, high


def move_group(cues, clips, picked, ids, delta):
    """All selected runs share one delta, constrained by the first obstacle."""
    lanes = _lanes(clips)
    low, high = _bounds(((i, c, c.start, c.end) for i, c in enumerate(cues)), picked)
    for lane in lanes:
        a, b = _bounds(lane, ids)
        low, high = max(low, a), min(high, b)
    step = max(low, min(round(delta), high))
    rows = list(cues)
    for i in picked:
        rows[i] = displaced(rows[i], step)
    media = []
    for lane in lanes:
        end = 0
        for uid, c, a, b in lane:
            distance = step if uid in ids else 0
            media.append(replace(c, gap=a + distance - end))
            end = b + distance
    return rows, ordered(media)


@dataclass(frozen=True)
class Block:
    start: int
    captions: tuple
    media: tuple


def copy_block(cues, clips, picked, ids):
    """Keep original source ranges, looks, spacing and inter-lane offsets."""
    lines = tuple(cues[i] for i in sorted(picked))
    shots = tuple((a, c) for _, c, a, _ in positions(clips) if c.uid in ids)
    starts = [c.start for c in lines] + [a for a, _ in shots]
    return Block(min(starts), lines, shots) if starts else None


def insert_block(cues, clips, block, ms):
    """Keep all source material. Insert at the next legal boundary if occupied."""
    lanes = _lanes(clips)
    cue_lane = [(i, c, c.start, c.end) for i, c in enumerate(cues)]
    additions = [[], []]
    for a, c in block.media:
        additions[int(c.kind == "voice")].append((a, c.duplicate()))
    first = [block.captions[0].start if block.captions else None]
    first.extend(items[0][0] if items else None for items in additions)
    # An insertion cannot slice a spoken word or split an unselected shot.
    # Find one offset across all participating lanes before shifting any data.
    distance = round(max(0, ms)) - block.start
    obstacles = sorted(
        (a - start, b - start)
        for start, lane in zip(first, [cue_lane, *lanes])
        if start is not None
        for _, _, a, b in lane
    )
    for a, b in obstacles:
        if a < distance < b:
            distance = b
    picked, ids = set(), set()
    rows = list(cues)
    if block.captions:
        copied = [displaced(c, distance) for c in block.captions]
        k = next(
            (i for i, c in enumerate(cues) if c.start >= copied[0].start), len(cues)
        )
        push = max(0, copied[-1].end - cues[k].start) if k < len(cues) else 0
        rows[k:] = copied + [displaced(c, push) for c in cues[k:]]
        picked = set(range(k, k + len(copied)))
    result = []
    for lane, added in zip(lanes, additions):
        if not added:
            result.extend(c for _, c, _, _ in lane)
            continue
        a0 = added[0][0] + distance
        k = next((i for i, (_, _, a, _) in enumerate(lane) if a >= a0), len(lane))
        end = lane[k - 1][3] if k else 0
        result.extend(c for _, c, _, _ in lane[:k])
        for a, c in added:
            ids.add(c.uid)
            result.append(replace(c, gap=a + distance - end))
            end = a + distance + c.duration
        push = max(0, end - lane[k][2]) if k < len(lane) else 0
        for _, c, a, b in lane[k:]:
            result.append(replace(c, gap=a + push - end))
            end = b + push
    return validate(rows, drafts=True), ordered(result), picked, ids


def remove_group(cues, clips, picked, ids, ripple):
    """Lift keeps timecodes. Ripple removes only selected durations on each lane."""
    rows, media = [], []
    skipped = 0
    for i, c in enumerate(cues):
        if i in picked:
            if ripple:
                skipped += c.end - c.start
        else:
            rows.append(displaced(c, -skipped) if skipped else c)
    for lane in _lanes(clips):
        end = skipped = 0
        for uid, c, a, b in lane:
            if uid in ids:
                if ripple:
                    skipped += c.duration
            else:
                media.append(replace(c, gap=a - skipped - end))
                end = b - skipped
    return rows, ordered(media)
