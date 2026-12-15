"""Compile the small, source-carrying Windows installer with .NET Framework."""
import os
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent


def payload():
    yield from ("main.py", "LICENSE", "THIRD_PARTY.md", "docs/app.ico",
                "setup.lock", "installed.py")
    for folder in ("motiontype", "examples"):
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file() and path.suffix.lower() in {
                ".json", ".py", ".svg", ".qss", ".srt", ".vtt"
            } and not {"models", "__pycache__"}.intersection(path.parts):
                yield path.relative_to(ROOT).as_posix()


if __name__ == "__main__":
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    target = ROOT / "dist/CaptionKadr-Setup.exe"
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "editor.zip"
        with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=9) as z:
            for name in payload():
                z.write(ROOT / name, name)
        subprocess.run([
            str(compiler), "/nologo", "/target:winexe", "/platform:x64",
            "/optimize+", "/win32icon:docs/app.ico", "/codepage:65001",
            "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll",
            "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:Microsoft.CSharp.dll",
            f"/resource:{archive},editor.zip", f"/out:{target}", "WindowsSetup.cs",
        ], cwd=ROOT, check=True)
    print(target)
