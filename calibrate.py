#!/usr/bin/env python3
"""Backward-compatible calibration launcher."""

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from stereo_assistant.tools.calibrate import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
