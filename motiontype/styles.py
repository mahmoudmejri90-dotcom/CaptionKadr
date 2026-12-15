"""Schema, defaults and inspector limits share a single definition."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).parent
SIZES = {
    "16:9  ·  1920 × 1080": (1920, 1080),
    "9:16  ·  1080 × 1920": (1080, 1920),
    "1:1  ·  1080 × 1080": (1080, 1080),
}
EASES = ["Linear", "Ease In", "Ease Out", "Ease In Out", "Back Out", "Bounce"]
ORIGINALS = ("cinematic", "viral", "pop", "kinetic", "box")
CHOICES = {
    "effect": [
        *ORIGINALS,
        "karaoke",
        "underline",
        "pulse",
        "reveal",
        "wave",
        "wipe",
        "lift",
        "trail",
        "flip",
        "track",
        "build",
    ],
    "material": [
        "Flat",
        "Satin",
        "Chrome",
        "Glass",
        "Opal",
        "Velvet",
        "Enamel",
        "Prism",
        "Ice",
        "Foil",
    ],
    "ease": EASES,
    "align": ["Left", "Center", "Right"],
    "direction": ["Auto", "LTR", "RTL"],
}
COLORS = ("color", "active", "outline_color", "background", "canvas", "side_color")
SPACE = (
    "z",
    "tilt_x",
    "tilt_y",
    "depth",
    "bevel",
    "material",
    "side_color",
    "travel_z",
    "swing_x",
    "swing_y",
    "orbit",
    "sheen",
)
# minimum, maximum, default
RANGES = {
    "size": (12, 320, 88),
    "weight": (100, 900, 700),
    "outline": (0, 20, 0),
    "shadow": (0, 30, 4),
    "padding": (0, 64, 14),
    "radius": (0, 90, 16),
    "background_opacity": (0, 100, 0),
    "spacing": (70, 200, 105),
    "x": (-1000, 1000, 0),
    "z": (-2400, 1050, 0),
    "depth": (0, 96, 0),
    "tilt_x": (-78, 78, 0),
    "tilt_y": (-78, 78, 0),
    "bevel": (0, 10, 0),
    "travel_z": (-2500, 1100, 0),
    "swing_x": (-90, 90, 0),
    "swing_y": (-90, 90, 0),
    "orbit": (-35, 35, 0),
    "sheen": (0, 100, 0),
    "y": (0, 100, 76),
    "margin": (0, 35, 8),
    "scale": (20, 200, 100),
    "rotation": (-180, 180, 0),
    "opacity": (0, 100, 100),
    "words": (1, 40, 7),
    "chars": (4, 140, 36),
    "glow": (0, 30, 0),
    "blur": (0, 24, 0),
    "duration": (1, 3000, 320),
    "delay": (0, 3000, 0),
    "stagger": (0, 500, 90),
    "exit": (0, 2000, 180),
    "speed": (10, 400, 100),
    "intensity": (0, 200, 100),
    "travel_x": (-500, 500, 0),
    "travel_y": (-500, 500, 28),
    "spin": (-90, 90, 0),
}
DEFAULT = {k: v[2] for k, v in RANGES.items()} | dict(
    name="Custom",
    collection="Original",
    series="Original",
    material="Flat",
    side_color="#45528f",
    font="Segoe UI",
    color="#ffffff",
    active="#ffdd45",
    background="#182034",
    outline_color="#000000",
    canvas="#161b29",
    ease="Ease Out",
    effect="cinematic",
    align="Center",
    direction="Auto",
    emphasis="",
)


def checked(data):
    if not isinstance(data, dict) or not {"effect", "name"} <= data.keys():
        raise ValueError("A preset needs a name and effect.")
    for key, v in data.items():
        if key in RANGES:
            a, b, _ = RANGES[key]
            if type(v) is not int or not a <= v <= b:
                raise ValueError(f"{key} must be an integer from {a} to {b}.")
        elif (
            key not in DEFAULT
            or not isinstance(v, str)
            or len(v) > 256
            or "\n" in v
            or "\r" in v
            or (key != "emphasis" and not v.strip())
            or (key in CHOICES and v not in CHOICES[key])
            or (key in COLORS and not re.fullmatch("#[0-9a-fA-F]{6}", v))
        ):
            raise ValueError(f"Unsupported preset field or value for {key}.")
    return DEFAULT | data


def load(path):
    return checked(json.loads(Path(path).read_text(encoding="utf-8-sig")))


def save(path, style):
    Path(path).write_text(
        json.dumps(checked(style), indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )


def presets():
    folder = ROOT / "presets"
    builtins = [folder / f"{i:02}-{fx}.json" for i, fx in enumerate(ORIGINALS, 1)]
    extra = sorted(set(folder.glob("*.json")) - set(builtins))
    from .collections_pack import studio

    return [load(p) for p in builtins + extra] + [s.copy() for s in studio()]


TEMPLATES = {
    "Minimal Lower Third": (
        "Mahmoud Mejri\nFilmmaker & Video Editor",
        3,
        dict(
            size=66,
            align="Left",
            y=79,
            travel_x=-60,
            travel_y=0,
            stagger=40,
            background_opacity=78,
        ),
    ),
    "Cinematic Title": ("THE LAST LIGHT", 0, dict(size=122, y=50, weight=500)),
    "Social Media Call to Action": (
        "Follow for more",
        2,
        dict(size=104, y=60, emphasis="Follow"),
    ),
}
