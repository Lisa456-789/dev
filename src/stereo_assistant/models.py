"""Small shared domain models with no hardware dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class Detection:
    box: Sequence[float]
    class_name: str
    class_name_cn: str
    confidence: float
    track_id: int | None = None


@dataclass(frozen=True)
class Observation:
    detection: Detection
    distance_mm: float


@dataclass(frozen=True)
class Announcement:
    text: str
    priority: int


@dataclass(frozen=True)
class DetectionBatch:
    frame_id: int
    detections: tuple[Detection, ...]
    submitted_at: float
    completed_at: float
    inference_seconds: float
