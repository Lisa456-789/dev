"""Thread-safe pipeline timing and process resource monitoring."""

from __future__ import annotations

import logging
import statistics
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Iterator

from .config import MonitoringConfig


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class StageSnapshot:
    count: int
    mean_ms: float
    p95_ms: float
    max_ms: float


@dataclass(frozen=True)
class PerformanceSnapshot:
    frame_count: int
    fps: float
    cpu_percent: float | None
    memory_mb: float | None
    stages: dict[str, StageSnapshot]


class PerformanceMonitor:
    def __init__(
        self,
        config: MonitoringConfig,
        clock: Callable[[], float] = time.perf_counter,
        resource_sampler: Callable[[], tuple[float | None, float | None]] | None = None,
    ) -> None:
        self.enabled = config.enabled
        self._config = config
        self._clock = clock
        self._lock = threading.Lock()
        self._resource_lock = threading.Lock()
        self._durations: dict[str, deque[float]] = {}
        self._frame_times: deque[float] = deque(maxlen=config.sample_window)
        self._frame_count = 0
        self._resource_sampler = resource_sampler or self._build_resource_sampler()

    @contextmanager
    def measure(self, stage: str) -> Iterator[None]:
        if not self.enabled:
            yield
            return
        started = self._clock()
        try:
            yield
        finally:
            self.record(stage, self._clock() - started)

    def record(self, stage: str, duration_seconds: float) -> None:
        if not self.enabled or duration_seconds < 0:
            return
        with self._lock:
            samples = self._durations.setdefault(
                stage, deque(maxlen=self._config.sample_window)
            )
            samples.append(duration_seconds * 1000)

    def frame_completed(self, latency_seconds: float) -> None:
        if not self.enabled:
            return
        now = self._clock()
        with self._lock:
            self._frame_count += 1
            self._frame_times.append(now)
            should_log = self._frame_count % self._config.log_interval_frames == 0
        self.record("end_to_end", latency_seconds)
        if should_log:
            self.log_snapshot()

    def snapshot(self) -> PerformanceSnapshot:
        if not self.enabled:
            return PerformanceSnapshot(0, 0.0, None, None, {})
        with self._lock:
            frame_count = self._frame_count
            frame_times = tuple(self._frame_times)
            durations = {
                stage: tuple(samples) for stage, samples in self._durations.items()
            }
        fps = 0.0
        if len(frame_times) >= 2:
            elapsed = frame_times[-1] - frame_times[0]
            if elapsed > 0:
                fps = (len(frame_times) - 1) / elapsed
        try:
            with self._resource_lock:
                cpu_percent, memory_mb = self._resource_sampler()
        except Exception:
            LOGGER.debug("读取进程资源失败", exc_info=True)
            cpu_percent, memory_mb = None, None
        stages = {
            stage: self._summarize(samples)
            for stage, samples in durations.items()
            if samples
        }
        return PerformanceSnapshot(frame_count, fps, cpu_percent, memory_mb, stages)

    def log_snapshot(self) -> None:
        snapshot = self.snapshot()
        resources = []
        if snapshot.cpu_percent is not None:
            resources.append(f"CPU={snapshot.cpu_percent:.1f}%")
        if snapshot.memory_mb is not None:
            resources.append(f"RAM={snapshot.memory_mb:.0f}MB")
        stages = " ".join(
            f"{name}={stats.mean_ms:.1f}/{stats.p95_ms:.1f}ms"
            for name, stats in sorted(snapshot.stages.items())
        )
        LOGGER.info(
            "性能 frame=%d FPS=%.1f %s | 平均/P95 %s",
            snapshot.frame_count,
            snapshot.fps,
            " ".join(resources),
            stages,
        )

    @staticmethod
    def _summarize(samples: tuple[float, ...]) -> StageSnapshot:
        ordered = sorted(samples)
        p95_index = min(len(ordered) - 1, max(0, round(len(ordered) * 0.95) - 1))
        return StageSnapshot(
            count=len(samples),
            mean_ms=statistics.fmean(samples),
            p95_ms=ordered[p95_index],
            max_ms=ordered[-1],
        )

    @staticmethod
    def _build_resource_sampler() -> Callable[[], tuple[float | None, float | None]]:
        try:
            import psutil

            process = psutil.Process()
            process.cpu_percent(interval=None)

            def sample() -> tuple[float, float]:
                return (
                    process.cpu_percent(interval=None),
                    process.memory_info().rss / 1024 / 1024,
                )

            return sample
        except Exception:
            LOGGER.debug("psutil 不可用，仅记录阶段耗时与 FPS")
            return lambda: (None, None)
