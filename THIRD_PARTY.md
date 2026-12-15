# Third-party notices

Mahmoud Mejri licenses the original CaptionKadr code and included examples under the MIT license

- [Qt for Python](https://doc.qt.io/qtforpython-6/) uses PySide6 Essentials, Addons and Shiboken6 6.10.2 from The Qt Company and contributors. This project uses the LGPLv3 option for the dynamically loaded Qt modules and bindings. See the [LGPL](https://www.gnu.org/licenses/lgpl-3.0.html), [GPL](https://www.gnu.org/licenses/gpl-3.0.html), [Qt source archives](https://download.qt.io/archive/qt/6.10/6.10.2/single/), [binding sources](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.10.2-src/) and [Qt third-party notices](https://doc.qt.io/qt-6.10/licenses-used-in-qt.html)
- The local Windows build keeps replaceable DLLs and extension modules in `_internal`. You may replace those libraries with compatible modified versions and reverse-engineer for debugging those modifications. Keep a backup and rebuild from source with compatible bindings if necessary
- [Python](https://docs.python.org/3/license.html) uses the PSF license and includes separate notices for bundled components. [PyInstaller](https://pyinstaller.org/en/stable/license.html) uses the GPL with an exception for packaged applications
- [FFmpeg](https://ffmpeg.org/legal.html) runs as a separate executable installed by the user. Licensing varies with build configuration, including GPL configurations with libx264. The standalone CLI is installed separately. The private Windows evaluation build also includes the [Qt Multimedia backend](https://doc.qt.io/qt-6.10/qtmultimedia-index.html) and its shared FFmpeg 7.1.2 libraries for playback (avcodec, avformat, avutil, swresample and swscale). See [FFmpeg 7.1.2 sources](https://ffmpeg.org/releases/ffmpeg-7.1.2.tar.xz). Check [Qt’s 6.10 series notices](https://doc.qt.io/qt-6.10/qtmultimedia-attribution-ffmpeg.html) and the exact libraries and configuration before public redistribution
- Optional speech uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 1.2.1 and [CTranslate2](https://github.com/OpenNMT/CTranslate2) in a separate Python runtime. The private app does not bundle speech libraries or weights. Check the selected model card and its terms before any redistribution. Setup Speech.cmd installs the worker dependencies into the source virtual environment
- CaptionKadr loads installed fonts. No font files are shipped. Verify the terms of fonts used in your own productions
- DaVinci Resolve is a product of Blackmagic Design. This is an independent tool

## Windows online installer

The setup executable contains the CaptionKadr installer and application source, icon, examples and notices. External components are fetched directly from their upstream distribution sites at install time, checked against [setup.lock](setup.lock) and installed locally for this Windows user

- [Python 3.13.17](https://www.nuget.org/packages/python/3.13.17) from the Python Software Foundation via NuGet, with LICENSE.txt under runtime
- Qt for Python packages and optional speech dependencies from PyPI, with their package metadata in runtime/Lib/site-packages
- [FFmpeg 9.1 Essentials](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) with FFprobe from Gyan, including its LICENSE under media
- Optional [Whisper Base](https://huggingface.co/Systran/faster-whisper-base) or [Whisper Tiny](https://huggingface.co/Systran/faster-whisper-tiny) CTranslate2 model from Systran on Hugging Face

Review the applicable terms, notices and corresponding source requirements before redistributing an installed directory or creating a bundled distribution
