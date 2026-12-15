"""Timing and quality operations with no dependency on the UI."""

import re
from dataclasses import replace

from .cues import CJK, tokens, validate, wrap


def trim(cues, index, start_edge, target, roll=False):
    """Constrain a dragged edge. Alt moves both sides of a shared cut."""
    current = cues[index]
    other = index - 1 if start_edge else index + 1
    neighbor = cues[other] if 0 <= other < len(cues) else None
    if start_edge:
        shared = roll and neighbor and neighbor.end == current.start
        lower = (neighbor.start + 1 if shared else neighbor.end) if neighbor else 0
        upper = current.end - 1
    else:
        shared = roll and neighbor and neighbor.start == current.end
        upper = (
            (neighbor.end - 1 if shared else neighbor.start) if neighbor else 359999999
        )
        lower = current.start + 1
    cut = max(lower, min(upper, round(target)))
    result = list(cues)
    for i in (index, other) if shared else (index,):
        cue = cues[i]
        a, b = (cut, cue.end) if (i == index) == start_edge else (cue.start, cut)
        exact = cue.exact
        if exact and (a > exact[0].start or b < exact[-1].end):
            exact = ()
        result[i] = replace(
            cue, start=a, end=b, exact=exact, automatic=bool(exact and cue.automatic)
        )
    return result


def shift(cues, delta, first=0):
    moved = list(cues[:first])
    for c in cues[first:]:
        exact = tuple(
            replace(w, start=w.start + delta, end=w.end + delta) for w in c.exact
        )
        moved.append(replace(c, start=c.start + delta, end=c.end + delta, exact=exact))
    return validate(moved, drafts=True)


def divide(cue, ms):
    """Choose a word boundary and keep supplied timestamps on both sides."""
    words = cue.words()
    boundaries = [
        i for i in range(1, len(words)) if cue.start < words[i].start < cue.end
    ]
    if not boundaries or not cue.start <= ms < cue.end:
        raise ValueError("Place the playhead inside a caption with at least two words")
    i = min(boundaries, key=lambda k: abs(words[k].start - ms))
    cut = words[i].start
    pos = 0
    for word in words[:i]:
        pos = cue.text.index(word.text, pos) + len(word.text)
    return (
        replace(cue, end=cut, text=cue.text[:pos].rstrip(), exact=cue.exact[:i]),
        replace(cue, start=cut, text=cue.text[pos:].lstrip(), exact=cue.exact[i:]),
    )


def merge(left, right):
    sep = " "
    if (
        not left.exact
        and not right.exact
        and CJK.search(left.text[-1:])
        and CJK.search(right.text[:1])
    ):
        sep = ""
    exact = left.exact + right.exact if left.exact and right.exact else ()
    text = left.text.rstrip() + sep + right.text.lstrip()
    if exact and [w.text for w in exact] not in (text.split(), tokens(text)):
        # An imported continuous phrase and a manual grapheme sequence may
        # have incompatible token boundaries. Keep the text and re-estimate.
        exact = ()
    return replace(
        left,
        end=right.end,
        text=text,
        exact=exact,
        automatic=bool(exact and (left.automatic or right.automatic)),
    )


def find_changes(cues, query, replacement, match_case=False, indices=None):
    if not query:
        return list(cues), 0
    regex = re.compile(re.escape(query), 0 if match_case else re.IGNORECASE)
    result = list(cues)
    count = 0
    for i in range(len(cues)) if indices is None else indices:
        c = cues[i]
        text, n = regex.subn(lambda _: replacement, c.text)
        if text != c.text:
            result[i] = c.edit(c.start, c.end, text)
            count += n
    return result, count


def problems(cue, style, fps, cps=20):
    """Editorial hints only. Reading rates vary by script and audience."""
    style = cue.look or style
    if not cue.text.strip():
        return ["Empty"]
    warnings = []
    length = cue.end - cue.start
    if length * fps < 1000:
        warnings.append("Short")
    chars = len(" ".join(cue.text.split()))
    if chars * 1000 > length * cps:
        warnings.append("Fast")
    if len(wrap(cue.text, style["words"], style["chars"], exact=cue.spaced_timing)) > 2:
        warnings.append("Lines")
    if any(len(word) > style["chars"] for word in tokens(cue.text, cue.spaced_timing)):
        warnings.append("Length")
    return warnings
