"""Fit the editor's Unicode tokens to local acoustic word timestamps."""

import unicodedata as ud
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

from .cues import CJK, Cue, Word, tokens, validate


@dataclass(frozen=True)
class Speech:
    text: str
    start: int
    end: int
    probability: float
    space: bool = True
    stop: bool = False


def clean(text):
    table = str.maketrans("أإآٱى", "ااااي")
    return "".join(
        c for c in ud.normalize("NFKD", text.casefold().translate(table)) if c.isalnum()
    )


def heard(records, limit):
    """Retain questions and exclamations. Never append a sentence-ending dot."""
    words = []
    cursor = 0
    for raw, a, b, prob in records:
        text = raw.strip()
        if not text:
            continue
        stop = text.endswith((".", "!", "?", "؟", "！", "？", "。", "۔", "…"))
        text = text.rstrip(".。۔…")
        if not clean(text) and words:
            old = words[-1]
            words[-1] = replace(old, text=old.text + text, stop=stop or old.stop)
            continue
        if not text:
            continue
        parts = tokens(text)
        if not parts:
            continue
        start = max(cursor, int(a), 0)
        end = min(limit, max(start + len(parts), int(b)))
        if end - start < len(parts):
            continue
        for i, part in enumerate(parts):
            wstart = start + (end - start) * i // len(parts)
            wend = start + (end - start) * (i + 1) // len(parts)
            join = bool(
                words
                and CJK.search(part)
                and CJK.search(words[-1].text)
                and (i or not raw[0].isspace())
            )
            words.append(
                Speech(
                    part,
                    wstart,
                    wend,
                    float(prob),
                    not join,
                    stop and i == len(parts) - 1,
                )
            )
        cursor = end
    return words


def groups(words, max_words, chars):
    cues = []
    flags = []
    batch = []
    line = ""

    def add():
        if batch:
            exact = tuple(Word(w.text, w.start, w.end) for w in batch)
            cues.append(Cue(batch[0].start, batch[-1].end, line, exact))
            flags.append(tuple(w.text for w in batch if w.probability < 0.52))

    for w in words:
        proposed = line + (" " if line and w.space else "") + w.text
        if batch and (
            batch[-1].stop
            or w.start - batch[-1].end > 450
            or len(batch) >= max_words
            or len(proposed) > chars
            or w.end - batch[0].start > 5500
        ):
            add()
            line = ""
            batch = []
        line += (" " if line and w.space else "") + w.text
        batch.append(w)
    add()
    return validate(cues), flags


def anchors(written, spoken):
    """Match character runs within word groups so apostrophes and contractions work."""
    left = [clean(w.text) for w in written]
    right = [clean(w.text) for w in spoken]
    found = {}
    matcher = SequenceMatcher(None, left, right, autojunk=len(left) > 3500)
    for op, a, b, c, d in matcher.get_opcodes():
        if op == "equal":
            for i in range(b - a):
                if left[a + i]:
                    found[a + i] = (c + i, c + i + 1, True)
        elif op == "replace" and max(b - a, d - c) < 100:
            # Keep a fuzzy match only when it has a unique ordered counterpart.
            j = c
            for i in range(a, b):
                if j >= d or not left[i]:
                    continue
                if j + 1 < d and left[i] == right[j] + right[j + 1]:
                    found[i] = (j, j + 2, True)
                    j += 2
                    continue
                score, k = max(
                    (SequenceMatcher(None, left[i], right[n]).ratio(), -n)
                    for n in range(j, d)
                )
                if score >= 0.73 and len(left[i]) >= 3:
                    j = -k
                    found[i] = (j, j + 1, False)
                    j += 1
    return found


def align(cues, spoken, limit):
    """Return aligned, nonoverlapping cues, uncertain words by cue and match count."""
    src = [c for c in cues if c.text.strip()]
    if not src or len(src) != len(cues) or not spoken:
        raise ValueError("No match")
    written = [w for c in src for w in c.words()]
    links = anchors(written, spoken)
    if not links or len(links) / len(written) < 0.28 or limit < len(written):
        raise ValueError("No match")
    positions = [None] * len(written)
    uncertain = set()
    for i, (j, k, good) in links.items():
        start = spoken[j].start
        end = spoken[k - 1].end
        if not good or any(w.probability < 0.52 for w in spoken[j:k]):
            uncertain.add(i)
        positions[i] = (start, end)
    # Fill only unmatched intervals. Use nearby speech, preserve long pauses elsewhere.
    prev = -1
    for idx in [*sorted(links), len(written)]:
        n = idx - prev - 1
        if n:
            left = positions[prev][1] if prev >= 0 else spoken[0].start
            right = positions[idx][0] if idx < len(written) else spoken[-1].end
            if right - left < 40 * n:
                left = max(
                    0,
                    left
                    - min(
                        160 * n, (left - positions[prev][0]) // 2 if prev >= 0 else left
                    ),
                )
                right = min(
                    limit,
                    right
                    + min(
                        160 * n,
                        (positions[idx][1] - right) // 2
                        if idx < len(written)
                        else limit - right,
                    ),
                )
                if prev >= 0:
                    positions[prev] = (positions[prev][0], left)
                if idx < len(written):
                    positions[idx] = (right, positions[idx][1])
            for k in range(n):
                i = prev + 1 + k
                positions[i] = (
                    left + (right - left) * k // n,
                    left + (right - left) * (k + 1) // n,
                )
                uncertain.add(i)
        prev = idx
    exact = []
    cursor = 0
    for i, (w, (a, b)) in enumerate(zip(written, positions)):
        upper = limit - (len(written) - i - 1)
        start = min(upper - 1, max(cursor, a))
        end = max(start + 1, min(upper, b))
        exact.append(Word(w.text, start, end))
        cursor = end
    result = []
    flags = []
    offset = 0
    for c in src:
        n = len(c.words())
        block = tuple(exact[offset : offset + n])
        result.append(replace(c, start=block[0].start, end=block[-1].end, exact=block))
        flags.append(
            tuple(w.text for j, w in enumerate(block, offset) if j in uncertain)
        )
        offset += n
    return validate(result), flags, len(links)
