"""Immutable timeline edits and a shared FFmpeg graph for preview and export."""

import json
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path
from uuid import uuid4

LIMIT = 359999999


@dataclass(frozen=True)
class Clip:
    uid: str
    kind: str
    source: int
    start: int
    duration: int
    audio: bool
    path: Path | None = field(default=None, compare=False, repr=False)

    gap: int = 0
    gain: int = 100

    def encode(self):
        return {k: v for k, v in vars(self).items() if k != "path"}

    @staticmethod
    def decode(row):
        if not isinstance(row, dict) or set(row) - {"gap", "gain"} != {
            "uid",
            "kind",
            "start",
            "source",
            "duration",
            "audio",
        }:
            raise ValueError("Invalid media record")
        c = Clip(**row)
        if (
            not isinstance(c.uid, str)
            or len(c.uid) != 32
            or any(ch not in "0123456789abcdef" for ch in c.uid)
            or c.kind not in ("video", "photo", "voice")
            or type(c.audio) is not bool
            or any(type(n) is not int for n in (c.start, c.source, c.duration))
            or type(c.gap) is not int
            or not 0 <= c.gap <= LIMIT
            or type(c.gain) is not int
            or not 0 <= c.gain <= 300
            or c.start < 0
            or c.duration <= 0
            or c.start + c.duration > c.source
            or c.source > LIMIT
            or (c.kind == "photo" and (c.start or c.audio))
            or (c.kind == "voice" and not c.audio)
        ):
            raise ValueError("Invalid clip range")
        return c

    @property
    def online(self):
        return self.path and self.path.is_file()

    @property
    def direct(self):
        return (
            self.kind != "photo"
            and not self.gap
            and self.gain == 100
            and self.start == 0
            and self.duration == self.source
        )

    @property
    def title(self):
        return self.path.name if self.path else "?"

    def duplicate(self):
        return replace(self, uid=uuid4().hex)


def positions(clips):
    """Iterate absolute positions on the two independent lanes."""
    ends = [0, 0]
    for i, c in enumerate(clips):
        lane = int(c.kind == "voice")
        a = ends[lane] + c.gap
        ends[lane] = a + c.duration
        yield i, c, a, ends[lane]


def length(clips):
    return max((b for _, _, _, b in positions(clips)), default=0)


def ordered(clips):
    result = tuple(sorted(clips, key=lambda c: c.kind == "voice"))
    if len({c.uid for c in result}) != len(result) or length(result) > LIMIT:
        raise ValueError("Check clip IDs and timeline duration")
    return result


def split_clip(c, at):
    if not 0 < at < c.duration:
        raise ValueError("Split inside a clip")
    return (
        replace(c, duration=at),
        replace(
            c.duplicate(),
            gap=0,
            start=0 if c.kind == "photo" else c.start + at,
            duration=c.duration - at,
        ),
    )


def insert_clip(clips, clip, ms, cut=True, minimum=40):
    """Insert into a gap or make a cut at the requested time without losing footage."""
    result = list(clips)
    voice = clip.kind == "voice"
    end = 0
    for i, c, a, b in positions(clips):
        if (c.kind == "voice") != voice:
            continue
        if ms <= a + minimum:
            at = max(end, min(a, ms))
            result[i] = replace(c, gap=max(0, a - at - clip.duration))
            result.insert(i, replace(clip, gap=at - end))
            return ordered(result)
        if ms < b:
            if cut and ms <= b - minimum:
                x, y = split_clip(c, ms - a)
                result[i : i + 1] = [x, replace(clip, gap=0), y]
            elif ms < (a + b) / 2:
                result[i : i + 1] = [replace(clip, gap=c.gap), replace(c, gap=0)]
            else:
                result.insert(i + 1, replace(clip, gap=0))
            return ordered(result)
        end = b
    return ordered(result + [replace(clip, gap=max(0, ms - end))])


