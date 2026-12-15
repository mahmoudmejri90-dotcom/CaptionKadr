"""Discover saved projects separately from recent shortcuts and recoverable work."""

import os
from dataclasses import dataclass, replace
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from . import APP_NAME
from .cues import Cue
from .project import EXT, Library, Project, atomic, packed
from .styles import ORIGINALS, ROOT, load


def project_paths(folder):
    """Only scan the drafts directory or a folder explicitly chosen by the user."""
    for base, dirs, files in os.walk(folder):
        dirs[:] = [
            n
            for n in dirs
            if not (Path(base) / n).is_symlink()
            and not getattr(Path(base) / n, "is_junction", lambda: False)()
        ]
        for name in files:
            if name.lower().endswith(EXT):
                yield Path(base) / name


def documents(library):
    result = dict(library.catalog)
    for path in project_paths(library.drafts):
        result.setdefault(path, path.stem)
    return result


def valid_name(title):
    return bool(
        title
        and title == title.strip()
        and not title.endswith(".")
        and len(title) <= 90
        and not any(c in '<>:"/\\|?*' or ord(c) < 32 for c in title)
        and not Path(title).is_absolute()
        and title.split(".")[0].rstrip().upper()
        not in (
            {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
            | {
                f"{device}{digit}"
                for device in ("COM", "LPT")
                for digit in "123456789¹²³"
            }
        )
    )


@dataclass(frozen=True)
class Choice:
    path: Path
    state: Project
    digest: str | None
    recovered: bool = False

    @classmethod
    def open(cls, path):
        path = Path(path).absolute()
        if path.suffix.lower() != EXT:
            raise ValueError(f"Choose a {APP_NAME} project")
        return cls(path, *Library.open(path))

    @classmethod
    def resume(cls, library):
        state = library.restore()
        if state is not None:
            return cls(
                library.path,
                state,
                library.digest,
                library.recovered or library.warning,
            )
        return None

    @classmethod
    def new(cls, folder, name, ratio, fps):
        if not valid_name(name):
            raise ValueError("Choose a valid folder name")
        style = load(ROOT / "presets" / f"05-{ORIGINALS[4]}.json")
        state = Project(
            (Cue(0, 3000, ""),),
            style,
            title=name,
            ratio=ratio,
            fps=fps,
            local=True,
            pristine=True,
        )
        project = Path(folder).absolute() / name
        target = project / (name + EXT)
        raw = packed(state.encode())
        # An exclusive directory prevents collisions, including another running creator.
        project.mkdir(exist_ok=False)
        try:
            atomic(target, raw)
        except OSError:
            try:
                project.rmdir()
            except OSError:
                pass
            raise
        return cls(target, state, sha256(raw).hexdigest())

    def protect(self, library):
        """Keep uncommitted edits available even when the user starts elsewhere."""
        if not self.recovered and self.digest and self.path.is_file():
            return
        try:
            if self.path.is_file() and Library.open(self.path)[0] == self.state:
                return
        except (OSError, ValueError, RecursionError):
            pass
        title = (
            self.state.title[:218]
            + " · "
            + datetime.now().strftime("%Y-%m-%d %H-%M-%S")
        )
        copy = library.drafts / ("Recovered-" + uuid4().hex + EXT)
        atomic(copy, packed(replace(self.state, title=title).encode()))
        library.catalog[copy] = title

    def activate(self, library, previous=None):
        if previous is not None and previous.path != self.path:
            previous.protect(library)
        library.assign(self.path, self.digest)
        library.recovered = self.recovered
        library.warning = False
        library.record(self.state.title)
        library.checkpoint(self.state, clean=False)
        return self.state
