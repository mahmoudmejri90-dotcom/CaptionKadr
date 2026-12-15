"""Stream straight-alpha RGBA frames to FFmpeg or save individual PNGs."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import APP_NAME
from .cues import Cue, stamp, validate, wrap
from .render import Renderer, frame_count, frame_ms


class Cancelled(Exception):
    pass


def subtitle(cues, s, size, kind):
    cues = [c for c in cues if c.text.strip()]
    validate(cues)
    if kind == "txt":
        return "\n".join(c.text for c in cues) + "\n"
    if kind in ("json", "words"):
        words = [w for c in cues for w in c.words()]
        if not words or any(w.end <= w.start for w in words):
            raise ValueError("Allow at least one millisecond per word")
        if kind == "json":
            return (
                json.dumps(
                    {"words": [vars(w) for w in words]}, ensure_ascii=False, indent=2
                )
                + "\n"
            )
        return subtitle(
            [Cue(w.start, w.end, w.text, (w,)) for w in words], s, size, "srt"
        )

    def lines(c):
        effective = c.look or s
        return wrap(
            c.text, effective["words"], effective["chars"], exact=c.spaced_timing
        )

    if kind == "vtt":
        from html import escape

        def timecode(ms):
            return stamp(ms).replace(",", ".")

        return (
            "WEBVTT\n\n"
            + "\n\n".join(
                f"{timecode(c.start)} --> {timecode(c.end)}\n"
                + "\n".join(
                    escape(line, quote=False) for line in lines(c) if line.strip()
                )
                for c in cues
            )
            + "\n"
        )
    if kind == "srt":
        return (
            "\n\n".join(
                f"{i}\n{stamp(c.start)} --> {stamp(c.end)}\n" + "\n".join(lines(c))
                for i, c in enumerate(cues, 1)
            )
            + "\n"
        )
    w, h = size

    def entry(name, style):
        def bgr(key):
            value = style[key]
            return "&H00" + value[5:7] + value[3:5] + value[1:3]

        align = {"Left": 4, "Center": 5, "Right": 6}[style["align"]]
        x = round(
            {
                4: w * style["margin"] / 100,
                5: w / 2,
                6: w * (1 - style["margin"] / 100),
            }[align]
            + style["x"]
        )
        y = round(h * style["y"] / 100)
        font = style["font"].replace(",", " ")
        return (
            f"Style: {name},{font},{style['size']},{bgr('color')},{bgr('active')},{bgr('outline_color')},"
            f"&H80000000,{-int(style['weight'] >= 600)},0,0,0,{style['scale']},{style['scale']},0,"
            f"{-style['rotation']},1,{style['outline']},{style['shadow']},{align},0,0,0,1",
            x,
            y,
        )

    records = {}
    names = []
    for cue in cues:
        style = cue.look or s
        key = tuple(sorted(style.items()))
        if key not in records:
            name = "Default" if not cue.look else f"Local{len(records) + 1}"
            desc, x, y = entry(name, style)
            records[key] = (desc, name, x, y)
        names.append(records[key])
    definitions = "\n".join(rec[0] for rec in records.values())
    result = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
{definitions}

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    for c, (_, name, x, y) in zip(cues, names):
        if c.start // 10 == c.end // 10:
            raise ValueError("ASS needs cues spanning at least one centisecond.")
        body = r"\N".join(
            line.translate(str.maketrans({"{": "｛", "}": "｝", "\\": "＼"}))
            for line in lines(c)
        )
        result += f"Dialogue: 0,{stamp(c.start, True)},{stamp(c.end, True)},{name},,0,0,0,,{{\\pos({x},{y})}}{body}\n"
    return result


def _native_encoder(exe):
    """Control the encoder itself when PATH points to a Chocolatey launcher."""
    root = os.environ.get("ChocolateyInstall")
    if not root or not Path(root).is_absolute():
        return exe
    root = Path(root).resolve()
    if Path(exe).resolve() != root / "bin" / "ffmpeg.exe":
        return exe
    # Killing the launcher leaves its child holding source and output files.
    # Only use a complete pair inside this installation's ffmpeg package.
    tools = (root / "lib" / "ffmpeg" / "tools").resolve()
    if not tools.is_relative_to(root) or not tools.is_dir():
        return exe
    pairs = []
    for encoder in tools.rglob("ffmpeg.exe"):
        probe = encoder.with_name("ffprobe.exe")
        if all(
            p.is_file() and p.resolve().is_relative_to(tools)
            for p in (encoder, probe)
        ):
            pairs.append(encoder)
    return str(pairs[0]) if len(pairs) == 1 else exe


def ffmpeg():
    # Avoid the implicit Windows current-directory search.
    for folder in os.get_exec_path():
        if os.path.isabs(folder):
            exe = shutil.which("ffmpeg", path=folder)
            if exe and Path(exe).resolve().parent == Path(folder).resolve():
                return _native_encoder(exe) if os.name == "nt" else exe
    raise RuntimeError(
        f"Install FFmpeg on PATH, restart {APP_NAME} or choose PNG sequence."
    )


def command(path, kind, size, fps, reference=None):
    w, h = size
    args = [
        ffmpeg(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        f"{w}x{h}",
        "-r",
        str(fps),
        "-i",
        "pipe:0",
        "-an",
        "-vf",
        "scale=out_color_matrix=bt709:out_range=tv",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-threads",
        "4",
    ]
    if kind == "review" and len(reference) > 4:
        from .sequence import graph

        args[args.index("-an") : args.index("-colorspace")] = graph(
            reference[4], size, fps, overlay=True, matte=reference[5]
        )
    elif kind == "review":
        file, video, sound, _ = reference
        if video:
            background = (
                f"[1:v:0]setpts=PTS-STARTPTS,fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1[base];"
                "[base][0:v:0]overlay=shortest=1:format=auto,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[ready]"
            )
        else:
            background = (
                "[0:v:0]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[ready]"
            )
        special = [
            "-protocol_whitelist",
            "file",
            "-i",
            str(file),
            "-filter_complex",
            background,
            "-map",
            "[ready]",
        ]
        if sound:
            special.extend(["-map", "1:a:0?", "-c:a", "aac", "-b:a", "192k"])
        else:
            special.append("-an")
        args[args.index("-an") : args.index("-colorspace")] = special
    if kind == "mov":
        args += [
            "-c:v",
            "prores_ks",
            "-profile:v",
            "4",
            "-pix_fmt",
            "yuva444p10le",
            "-alpha_bits",
            "16",
        ]
    else:
        args += [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
        ]
    return args + [str(path)]


def clean_edit(part, reference, size, fps, check, progress):
    """Encode originals in one FFmpeg pass with cancellation, even during a slow seek."""
    from .sequence import graph

    if len(reference) < 6:
        raise ValueError("Media")
    stats = part.parent / "status.txt"
    args = [
        ffmpeg(),
        "-v",
        "error",
        "-nostdin",
        "-progress",
        str(stats),
        *graph(reference[4], size, fps, matte=reference[5]),
        "-threads",
        "4",
        "-c:v",
        "libx264",
        "-crf",
        "16",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(part),
    ]
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        last = 0
        try:
            while proc.poll() is None:
                check()
                try:
                    proc.wait(timeout=0.15)
                except subprocess.TimeoutExpired:
                    pass
                try:
                    with stats.open("rb") as f:
                        f.seek(max(0, stats.stat().st_size - 2048))
                        lines = f.read().splitlines()
                    for line in reversed(lines):
                        if line.startswith(b"out_time_us="):
                            n = min(
                                99,
                                int(line.split(b"=")[1])
                                * 99
                                // max(1, 1000 * reference[3]),
                            )
                            if n > last:
                                progress(n)
                            last = max(n, last)
                            break
                except (OSError, ValueError):
                    pass
            if proc.returncode:
                log.seek(0)
                raise RuntimeError(log.read(1900).decode(errors="replace") or "FFmpeg")
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()


def export(
    target,
    kind,
    cues,
    style,
    size,
    fps,
    progress=lambda n: None,
    cancel=lambda: False,
    *,
    reference=None,
):
    # Empty drafts represent silence. Preserve the time axis, including a tail gap.
    validate(cues, drafts=True)
    end_ms = cues[-1].end
    cues = [c for c in cues if c.text.strip()]
    if not cues and kind not in ("review", "clean"):
        raise ValueError("Add caption text before exporting")
    if kind not in (
        "srt",
        "ass",
        "vtt",
        "png",
        "mov",
        "mp4",
        "review",
        "clean",
        "txt",
        "json",
        "words",
    ):
        raise ValueError("Unknown export format.")
    target = Path(target).absolute()
    if kind in ("review", "clean"):
        if not reference or reference[3] <= 0:
            raise ValueError("Open a video or audio file first")
        if Path(reference[0]).resolve() == target.resolve() or (
            len(reference) > 4
            and any(
                c.path and c.path.resolve() == target.resolve() for c in reference[4]
            )
        ):
            raise ValueError("Choose a different output file")
    if kind == "png" and target.exists():
        raise ValueError("Choose a new folder name for the sequence.")

    def check():
        if cancel():
            raise Cancelled()

    check()
    with tempfile.TemporaryDirectory(
        dir=target.parent, prefix=".motiontype-"
    ) as directory:
        part = Path(directory) / ("frames" if kind == "png" else "render." + kind)
        if kind in ("review", "clean"):
            part = part.with_suffix(".mp4")
        if kind == "clean" or (kind == "review" and not cues and len(reference) > 4):
            clean_edit(part, reference, size, fps, check, progress)
        elif kind in ("srt", "ass", "vtt", "txt", "json", "words"):
            part.write_text(
                subtitle(cues, style, size, kind),
                encoding="utf-8" if kind in ("vtt", "txt", "json") else "utf-8-sig",
            )
        else:
            renderer = Renderer(cues, style, size)
            count = frame_count(reference[3] if kind == "review" else end_ms, fps)
            proc = None
            with tempfile.TemporaryFile() as log:
                try:
                    if kind == "png":
                        part.mkdir()
                    else:
                        proc = subprocess.Popen(
                            command(part, kind, size, fps, reference),
                            stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL,
                            stderr=log,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        )
                    last = -1
                    for i in range(count):
                        check()
                        image = renderer.frame(
                            frame_ms(i, fps),
                            kind == "mp4" or (kind == "review" and not reference[1]),
                        )
                        if proc:
                            proc.stdin.write(image.constBits())
                        elif not image.save(str(part / f"frame_{i:06}.png")):
                            raise OSError(
                                "Cannot write PNG. Check disk space and folder permissions."
                            )
                        percent = (i + 1) * 99 // count
                        if percent != last:
                            progress(percent)
                            last = percent
                    if proc:
                        proc.stdin.close()
                        while proc.poll() is None:
                            check()
                            try:
                                proc.wait(timeout=0.2)
                            except subprocess.TimeoutExpired:
                                pass
                        if proc.returncode:
                            raise BrokenPipeError()
                except BrokenPipeError as exc:
                    log.seek(0)
                    raise RuntimeError(
                        "FFmpeg failed. Check encoder support and disk space.\n"
                        + log.read(3000).decode(errors="replace")
                    ) from exc
                finally:
                    if proc:
                        if proc.poll() is None:
                            proc.kill()
                        proc.wait()
                        try:
                            proc.stdin.close()
                        except OSError:
                            pass
        check()
        os.replace(part, target)
    progress(100)
