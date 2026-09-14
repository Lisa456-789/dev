from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from stereo_assistant.config import DetectionConfig
from stereo_assistant.detection import YOLODetector


class FakeModel:
    names = {0: "person"}

    def __init__(self, _path: str) -> None:
        self.frames = []

    def track(self, frame, **_kwargs):
        self.frames.append(frame)
        time.sleep(0.005)
        return [SimpleNamespace(boxes=None)]


class AsyncDetectorTests(unittest.TestCase):
    def test_async_detector_eventually_returns_newest_frame(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            model_path = Path(directory) / "model.pt"
            model_path.write_bytes(b"model")
            detector = YOLODetector(
                model_path,
                DetectionConfig(async_enabled=True, queue_size=2),
                model_factory=FakeModel,
            )
            try:
                for frame_id in range(10):
                    detector.submit(frame_id, f"frame-{frame_id}", submitted_at=0.0)
                deadline = time.monotonic() + 1.0
                batch = None
                while time.monotonic() < deadline:
                    batch = detector.latest()
                    if batch is not None and batch.frame_id == 9:
                        break
                    time.sleep(0.01)
                self.assertIsNotNone(batch)
                self.assertEqual(batch.frame_id, 9)
                self.assertEqual(batch.submitted_at, 0.0)
            finally:
                detector.close()


if __name__ == "__main__":
    unittest.main()
