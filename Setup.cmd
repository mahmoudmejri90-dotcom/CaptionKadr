@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
for %%V in (3.13 3.14 3.12 3.11) do (
  py -%%V -c "import sys,struct;sys.exit(struct.calcsize('P')!=8)" >nul 2>&1 && (
    py -%%V -m venv .venv
    if not errorlevel 1 goto install
  )
)
py -3 -m venv .venv
if not errorlevel 1 goto install
python -m venv .venv
if errorlevel 1 goto fail
:install
".venv\Scripts\python.exe" -c "import struct,sys; sys.exit(not (struct.calcsize('P')==8 and (3,11) <= sys.version_info < (3,15)))"
if errorlevel 1 goto fail
rem Qt includes long nested asset names. Use the extended path for pip writes on local drives.
set "CK_PREFIX=%~dp0.venv"
if "%CK_PREFIX:~1,1%"==":" set "CK_PREFIX=\\?\%~dp0.venv"
".venv\Scripts\python.exe" -m pip install --prefix "%CK_PREFIX%" --only-binary=:all: -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -c "from PySide6.QtWidgets import QApplication; from PySide6.QtMultimedia import QMediaPlayer"
if errorlevel 1 goto fail
where ffmpeg >nul 2>&1 || echo For MOV and MP4 install FFmpeg and add it to PATH
where ffprobe >nul 2>&1 || echo For media import add ffprobe to PATH alongside FFmpeg
echo Ready - open Launch.cmd
pause
exit /b 0
:fail
echo Setup failed - install 64-bit Python 3.11 to 3.14 with pip and check your connection
pause
exit /b 1
