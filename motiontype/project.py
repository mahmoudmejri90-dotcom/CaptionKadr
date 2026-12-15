"""Versioned, self-contained project files and private local recovery."""

import json
import os
import tempfile
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from . import APP_NAME
from .cues import Cue, Word, tokens, validate
from .sequence import Clip, ordered
from .styles import SIZES, checked

RATES = (24, 25, 30, 60)
OUTPUTS = (
    "mov",
    "png",
    "mp4",
    "srt",
    "ass",
    "vtt",
    "review",
    "clean",
    "txt",
    "json",
    "words",
)
GUIDES = ("Safe", "Reels", "TikTok", "Off")
EXT = ".motiontype"


@dataclass(frozen=True)
class Project:
    cues: tuple[Cue, ...]
    style: dict
    index: int = 0
    frame: int = 0
    ratio: int = 0
    fps: int = 30
    output: str = "mov"
    guide: str = "Safe"
    grid: bool = True
    loop: bool = False
    zoom: int = 1
    local: bool = False
    pristine: bool = False
    title: str = "Untitled"
    scene: bool = False
    clips: tuple[Clip, ...] = ()
    assets: tuple[Clip, ...] = ()

    def encode(self):
        rows = []
        for c in self.cues:
            row = {"start": c.start, "end": c.end, "text": c.text}
            if c.exact:
                row["words"] = [vars(w) for w in c.exact]
            if c.automatic and c.exact:
                row["automatic"] = True
            if c.look:
                row["style"] = c.look
            rows.append(row)
        data = {**vars(self), "schema": "motiontype/1", "cues": rows}
        data["assets"] = [c.encode() for c in self.assets]
        if self.clips:
            data["clips"] = [c.encode() for c in self.clips]
        else:
            del data["clips"]
        return data

    @classmethod
    def decode(cls, data):
        try:
            if data["schema"] != "motiontype/1":
                raise ValueError("Unsupported project version")
            cues = []
            for row in data["cues"]:
                a, b, t = row["start"], row["end"], row["text"]
                if type(a) is not int or type(b) is not int or not isinstance(t, str):
                    raise ValueError("Invalid caption")
                t.encode("utf8")
                words = []
                last = a
                for w in row.get("words", []):
                    word = Word(w["text"], w["start"], w["end"])
                    if (
                        type(word.start) is not int
                        or type(word.end) is not int
                        or not last <= word.start < word.end <= b
                    ):
                        raise ValueError("Invalid word time")
                    words.append(word)
                    last = word.end
                parts = [w.text for w in words]
                if words and parts != t.split() and parts != tokens(t):
                    raise ValueError("Word timing does not match text")
                cues.append(
                    Cue(
                        a,
                        b,
                        t,
                        tuple(words),
                        checked(row["style"]) if "style" in row else None,
                        bool(words and row.get("automatic") is True),
                    )
                )
            validate(cues, drafts=True)
            clips = ordered(Clip.decode(row) for row in data.get("clips", []))
            assets = (
                tuple(Clip.decode(row) for row in data["assets"])
                if "assets" in data
                else clips
            )
            obj = cls(tuple(cues), checked(data["style"]), clips=clips, assets=assets)
            for k in (
                "index",
                "frame",
                "ratio",
                "fps",
                "output",
                "guide",
                "grid",
                "loop",
                "zoom",
                "local",
                "pristine",
                "title",
                "scene",
            ):
                if k in data:
                    if type(data[k]) is not type(getattr(obj, k)):
                        raise ValueError("Invalid project settings")
                    obj = replace(obj, **{k: data[k]})
            if (
                not 0 <= obj.index < len(cues)
                or not 0 <= obj.ratio < len(SIZES)
                or obj.fps not in RATES
                or obj.output not in OUTPUTS
                or obj.guide not in GUIDES
                or not 1 <= obj.zoom <= 256
                or not 0 <= obj.frame < 21600000
                or len(obj.title) > 260
            ):
                raise ValueError("Invalid project settings")
            return obj
        except (
            KeyError,
            TypeError,
            AttributeError,
            IndexError,
            OverflowError,
            RecursionError,
        ) as exc:
            raise ValueError(f"Invalid {APP_NAME} project") from exc


