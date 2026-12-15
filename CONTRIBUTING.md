# Contributing

Run Setup.cmd and use the virtual environment in the README. Keep the app usable without an account, network connection or dedicated GPU

1. Reproduce a bug with a short, shareable input. Include Windows build, font, preset, frame rate and resolution
2. Keep changes small and add a regression test. A rendering change should include matching preview and decoded output measurements or frames
3. Run `.venv\Scripts\python -m unittest discover -s tests -v` with FFmpeg and ffprobe on PATH
4. Describe the change, test evidence, known limits and licenses in the pull request

For a new look, copy [lagoon.json](examples/lagoon.json), follow the [schema](docs/FORMATS.md), load it in the editor and test Arabic, French and mixed text in all three sizes. Submit original settings and a sample frame. Never attach client footage or fonts without permission
