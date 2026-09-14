# Project guidance

The project is documented in `README.md` and `docs/ARCHITECTURE.md`.

- Keep importable application code under `src/stereo_assistant/`.
- Keep hardware-independent decision logic independently testable.
- Do not initialize cameras, audio devices, models, or cloud clients at import time.
- Preserve `python main.py` as a backward-compatible launcher.
- Run `ruff check .` and `python -m unittest discover -s tests` before merging changes.
