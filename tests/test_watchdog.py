from __future__ import annotations

import unittest

from stereo_assistant.config import PipelineConfig
from stereo_assistant.watchdog import PipelineWatchdog


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class WatchdogTests(unittest.TestCase):
    def test_failure_callback_runs_once_until_next_heartbeat(self) -> None:
        clock = Clock()
        failures = []
        watchdog = PipelineWatchdog(
            PipelineConfig(
                watchdog_warning_seconds=0.5,
                watchdog_failure_seconds=1.0,
            ),
            on_failure=lambda stage, duration: failures.append((stage, duration)),
            clock=clock,
        )
        watchdog.register("capture")
        clock.now = 0.6
        watchdog.check_once()
        self.assertEqual(failures, [])
        clock.now = 1.1
        watchdog.check_once()
        watchdog.check_once()
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0][0], "capture")

        watchdog.beat("capture")
        clock.now = 2.2
        watchdog.check_once()
        self.assertEqual(len(failures), 2)


if __name__ == "__main__":
    unittest.main()
