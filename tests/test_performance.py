from __future__ import annotations

import unittest

from stereo_assistant.config import MonitoringConfig
from stereo_assistant.performance import PerformanceMonitor


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class PerformanceMonitorTests(unittest.TestCase):
    def test_snapshot_reports_throughput_resources_and_stage_percentiles(self) -> None:
        clock = Clock()
        monitor = PerformanceMonitor(
            MonitoringConfig(log_interval_frames=100, sample_window=4),
            clock=clock,
            resource_sampler=lambda: (42.0, 128.0),
        )
        monitor.record("depth", 0.010)
        monitor.record("depth", 0.030)
        monitor.frame_completed(0.020)
        clock.now = 0.5
        monitor.frame_completed(0.040)

        snapshot = monitor.snapshot()
        self.assertEqual(snapshot.frame_count, 2)
        self.assertEqual(snapshot.fps, 2.0)
        self.assertEqual(snapshot.cpu_percent, 42.0)
        self.assertEqual(snapshot.memory_mb, 128.0)
        self.assertEqual(snapshot.stages["depth"].mean_ms, 20.0)
        self.assertEqual(snapshot.stages["depth"].max_ms, 30.0)


if __name__ == "__main__":
    unittest.main()
