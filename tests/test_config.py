from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from stereo_assistant.config import AppConfig, DepthConfig, DetectionConfig


class ConfigTests(unittest.TestCase):
    def test_environment_overrides_are_typed(self) -> None:
        values = {
            "FRAME_WIDTH": "800",
            "DEPTH_NUM_DISPARITIES": "128",
            "YOLO_CONFIDENCE": "0.55",
            "YOLO_ASYNC_ENABLED": "false",
            "PIPELINE_BUFFER_SIZE": "3",
            "WATCHDOG_FAILURE_SECONDS": "3.5",
            "PERFORMANCE_SAMPLE_WINDOW": "90",
            "TTS_WARMUP_ENABLED": "false",
            "SPEECH_URGENT_DISTANCE_MM": "750",
        }
        with patch.dict("os.environ", values, clear=False):
            config = AppConfig.load(Path("/path/that/does/not/exist"))
        self.assertEqual(config.camera.width, 800)
        self.assertEqual(config.depth.num_disparities, 128)
        self.assertEqual(config.detection.confidence, 0.55)
        self.assertFalse(config.detection.async_enabled)
        self.assertEqual(config.pipeline.buffer_size, 3)
        self.assertEqual(config.pipeline.watchdog_failure_seconds, 3.5)
        self.assertEqual(config.monitoring.sample_window, 90)
        self.assertFalse(config.tts.warmup_enabled)
        self.assertEqual(config.speech.urgent_distance_mm, 750)

    def test_num_disparities_validation(self) -> None:
        for value in (0, 15, 97):
            with self.subTest(value=value), self.assertRaises(ValueError):
                DepthConfig(num_disparities=value)

    def test_detection_interval_must_be_positive(self) -> None:
        with self.assertRaises(ValueError):
            DetectionConfig(every_n_frames=0)

    def test_invalid_boolean_environment_value_is_rejected(self) -> None:
        with patch.dict("os.environ", {"DEPTH_USE_WLS": "sometimes"}, clear=False):
            with self.assertRaises(ValueError):
                AppConfig.load(Path("/path/that/does/not/exist"))


if __name__ == "__main__":
    unittest.main()
