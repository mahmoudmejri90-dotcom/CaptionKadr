"""Half-open times in integer milliseconds. Keep text in logical Unicode order."""

import json
import re
from dataclasses import dataclass, replace
from itertools import accumulate

CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\U00020000-\U0002fa1f]")


def tokens(text, exact=False):
    """Split unspaced Han and kana at graphemes, keeping closing punctuation attached."""
    if exact or not CJK.search(text):
        return text.split()
    from PySide6.QtCore import QTextBoundaryFinder

    parts = []
    for chunk in text.split():
        if not CJK.search(chunk):
            parts.append(chunk)
            continue
        finder = QTextBoundaryFinder(QTextBoundaryFinder.Grapheme, chunk)
        encoded = chunk.encode("utf-16-le")
        start = 0
        piece = ""
        while (end := finder.toNextBoundary()) != -1:
            g = encoded[start * 2 : end * 2].decode("utf-16-le")
            start = end
            if (
                piece
                and g not in "、。，！？：；」』）】…!?.,ー"
                and piece[-1] not in "「『（【"
                and (CJK.search(piece) or CJK.search(g))
            ):
                parts.append(piece)
                piece = ""
            piece += g
        if piece:
            parts.append(piece)
    return parts


@dataclass(frozen=True)
class Word:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class Cue:
    start: int
    end: int
    text: str
    exact: tuple[Word, ...] = ()
    look: dict | None = None  # A complete local style, replaced as a unit
    automatic: bool = False

    @property
    def spaced_timing(self):
        # Imported word lists preserve their boundaries. Manual timing of a
        # continuous CJK phrase must keep its unspaced grapheme layout.
        return bool(self.exact) and len(self.exact) == len(self.text.split())

    def words(self):
        if self.exact:
            return self.exact
        parts = tokens(self.text)
        weights = [max(2, len(w)) for w in parts]
        total = sum(weights)
        times = (
            [
                self.start + (self.end - self.start) * i // total
                for i in accumulate(weights, initial=0)
            ]
            if total
            else []
        )
        return tuple(Word(w, times[i], times[i + 1]) for i, w in enumerate(parts))

    def edit(self, start, end, text):
        keep = text.split() == self.text.split() and (start, end) == (
            self.start,
            self.end,
        )
        return Cue(
            start,
            end,
            text,
            self.exact if keep else (),
            self.look,
            self.automatic and keep,
        )


def validate(cues, *, drafts=False):
    if not cues:
        raise ValueError("No captions found.")
    last = 0
    for i, c in enumerate(cues, 1):
        if not drafts and not c.text.strip():
            raise ValueError(f"Caption {i} is empty.")
        if c.start < last or not 0 <= c.start < c.end <= 359999999:
            raise ValueError(
                f"Check caption {i}. Use increasing, non-overlapping times below 100 hours."
            )
        last = c.end
    return cues


def stamp(ms, ass=False):
    seconds, fraction = divmod(ms, 1000)
    minutes, s = divmod(seconds, 60)
    h, m = divmod(minutes, 60)
    if ass:
        return f"{h}:{m:02}:{s:02}.{fraction // 10:02}"
    return f"{h:02}:{m:02}:{s:02},{fraction:03}"


def parse_stamp(value):
    match = re.fullmatch(r"(\d{1,2}):([0-5]\d):([0-5]\d)[,.](\d{3})", value.strip())
    if not match:
        raise ValueError(f"Invalid time {value[:40]!r}. Expected HH:MM:SS,mmm.")
    h, m, s, ms = map(int, match.groups())
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def parse_srt(data):
    data = data.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip()
    cues = []
    for block in re.split(r"\n[ \t]*\n+", data) if data else []:
        lines = block.splitlines()
        if lines[0].strip().isdigit():
            lines.pop(0)
        if not lines or lines[0].count("-->") != 1:
            raise ValueError(f"Missing timing line in block {len(cues) + 1}.")
        a, b = lines.pop(0).split("-->")
        text = re.sub(r"</?(?:i|u|b)>", "", "\n".join(lines), flags=re.I)
        cues.append(Cue(parse_stamp(a), parse_stamp(b), text.strip()))
    return validate(cues)


