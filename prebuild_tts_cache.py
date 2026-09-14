#!/usr/bin/env python3
"""Backward-compatible TTS cache launcher."""

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from stereo_assistant.tools.prebuild_tts_cache import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