def atomic(path, data):
    """Commit on the destination volume, leaving the old file intact on failure."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=".mt-", delete=False
        ) as f:
            tmp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def packed(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf8")


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


class Library:
    """Only the private session file remembers paths. Imported data cannot select a save target."""

    def __init__(self, root):
        self.root = Path(root)
        self.drafts = self.root / "Projects"
        self.drafts.mkdir(parents=True, exist_ok=True)
        self.session = self.root / "Session.json"
        self.backup = self.root / "Previous.json"
        self.prefs = self.root / "Preferences.json"
        self.recent = []
        self.catalog = {}
        self.project_folder = self.drafts
        self.language = "en"
        self.favorites = set()
        self.references = {}
        self.media_links = {}
        self.path = None
        self.digest = None
        self.warning = False
        self.recovered = False
        try:
            data = load_json(self.prefs)
            self.favorites = {
                s for s in data.get("favorites", []) if isinstance(s, str)
            }
            self.media_links = {
                k: v
                for k, v in data.get("media_links", {}).items()
                if isinstance(v, str)
            }
            self.references = {
                k: v
                for k, v in data.get("references", {}).items()
                if isinstance(v, str)
            }
            self.language = (
                data["language"] if isinstance(data.get("language"), str) else "en"
            )
            self.recent = [
                (Path(p), t)
                for p, t in data.get("recent", [])
                if isinstance(t, str) and isinstance(p, str)
            ][:12]
            self.catalog = dict(self.recent)
            for p, t in data.get("catalog", {}).items():
                if (
                    isinstance(t, str)
                    and Path(p).is_absolute()
                    and Path(p).suffix.lower() == EXT
                ):
                    self.catalog[Path(p)] = t
            folder = data.get("project_folder")
            if isinstance(folder, str) and Path(folder).is_absolute():
                self.project_folder = Path(folder)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pass

    def preferences(self):
        atomic(
            self.prefs,
            packed(
                {
                    "language": self.language,
                    "favorites": sorted(self.favorites),
                    "references": self.references,
                    "media_links": self.media_links,
                    "recent": [(str(p), t) for p, t in self.recent],
                    "catalog": {str(p): t for p, t in self.catalog.items()},
                    "project_folder": str(self.project_folder),
                }
            ),
        )

    def assign(self, path=None, digest=None):
        self.path = Path(path) if path else self.drafts / (uuid4().hex + EXT)
        self.digest = digest

    def record(self, title):
        self.catalog[self.path] = title
        self.recent = [(self.path, title)] + [
            (p, t) for p, t in self.recent if p != self.path
        ][:11]
        self.preferences()

    def restore(self):
        for src in (self.session, self.backup):
            if not src.exists():
                continue
            try:
                data = load_json(src)
                state = Project.decode(data["state"])
                path = Path(data["path"])
                if path.suffix.lower() != EXT or not path.is_absolute():
                    raise ValueError("Invalid session path")
                digest = data.get("digest")
                self.assign(path, digest)
                self.recovered = self.warning or not data.get("clean", False)
                if path.exists():
                    raw = path.read_bytes()
                    current = sha256(raw).hexdigest()
                    if (
                        current != digest
                        and current != sha256(packed(state.encode())).hexdigest()
                    ):
                        if not self.recovered:
                            state = Project.decode(json.loads(raw))
                            self.digest = current
                        else:
                            self.assign()
                            self.warning = True
                    else:
                        self.digest = current
                elif digest:
                    self.assign()
                    self.warning = True
                if src == self.backup:
                    self.recovered = True
                return state
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                self.warning = True
        self.assign()
        return None

    def checkpoint(self, state, clean=False):
        payload = packed(
            {
                "path": str(self.path),
                "digest": self.digest,
                "clean": clean,
                "state": state.encode(),
            }
        )
        if self.session.exists():
            previous = self.session.read_bytes()
            try:
                Project.decode(json.loads(previous)["state"])
            except (KeyError, TypeError, ValueError, RecursionError):
                pass
            else:
                atomic(self.backup, previous)
        atomic(self.session, payload)

    def save(self, state, chosen=None):
        target = Path(chosen) if chosen else self.path
        if target.suffix.lower() != EXT:
            raise ValueError("Use a .motiontype file")
        previous = None
        if target.exists():
            previous = target.read_bytes()
            if not chosen and sha256(previous).hexdigest() != self.digest:
                raise OSError(f"The file changed outside {APP_NAME}. Save a copy")
        elif not chosen and self.digest:
            raise OSError("Project moved or removed. Save a copy")
        raw = packed(state.encode())
        if previous != raw:
            if previous is not None and not chosen:
                atomic(
                    self.root
                    / "Backups"
                    / (sha256(str(target).encode()).hexdigest()[:16] + EXT),
                    previous,
                )
            atomic(target, raw)
        self.assign(target, sha256(raw).hexdigest())
        self.record(state.title)

    @staticmethod
    def open(path):
        raw = Path(path).read_bytes()
        return Project.decode(json.loads(raw)), sha256(raw).hexdigest()
