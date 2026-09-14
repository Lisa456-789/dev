from __future__ import annotations

import time
import unittest

from stereo_assistant.config import (
    DetectionConfig,
    MonitoringConfig,
    PipelineConfig,
)
from stereo_assistant.models import Detection, DetectionBatch
from stereo_assistant.performance import PerformanceMonitor
from stereo_assistant.pipeline import LatestQueue, VisionPipeline


class FakeCamera:
    def __init__(self) -> None:
        self.closed = False

    def capture_rectified(self):
        time.sleep(0.002)
        return "left", "right", "gray-left", "gray-right"

    def close(self) -> None:
        self.closed = True


class FakeDepth:
    def compute(self, _left, _right):
        return "disparity", "depth", "mask"

    def depth_in_box(self, _box) -> float:
        return 1000.0


class FakeDetector:
    async_enabled = False

    def __init__(self) -> None:
        self.closed = False

    def detect_batch(self, frame_id, _frame, submitted_at):
        completed_at = time.monotonic()
        return DetectionBatch(
            frame_id=frame_id,
            detections=(Detection((1, 2, 3, 4), "person", "行人", 0.9, 1),),
            submitted_at=submitted_at,
            completed_at=completed_at,
            inference_seconds=0.001,
        )

    def close(self) -> None:
        self.closed = True


class PipelineTests(unittest.TestCase):
    def test_latest_queue_drops_old_values(self) -> None:
        latest = LatestQueue[int](maxsize=2)
        latest.put(1)
        latest.put(2)
        latest.put(3)
        self.assertEqual(latest.get_nowait(), 2)
        self.assertEqual(latest.get_nowait(), 3)

    def test_pipeline_produces_observations_and_owns_resources(self) -> None:
        camera = FakeCamera()
        detector = FakeDetector()
        detection_config = DetectionConfig(async_enabled=False, every_n_frames=1)
        pipeline = VisionPipeline(
            camera=camera,
            depth=FakeDepth(),
            detector=detector,
            detection_config=detection_config,
            pipeline_config=PipelineConfig(watchdog_enabled=False),
            monitor=PerformanceMonitor(MonitoringConfig(enabled=False)),
            include_visuals=False,
        )
        pipeline.start()
        try:
            frame = pipeline.get(timeout=1.0)
            self.assertEqual(frame.observations[0].distance_mm, 1000.0)
            self.assertEqual(frame.observations[0].detection.class_name, "person")
            self.assertIsNone(frame.left)
        finally:
            pipeline.close()
        self.assertTrue(camera.closed)
        self.assertTrue(detector.closed)


if __name__ == "__main__":
    unittest.main()
