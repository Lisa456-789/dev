"""Heartbeat watchdog for long-running pipeline workers."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable

from .config import PipelineConfig


LOGGER = logging.getLogger(__name__)


@dataclass
class _Heartbeat:
    updated_at: float
    warned: bool = False
    failed: bool = False


class PipelineWatchdog:
    def __init__(
        self,
        config: PipelineConfig,
        on_failure: Callable[[str, float], None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.enabled = config.watchdog_enabled
        self._warning_seconds = config.watchdog_warning_seconds
        self._failure_seconds = config.watchdog_failure_seconds
        self._poll_seconds = config.watchdog_poll_seconds
        self._on_failure = on_failure
        self._clock = clock
        self._heartbeats: dict[str, _Heartbeat] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def register(self, stage: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._heartbeats[stage] = _Heartbeat(self._clock())

    def beat(self, stage: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            heartbeat = self._heartbeats.get(stage)
            if heartbeat is None:
                self._heartbeats[stage] = _Heartbeat(self._clock())
                return
            heartbeat.updated_at = self._clock()
            heartbeat.warned = False
            heartbeat.failed = False

    def start(self) -> None:
        if not self.enabled or (self._thread is not None and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="pipeline-watchdog",
            daemon=True,
        )
        self._thread.start()

    def check_once(self) -> None:
        if not self.enabled:
            return
        now = self._clock()
        warnings: list[tuple[str, float]] = []
        failures: list[tuple[str, float]] = []
        with self._lock:
            for stage, heartbeat in self._heartbeats.items():
                stalled_for = now - heartbeat.updated_at
                if stalled_for >= self._failure_seconds and not heartbeat.failed:
                    heartbeat.failed = True
                    failures.append((stage, stalled_for))
                elif stalled_for >= self._warning_seconds and not heartbeat.warned:
                    heartbeat.warned = True
                    warnings.append((stage, stalled_for))

        for stage, stalled_for in warnings:
            LOGGER.warning("看门狗：%s 已 %.0fms 无心跳", stage, stalled_for * 1000)
        for stage, stalled_for in failures:
            LOGGER.error("看门狗：%s 卡死 %.2fs，停止流水线", stage, stalled_for)
            self._on_failure(stage, stalled_for)

    def _run(self) -> None:
        while not self._stop.wait(self._poll_seconds):
            self.check_once()

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=max(self._poll_seconds * 2, 0.2))
            self._thread = None