def relocate_clip(clips, index, ms):
    """Preserve every other start in free space, splice on top of occupied media."""
    src = list(positions(clips))
    _, c, a, b = src[index]
    if ms == a:
        return tuple(clips)
    lane = [
        (i, first, end)
        for i, x, first, end in src
        if (x.kind == "voice") == (c.kind == "voice")
    ]
    k = next(k for k, (i, _, _) in enumerate(lane) if i == index)
    low = lane[k - 1][2] if k else 0
    after = lane[k + 1] if k + 1 < len(lane) else None
    ms = max(0, min(ms, LIMIT - c.duration))
    result = list(clips)
    if low <= ms and (not after or ms + c.duration <= after[1]):
        result[index] = replace(c, gap=ms - low)
        if after:
            result[after[0]] = replace(result[after[0]], gap=after[1] - ms - c.duration)
        return ordered(result)
    center = ms + c.duration / 2
    dest = next((i for i, start, end in lane if start <= center < end), None)
    if dest == index:
        result[index] = replace(c, gap=max(0, ms - low))
        if after:
            result[after[0]] = replace(
                result[after[0]], gap=max(0, after[1] - max(ms, low) - c.duration)
            )
        return ordered(result)
    if dest is not None:
        gaps = [x.gap for x in clips]
        result.insert(dest, result.pop(index))
        return ordered(replace(x, gap=gaps[i]) for i, x in enumerate(result))
    result.pop(index)
    if after:
        result[after[0] - 1] = replace(result[after[0] - 1], gap=after[1] - low)
    return insert_clip(result, c, ms, False)


def trim_clip(clips, index, left, delta, minimum=40):
    result = list(clips)
    c = result[index]
    minimum = min(minimum, c.duration)
    if left:
        delta = max(
            -min(c.gap, c.start if c.kind != "photo" else c.gap),
            min(delta, c.duration - minimum),
        )
        result[index] = replace(
            c,
            start=0 if c.kind == "photo" else c.start + delta,
            gap=c.gap + delta,
            duration=c.duration - delta,
        )
    else:
        delta = max(minimum - c.duration, min(delta, c.source - c.start - c.duration))
        result[index] = replace(c, duration=c.duration + delta)
        if index + 1 < len(result) and (result[index + 1].kind == "voice") == (
            c.kind == "voice"
        ):
            n = result[index + 1]
            result[index + 1] = replace(n, gap=max(0, n.gap - delta))
    return ordered(result)