def parse_vtt(data):
    """Read one non-overlapping text track. Ignore styling and region metadata."""
    from html import unescape

    def timestamp(s):
        if s.count(":") == 1:
            s = "00:" + s
        return parse_stamp(s)

    source = data.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n[ \t]*\n+", source.strip())
    if not re.match(r"^WEBVTT(?:[ \t\n]|$)", blocks[0]) or "-->" in blocks[0]:
        raise ValueError("Expected a WEBVTT header and a blank line")
    cues = []
    for block in blocks[1:]:
        lines = block.strip().splitlines()
        if not lines or re.match(r"^(?:NOTE|STYLE|REGION)(?:[ \t]|$)", lines[0]):
            continue
        if "-->" not in lines[0]:
            lines.pop(0)
        if not lines or lines[0].count("-->") != 1:
            raise ValueError(f"Invalid WebVTT cue {len(cues) + 1}")
        a, b = lines.pop(0).split("-->")
        if not b.strip():
            raise ValueError("Missing WebVTT end time")
        text = re.sub(r"<[^>\n]*>", "", "\n".join(lines))
        cues.append(
            Cue(timestamp(a.strip()), timestamp(b.split()[0]), unescape(text).strip())
        )
    return validate(cues)


def parse_words(data):
    source = json.loads(data)
    if not isinstance(source, dict) or not isinstance(source.get("words"), list):
        raise ValueError("Expected a JSON object with a words array.")
    words = []
    for i, w in enumerate(source["words"], 1):
        if (
            not isinstance(w, dict)
            or not isinstance(w.get("text"), str)
            or not re.fullmatch(r"\S+", w["text"])
            or any(type(w.get(k)) is not int for k in ("start", "end"))
            or not (words[-1].end if words else 0) <= w["start"] < w["end"] <= 359999999
        ):
            raise ValueError(
                f"Invalid word {i}. Use one token and non-overlapping integer milliseconds."
            )
        words.append(Word(w["text"], w["start"], w["end"]))
    groups = []
    for word in words:
        if (
            not groups
            or word.start - groups[-1][-1].end >= 500
            or len(groups[-1]) >= 80
        ):
            groups.append([])
        groups[-1].append(word)
    return validate(
        [
            Cue(g[0].start, g[-1].end, " ".join(w.text for w in g), tuple(g))
            for g in groups
        ]
    )


def wrap(text, words, chars, fits=lambda s: True, exact=False):
    """Respect explicit breaks, spacing and unspaced CJK grapheme boundaries."""
    lines = []
    for paragraph in text.splitlines():
        row = ""
        count = 0
        normalized = " ".join(paragraph.split())
        pos = 0
        for word in tokens(normalized, exact):
            space = normalized[pos : pos + 1] == " "
            candidate = row + (" " if space else "") + word
            pos += int(space) + len(word)
            if row and (
                count >= words or len(candidate) > chars or not fits(candidate)
            ):
                lines.append(row)
                row = word
                count = 1
            else:
                row = candidate
                count += 1
        if row:
            lines.append(row)
    return lines


def segment(cues, words, chars):
    result = []
    for c in validate(cues, drafts=True):
        if not c.text.strip():
            result.append(c)
            continue
        settings = c.look or {}
        lines = wrap(
            c.text,
            settings.get("words", words),
            settings.get("chars", chars),
            exact=c.spaced_timing,
        )
        timed = c.words()
        index = 0
        for i in range(0, len(lines), 2):
            text = "\n".join(lines[i : i + 2])
            stop = index + len(tokens(text, c.spaced_timing))
            end = c.end if stop == len(timed) else timed[stop].start
            result.append(
                replace(
                    c,
                    text=text,
                    start=timed[index].start,
                    end=end,
                    exact=c.exact[index:stop],
                )
            )
            index = stop
    return validate(result, drafts=True)
