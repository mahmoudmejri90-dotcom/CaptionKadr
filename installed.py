"""Start the online installer's private copy, without changing system settings."""
import os
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BIN = ROOT.parent / "media" / "bin"
os.environ["PATH"] = os.pathsep.join((str(BIN), os.environ.get("PATH", "")))
sys.path.insert(0, str(ROOT))


def verify(mode):
    import subprocess
    from PySide6 import QtWidgets, QtMultimedia
    from motiontype.export import ffmpeg
    from motiontype.speech import discover

    assert Path(ffmpeg()).samefile(BIN / "ffmpeg.exe")
    for tool in ("ffmpeg", "ffprobe"):
        subprocess.run([BIN / (tool + ".exe"), "-version"], check=True,
                       stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    if mode != "editor":
        os.environ["HF_HUB_OFFLINE"] = "1"
        from faster_whisper import WhisperModel

        model = ROOT / "motiontype" / "models" / mode
        assert next(discover()).samefile(model)
        WhisperModel(str(model), device="cpu", compute_type="int8",
                     cpu_threads=1, local_files_only=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--verify-runtime"]:
        verify(sys.argv[2])
    else:
        runpy.run_path(str(ROOT / "main.py"), run_name="__main__")
