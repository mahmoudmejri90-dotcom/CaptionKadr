@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -m pip install pyinstaller==6.21.0 || exit /b 1
".venv\Scripts\python.exe" -m PyInstaller --windowed --onedir --name CaptionKadr --add-data "motiontype/presets:motiontype/presets" --add-data "motiontype/theme.qss:motiontype" --add-data "motiontype/chevron.svg:motiontype" --add-data "motiontype/samples.json:motiontype" --add-data "motiontype/languages.json:motiontype" --add-data "motiontype/listen.py:motiontype" --icon docs/app.ico main.py
