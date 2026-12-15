"""Isolated, offline speech worker. Reads a JSON job from stdin, emits JSON lines."""

import json
import os
import sys
from pathlib import Path

os.environ.update(
    HF_HUB_OFFLINE="1",
    HF_HUB_DISABLE_TELEMETRY="1",
    TOKENIZERS_PARALLELISM="false",
    OMP_NUM_THREADS="4",
)


def emit(**message):
    print(json.dumps(message, ensure_ascii=True), flush=True)


def load_audio(path):
    import wave

    import numpy as np

    with wave.open(str(path), "rb") as f:
        if (f.getframerate(), f.getsampwidth(), f.getnchannels()) != (16000, 2, 1):
            raise ValueError("Expected mono PCM at 16 kHz")
        return (
            np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype("float32")
            / 32768
        )


def run(job):
    # The private Windows runtime includes the VC libraries beside Shiboken.
    # Keep the directory handle alive through inference, without a global PATH change.
    dlls = Path(sys.executable).parent / "Lib" / "site-packages" / "shiboken6"
    if sys.platform == "win32" and dlls.is_dir():
        _runtime = os.add_dll_directory(str(dlls))
    import numpy as np
    from faster_whisper import WhisperModel

    audio = load_audio(job["audio"])
    if not len(audio) or not np.any(np.abs(audio) > 0.0003):
        emit(words=[], language="")
        return
    path = Path(job["model"])
    for file in ("model.bin", "config.json", "tokenizer.json"):
        if not (path / file).is_file():
            raise ValueError("Missing local speech model")
    emit(progress=8)
    model = WhisperModel(
        str(path),
        device="cpu",
        compute_type="int8",
        cpu_threads=min(5, max(1, (os.cpu_count() or 4) - 1)),
        local_files_only=True,
    )
    emit(progress=18)
    segments, info = model.transcribe(
        audio,
        language=job.get("language") or None,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=470, speech_pad_ms=230),
        condition_on_previous_text=False,
        temperature=0.0,
        beam_size=2,
        initial_prompt=None,
    )
    words = []
    for segment in segments:
        if segment.no_speech_prob < 0.76 or segment.avg_logprob > -0.75:
            for w in segment.words or []:
                if w.word.strip():
                    words.append(
                        [
                            w.word,
                            round(w.start * 1000),
                            round(w.end * 1000),
                            round(float(w.probability), 4),
                        ]
                    )
        emit(
            progress=min(98, 20 + int(78 * segment.end / max(info.duration, 0.01))),
            count=len(words),
        )
    emit(
        words=words,
        language=info.language,
        detected=not bool(job.get("language")),
        language_probability=round(float(info.language_probability), 4),
    )


if __name__ == "__main__":
    try:
        run(json.load(sys.stdin))
    except Exception as exc:
        emit(error=f"{type(exc).__name__}  {str(exc)[:320]}")
        sys.exit(2)
