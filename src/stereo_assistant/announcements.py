"""Direction, distance and motion-aware announcement planning."""

from __future__ import annotations

import time
from collections import deque
from typing import Callable, Sequence

from .config import CameraConfig, SpeechConfig
from .models import Announcement, Observation


class AnnouncementPlanner:
    def __init__(
        self,
        camera: CameraConfig,
        speech: SpeechConfig,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._camera = camera
        self._speech = speech
        self._clock = clock
        self._last_announced: dict[object, float] = {}
        self._history: dict[object, deque[tuple[float, float]]] = {}
        self._last_trend: dict[object, str] = {}
        self._last_seen: dict[object, float] = {}

    def plan(self, observations: Sequence[Observation]) -> list[Announcement]:
        now = self._clock()
        for item in observations:
            self._last_seen[self._key(item)] = now
        self._discard_stale(now)

        urgent: list[str] = []
        normal: list[str] = []

        for item in observations:
            key = self._key(item)
            trend = self._update_trend(key, item.distance_mm, now)

            last = self._last_announced.get(key)
            if last is not None and now - last < self._speech.cooldown_seconds:
                continue
            self._last_announced[key] = now
            if trend:
                self._last_trend[key] = trend

            text = self._text(item, trend)
            is_urgent = (
                item.detection.class_name in self._speech.urgent_classes
                and 0 < item.distance_mm < self._speech.urgent_distance_mm
            )
            (urgent if is_urgent else normal).append(text)

        messages: list[Announcement] = []
        if urgent:
            messages.append(Announcement("，".join(urgent), priority=0))
        if normal:
            messages.append(
                Announcement(
                    "，".join(normal[: self._speech.max_normal_per_cycle]),
                    priority=2,
                )
            )
        return messages

    def _text(self, item: Observation, trend: str) -> str:
        direction = direction_word(item.detection.box, self._camera.width)
        distance = distance_word(item.distance_mm)
        subject = f"{direction}{item.detection.class_name_cn}"
        if trend and distance:
            return f"{subject}{trend}，{distance}"
        if trend:
            return f"{subject}{trend}"
        if distance:
            return f"{subject}，{distance}"
        return subject

    def _update_trend(self, key: object, distance_mm: float, now: float) -> str:
        if distance_mm <= 0:
            return ""

        history = self._history.setdefault(key, deque())
        history.append((now, distance_mm))
        cutoff = now - self._speech.history_seconds
        while history and history[0][0] < cutoff:
            history.popleft()

        if len(history) < 3:
            return ""

        first_distance = history[0][1]
        delta_ratio = self._speech.trend_ratio
        if distance_mm < first_distance * (1.0 - delta_ratio):
            trend = "靠近中"
        elif distance_mm > first_distance * (1.0 + delta_ratio):
            trend = "远离中"
        else:
            return ""

        return "" if self._last_trend.get(key) == trend else trend

    def _key(self, item: Observation) -> object:
        detection = item.detection
        if detection.track_id is not None:
            return ("track", detection.track_id)
        x1, _, x2, _ = detection.box
        center_bucket = round(((x1 + x2) / 2) / 40)
        return ("fallback", detection.class_name, center_bucket)

    def _discard_stale(self, now: float) -> None:
        retention = max(
            self._speech.history_seconds, self._speech.cooldown_seconds
        ) * 2
        stale = {
            key for key, last_seen in self._last_seen.items() if now - last_seen > retention
        }
        for store in (
            self._history,
            self._last_trend,
            self._last_announced,
            self._last_seen,
        ):
            for key in stale:
                store.pop(key, None)


def direction_word(box: Sequence[float], frame_width: int) -> str:
    center_ratio = ((box[0] + box[2]) / 2) / frame_width
    if center_ratio < 0.20:
        return "左侧"
    if center_ratio < 0.40:
        return "左前方"
    if center_ratio < 0.60:
        return "前方"
    if center_ratio < 0.80:
        return "右前方"
    return "右侧"


def distance_word(distance_mm: float) -> str:
    if distance_mm <= 0:
        return ""
    centimeters = distance_mm / 10
    if centimeters < 50:
        return f"约{centimeters:.0f}厘米"
    if centimeters < 300:
        value = f"{centimeters / 100:.1f}".removesuffix(".0")
        return f"约{value}米"
    return "远处"
