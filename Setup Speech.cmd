@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run Setup.cmd first
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install --only-binary=:all: "faster-whisper==1.2.1" || exit /b 1
".venv\Scripts\python.exe" -P -B -c "from faster_whisper import WhisperModel; print('Speech runtime ready')" || exit /b 1
echo Open Auto sync and select your local CTranslate2 Whisper model folder
echo The editor does not download models
pause