def inspect_clip(path):
    from .export import ffmpeg
    from .media import MEDIA, STILLS

    path = Path(path).absolute()
    ext = path.suffix.lower()
    if not path.is_file() or ext not in MEDIA + STILLS:
        raise ValueError("Media file unavailable")
    uid = uuid4().hex
    if ext in STILLS:
        from PySide6.QtGui import QImageReader

        reader = QImageReader(str(path))
        size = reader.size()
        if (
            not reader.canRead()
            or not size.isValid()
            or size.width() * size.height() > 40000000
        ):
            raise ValueError("Unsupported photo or over 40 MP")
        return Clip(uid, "photo", LIMIT, 0, 3000, False, path)
    encoder = Path(ffmpeg())
    probe = encoder.with_name(
        "ffprobe.exe" if encoder.suffix.lower() == ".exe" else "ffprobe"
    )
    try:
        raw = subprocess.run(
            [
                str(probe),
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-show_entries",
                "format=duration:stream=codec_type,duration:stream_disposition=attached_pic",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            timeout=12,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        info = json.loads(raw.stdout)
        streams = info["streams"]
        video = any(
            s["codec_type"] == "video"
            and not s.get("disposition", {}).get("attached_pic")
            for s in streams
        )
        audio = any(s["codec_type"] == "audio" for s in streams)
        seconds = info.get("format", {}).get("duration") or max(
            (float(s["duration"]) for s in streams if s.get("duration")), default=0
        )
        ms = round(float(seconds) * 1000)
        if not 0 < ms <= LIMIT or not (video or audio):
            raise ValueError
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        OverflowError,
        subprocess.SubprocessError,
    ) as exc:
        raise ValueError(f"ffprobe  ·  {path.name}  ?") from exc
    return Clip(uid, "video" if video else "voice", ms, 0, ms, audio, path)


def clock(ms):
    return f"{ms / 1000:.3f}"


def graph(clips, size, fps, *, overlay=False, matte="#161b29", audio_only=False):
    """Each scene begins on a cumulative frame boundary. Speech uses the same clock."""
    shots = [c for c in clips if c.kind != "voice"]
    voices = [c for c in clips if c.kind == "voice"]
    sound = any(c.audio for c in clips)
    if not clips or not all(c.online for c in clips):
        raise ValueError("Relink missing media")
    inputs = []
    filters = []
    w, h = size
    offset = int(overlay)
    full = length(clips)
    total = clock(full)
    for c in clips:
        inputs += ["-protocol_whitelist", "file"]
        if c.kind == "photo":
            inputs += ["-loop", "1", "-framerate", str(fps)]
        elif c.start:
            inputs += ["-ss", clock(c.start)]
        inputs += ["-threads", "2", "-t", clock(c.duration), "-i", str(c.path)]
    elapsed = prior = 0
    for i, c in enumerate(shots):
        elapsed += c.duration + c.gap
        boundary = (elapsed * fps + 999) // 1000
        frames = boundary - prior
        prior = boundary
        if not frames:
            raise ValueError("Clip is shorter than a frame")
        pad = (
            f"tpad=start={min(frames - 1, ((elapsed - c.duration) * fps + 999) // 1000 - (boundary - frames))}:start_mode=add:color=black,"
            if c.gap
            else ""
        )
        filters.append(
            f"[{i + offset}:V:0]setpts=PTS-STARTPTS,fps={fps}:round=up,scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,{pad}tpad=stop_mode=clone:stop_duration=1,trim=end_frame={frames},setpts=N/({fps}*TB)[v{i}]"
        )
        if sound and not voices:
            source = (
                f"[{i + offset}:a:0]asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,apad"
                if c.audio
                else "anullsrc=r=48000:cl=stereo"
            )
            filters.append(
                f"{source},volume={c.gain / 100},adelay={c.gap}:all=1,atrim=duration={clock(c.duration + c.gap)},asetpts=N/SR/TB[a{i}]"
            )
    n = len(shots)
    if n:
        filters.append(
            "".join(f"[v{i}]" for i in range(n))
            + f"concat=n={n}:v=1:a=0,fps={fps},tpad=stop_mode=clone:stop_duration={clock(max(0, full - elapsed) + 100)},trim=end_frame={(full * fps + 999) // 1000},setpts=N/({fps}*TB)[base]"
        )
    elif not audio_only:
        filters.append(
            f"color=c=0x{matte[1:]}:size={w}x{h}:rate={fps}:duration={total}[base]"
        )
    if voices:
        for j, c in enumerate(voices):
            filters.append(
                f"[{n + j + offset}:a:0]asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume={c.gain / 100},adelay={c.gap}:all=1,apad,atrim=duration={clock(c.gap + c.duration)},asetpts=N/SR/TB[vo{j}]"
            )
        filters.append(
            "".join(f"[vo{j}]" for j in range(len(voices)))
            + f"concat=n={len(voices)}:v=0:a=1,apad,atrim=duration={total}[sound]"
        )
    elif sound:
        filters.append(
            "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[sound]"
        )
    if overlay:
        filters.append(
            "[base][0:v:0]overlay=shortest=1:format=auto,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[ready]"
        )
    inputs += [
        "-filter_complex_threads",
        "3",
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[ready]" if overlay else "[base]",
    ]
    if audio_only:
        return inputs[:-2] + ["-map", "[sound]", "-c:a", "pcm_s16le"]
    if sound:
        inputs += ["-map", "[sound]", "-c:a", "aac", "-b:a", "192k"]
    else:
        inputs += ["-an"]
    return inputs


def proxy_args(clips, size, fps, target):
    if all(c.kind == "voice" for c in clips):
        return [
            "-nostdin",
            "-v",
            "error",
            "-progress",
            "pipe:1",
            *graph(clips, size, fps, audio_only=True),
            str(target),
        ]
    w, h = size
    factor = min(1, 960 / max(w, h))
    small = tuple(round(x * factor / 2) * 2 for x in size)
    return [
        "-v",
        "error",
        "-progress",
        "pipe:1",
        "-nostdin",
        *graph(clips, small, fps),
        "-threads",
        "3",
        "-c:v",
        "libx264",
        "-crf",
        "19",
        "-g",
        str(fps),
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(target),
    ]
