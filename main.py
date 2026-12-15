import sys
from pathlib import Path

try:
    from PySide6.QtCore import QLockFile, QStandardPaths, QTimer
    from PySide6.QtWidgets import QMessageBox

    from motiontype import APP_NAME, STORAGE_NAME
    from motiontype.launcher import Launcher
    from motiontype.library import Choice
    from motiontype.media import MEDIA, STILLS
    from motiontype.project import Library
    from motiontype.ui import Editor, application
except ImportError as error:
    raise SystemExit(
        f"Run Setup.cmd to install Qt for Python first ({error})"
    ) from error


def library_root():
    return (
        Path(QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation))
        / STORAGE_NAME
    )


def select_startup(library):
    previous = Choice.resume(library)
    chooser = Launcher(library, previous)
    if not chooser.exec():
        chooser.deleteLater()
        return None
    state = chooser.choice.activate(library, previous)
    chooser.deleteLater()
    return state


def main():
    app = application()
    media_check = "--media-check" in sys.argv
    speech_check = "--speech-check" in sys.argv
    smoke = "--smoke-test" in sys.argv or media_check or speech_check
    direct = len(sys.argv) == 2 and Path(sys.argv[1]).suffix.lower() in (
        ".motiontype",
        ".json",
        ".srt",
        ".vtt",
        *MEDIA,
        *STILLS,
    )
    initial = None
    try:
        library = None
        if not smoke:
            root = library_root()
            root.mkdir(parents=True, exist_ok=True)
            lock = QLockFile(str(root / "editor.lock"))
            lock.setStaleLockTime(0)
            if not lock.tryLock(100):
                QMessageBox.information(
                    None,
                    APP_NAME,
                    "A session is already open or the project folder is locked",
                )
                return 1
            library = Library(root)
            if not direct:
                initial = select_startup(library)
                if initial is None:
                    return 0
        editor = Editor(library, initial=initial)
    except (ValueError, OSError) as exc:
        QMessageBox.critical(None, APP_NAME, str(exc))
        return 1
    if smoke:
        # Wait for the main thread's cleanup slot. QThread.finished can fire
        # before a queued cleanup, while closeEvent still protects the job.
        app.setQuitOnLastWindowClosed(False)
        poll = QTimer(editor)
        poll.setInterval(125)

        def check_result():
            if editor.job is None:
                poll.stop()
                ok = editor.progress.value() == 100
                editor.close()
                app.exit(0 if ok else 1)

        def run_test(path, kind):
            editor.start_job(path, kind)
            poll.start()
            QTimer.singleShot(120000, editor.cancel_job)

        poll.timeout.connect(check_result)
        editor.error = lambda exc: None

    if speech_check:
        # Packaged integration check. Never read the user's project or write preferences.
        from dataclasses import replace

        from motiontype.sequence import inspect_clip
        from motiontype.speech import SyncDialog

        required = ["fixture.mp4", "plate.png", "voice-en.wav"]
        if not all(Path(f).is_file() for f in required) or any(
            Path(f).exists() for f in ("speech.png", "sequence.png", "speech.mp4")
        ):
            return 1
        editor.resize(1430, 880)
        editor.ensurePolished()
        editor.media.mute(True)
        shot, plate, voice = (inspect_clip(Path(f).absolute()) for f in required)
        editor.new_cut()
        editor.set_clips(
            (
                replace(shot, duration=1700),
                replace(plate, duration=1600),
                replace(shot.duplicate(), start=2000, duration=2100),
                voice,
            )
        )
        stage = QTimer(editor)
        stage.setInterval(220)
        dialog = None

        def analyze():
            nonlocal dialog
            if not editor.media.ready:
                return
            if dialog is None:
                dialog = SyncDialog(editor)
                dialog.lang.setCurrentIndex(1)
                dialog.start()
                return
            if dialog.proc:
                return
            stage.stop()
            if not dialog.proposal or len(dialog.field_map) < 7:
                print(dialog.status.text()) if sys.stdout else None
                dialog.grab().save("speech.png")
                dialog.reject()
                editor.close()
                app.exit(6)
                return
            dialog.grab().save("speech.png")
            dialog.apply()
            editor.apply_preset(editor.presets[120], 0)
            editor.seek(17)
            editor.grab().save("sequence.png")
            run_test(Path("speech.mp4"), "review")

        def cutoff():
            if stage.isActive():
                stage.stop()
                if dialog is not None:
                    dialog.reject()
                editor.close()
                app.exit(7)

        stage.timeout.connect(analyze)
        stage.start()
        QTimer.singleShot(240000, cutoff)
        ret = app.exec()
        return ret or int(not Path("speech.mp4").is_file())
    if media_check:
        from motiontype.gallery import Gallery
        from motiontype.rhythm import Rhythm

        if not Path("fixture.mp4").is_file() or any(
            Path(f).exists()
            for f in ("preview.png", "catalog.png", "timing.png", "composite.mp4")
        ):
            return 1
        editor.resize(1400, 890)
        editor.ensurePolished()
        editor.media.mute(True)
        editor.apply_preset(editor.presets[5], 1)
        editor.seek(42)
        editor.load_path(Path("fixture.mp4").absolute())
        panel = Gallery(editor)
        panel.group.setCurrentIndex(panel.group.findData("3D"))
        panel.tiles.setCurrentRow(6)

        def verify():
            ref = editor.media
            if (
                not ref.ready
                or not ref.peaks
                or ref.picture is None
                or len(editor.presets) < 240
            ):
                app.exit(3)
                return
            if abs(ref.last_video_ms - 1400) > 35:
                app.exit(4)
                return
            editor.grab().save("preview.png")
            panel.grab().save("catalog.png")
            panel.reject()
            timing = Rhythm(editor)
            timing.adjust(1, 810)
            timing.grab().save("timing.png")
            timing.apply()
            if editor.cues[0].exact[1].start != 810:
                app.exit(5)
                return
            editor.undo()
            run_test(Path("composite.mp4"), "review")

        QTimer.singleShot(4500, verify)
        ret = app.exec()
        editor.media.clear()
        return ret or int(not Path("composite.mp4").is_file())
    if smoke:
        if Path("smoke.mov").exists() or Path("window.png").exists():
            raise SystemExit("Use an empty working directory for the smoke test")
        editor.resize(1280, 760)
        editor.ensurePolished()
        editor.grab().save("window.png")
        QTimer.singleShot(0, lambda: run_test(Path("smoke.mov"), "mov"))
        ret = app.exec()
        return ret or int(not Path("smoke.mov").is_file())
    editor.showMaximized()
    if direct:
        editor.load_path(sys.argv[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
