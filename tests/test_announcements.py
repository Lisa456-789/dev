from __future__ import annotations

import unittest

from stereo_assistant.announcements import (
    AnnouncementPlanner,
    direction_word,
    distance_word,
)
from stereo_assistant.config import CameraConfig, SpeechConfig
from stereo_assistant.models import Detection, Observation


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def observation(distance_mm: float, track_id: int = 7) -> Observation:
    return Observation(
        Detection((280, 100, 360, 400), "person", "行人", 0.9, track_id),
        distance_mm,
    )


class AnnouncementTests(unittest.TestCase):
    def test_direction_words_cover_five_regions(self) -> None:
        self.assertEqual(direction_word((0, 0, 64, 20), 640), "左侧")
        self.assertEqual(direction_word((128, 0, 256, 20), 640), "左前方")
        self.assertEqual(direction_word((256, 0, 384, 20), 640), "前方")
        self.assertEqual(direction_word((384, 0, 512, 20), 640), "右前方")
        self.assertEqual(direction_word((576, 0, 640, 20), 640), "右侧")

    def test_distance_word_formats_human_readable_values(self) -> None:
        self.assertEqual(distance_word(-1), "")
        self.assertEqual(distance_word(320), "约32厘米")
        self.assertEqual(distance_word(1000), "约1米")
        self.assertEqual(distance_word(1550), "约1.6米")
        self.assertEqual(distance_word(3000), "远处")

    def test_urgent_announcement_has_priority_zero(self) -> None:
        planner = AnnouncementPlanner(CameraConfig(), SpeechConfig())
        messages = planner.plan([observation(400)])
        self.assertEqual(messages[0].priority, 0)
        self.assertEqual(messages[0].text, "前方行人，约40厘米")

    def test_history_updates_during_cooldown(self) -> None:
        clock = Clock()
        planner = AnnouncementPlanner(CameraConfig(), SpeechConfig(), clock=clock)
        self.assertEqual(planner.plan([observation(2000)])[0].priority, 2)

        for now, distance in (
            (0.5, 1800),
            (1.0, 1600),
            (1.5, 1400),
            (2.0, 1200),
            (2.5, 1000),
        ):
            clock.now = now
            self.assertEqual(planner.plan([observation(distance)]), [])

        clock.now = 3.0
        messages = planner.plan([observation(800)])
        self.assertEqual(messages[0].text, "前方行人靠近中，约0.8米")

    def test_brief_detection_gap_does_not_reset_cooldown(self) -> None:
        clock = Clock()
        planner = AnnouncementPlanner(CameraConfig(), SpeechConfig(), clock=clock)
        self.assertTrue(planner.plan([observation(1500)]))
        clock.now = 1.0
        self.assertEqual(planner.plan([]), [])
        clock.now = 1.5
        self.assertEqual(planner.plan([observation(1500)]), [])


if __name__ == "__main__":
    unittest.main()
