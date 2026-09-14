"""Bounded latest-frame pipeline for capture, depth and detection."""

from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import Generic, TypeVar

from .camera import StereoCamera
from .config import DetectionConfig, PipelineConfig
from .depth import DepthEstimator
from .detection import YOLODetector
from .models import DetectionBatch, Observation
from .performance import PerformanceMonitor
from .watchdog import PipelineWatchdog


LOGGER = logging.getLogger(__name__)
T = TypeVar("T")


@dataclass(frozen=True)
class FramePacket:
    frame_id: int
    captured_at: float
    left: object
    right: object
    gray_left: object
    gray_right: object


@dataclass(frozen=True)
class ProcessedFrame:
    frame_id: int
    captured_at: float
    observations: tuple[Observation, ...]
    detection_frame_id: int | None
    left: object | None = None
    right: object | None = None
    disparity: object | None = None
    depth_map: object | None = None
    depth_mask: object | None = None


class LatestQueue(Generic[T]):
    """A bounded queue that drops the oldest value instead of blocking producers."""

    def __init__(self, maxsize: int) -> None:
        self._queue: queue.Queue[T] = queue.Queue(maxsize=maxsize)

    def put(self, item: T) -> None:
        try:
            self._queue.put_nowait(item)
            return
        except queue.Full:
            pass
        try:
            self._queue.get_nowait()
        except queue.Empty:
            pass
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            pass

    def get(self, timeout: float | None = None) -> T:
        return self._queue.get(timeout=timeout)

    def get_nowait(self) -> T:
        return self._queue.get_nowait()


class VisionPipeline:
    def __init__(
        self,
        camera: StereoCamera,
        depth: DepthEstimator,
        detector: YOLODetector,
        detection_config: DetectionConfig,
        pipeline_config: PipelineConfig,
        monitor: PerformanceMonitor,
        include_visuals: bool,
    ) -> None:
        self._camera = camera
        self._depth = depth
        self._detector = detector
        self._detection_config = detection_config
        self._config = pipeline_config
        self._monitor = monitor
        self._include_visuals = include_visuals
        self._captures: LatestQueue[FramePacket] = LatestQueue(
            pipeline_config.buffer_size
        )
        self._results: LatestQueue[ProcessedFrame] = LatestQueue(
            pipeline_config.buffer_size
        )
        self._running = threading.Event()
        self._threads: list[threading.Thread] = []
        self._error: BaseException | None = None
        self._error_lock = threading.Lock()
        self._closed = False
        self._watchdog = PipelineWatchdog(
            pipeline_config,
            on_failure=self._watchdog_failed,
        )
        self._last_detection_batch: DetectionBatch | None = None
        self._last_recorded_detection_frame: int | None = None

    def start(self) -> None:
        if self._running.is_set():
            return
        self._running.set()
        self._watchdog.register("capture")
        self._watchdog.register("depth")
        self._watchdog.start()
        self._threads = [
            threading.Thread(
                target=self._capture_worker,
                name="camera-capture",
                daemon=True,
            ),
            threading.Thread(
                target=self._depth_worker,
                name="depth-processing",
                daemon=True,
            ),
        ]
        for thread in self._threads:
            thread.start()

    def get(self, timeout: float | None = None) -> ProcessedFrame:
        try:
            return self._results.get(timeout=timeout)
        except queue.Empty:
            self.raise_if_failed()
            raise

    def raise_if_failed(self) -> None:
        with self._error_lock:
            error = self._error
        if error is not None:
            raise RuntimeError("视觉流水线已停止") from error

    def _capture_worker(self) -> None:
        frame_id = 0
        while self._running.is_set():
            try:
                with self._monitor.measure("capture"):
                    left, right, gray_left, gray_right = (
                        self._camera.capture_rectified()
                    )
                captured_at = time.monotonic()
                self._captures.put(
                    FramePacket(
                        frame_id=frame_id,
                        captured_at=captured_at,
                        left=left,
                        right=right,
                        gray_left=gray_left,
                        gray_right=gray_right,
                    )
                )
                frame_id += 1
                self._watchdog.beat("capture")
            except Exception as exc:
                if self._running.is_set():
                    error = RuntimeError("双目采集线程异常")
                    error.__cause__ = exc
                    self._fail(error)
                return

    def _depth_worker(self) -> None:
        while self._running.is_set():
            try:
                frame = self._captures.get(timeout=0.25)
            except queue.Empty:
                self._watchdog.beat("depth")
                continue

            try:
                should_detect = (
                    frame.frame_id % self._detection_config.every_n_frames == 0
                )
                if should_detect:
                    if self._detector.async_enabled:
                        self._detector.submit(
                            frame.frame_id,
                            frame.left,
                            submitted_at=time.monotonic(),
                        )
                    else:
                        self._last_detection_batch = self._detector.detect_batch(
                            frame.frame_id,
                            frame.left,
                            submitted_at=time.monotonic(),
                        )

                with self._monitor.measure("depth"):
                    disparity, depth_map, depth_mask = self._depth.compute(
                        frame.gray_left, frame.gray_right
                    )

                if self._detector.async_enabled:
                    self._last_detection_batch = self._detector.latest()
                    self._detector.check_health(
                        self._config.watchdog_warning_seconds,
                        self._config.watchdog_failure_seconds,
                    )
                batch = self._fresh_detection_batch()
                detections = batch.detections if batch is not None else ()
                observations = tuple(
                    Observation(detection, self._depth.depth_in_box(detection.box))
                    for detection in detections
                )
                self._record_yolo_timing(batch)

                processed = ProcessedFrame(
                    frame_id=frame.frame_id,
                    captured_at=frame.captured_at,
                    observations=observations,
                    detection_frame_id=batch.frame_id if batch is not None else None,
                    left=frame.left if self._include_visuals else None,
                    right=frame.right if self._include_visuals else None,
                    disparity=disparity if self._include_visuals else None,
                    depth_map=depth_map.copy() if self._include_visuals else None,
                    depth_mask=depth_mask if self._include_visuals else None,
                )
                self._monitor.frame_completed(time.monotonic() - frame.captured_at)
                self._results.put(processed)
                self._watchdog.beat("depth")
            except Exception as exc:
                if self._running.is_set():
                    error = RuntimeError("深度处理线程异常")
                    error.__cause__ = exc
                    self._fail(error)
                return

    def _fresh_detection_batch(self) -> DetectionBatch | None:
        batch = self._last_detection_batch
        if batch is None:
            return None
        age = time.monotonic() - batch.submitted_at
        if age > self._detection_config.max_result_age_seconds:
            return None
        return batch

    def _record_yolo_timing(self, batch: DetectionBatch | None) -> None:
        if batch is None or batch.frame_id == self._last_recorded_detection_frame:
            return
        self._last_recorded_detection_frame = batch.frame_id
        self._monitor.record("yolo", batch.inference_seconds)
        self._monitor.record("yolo_queue", batch.completed_at - batch.submitted_at)

    def _watchdog_failed(self, stage: str, stalled_for: float) -> None:
        self._fail(
            TimeoutError(f"{stage} 超过 {stalled_for:.2f}s 没有完成处理")
        )

    def _fail(self, error: BaseException) -> None:
        with self._error_lock:
            if self._error is None:
                self._error = error
                LOGGER.error("视觉流水线故障：%s", error)
        self._running.clear()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._running.clear()
        self._watchdog.close()
        self._camera.close()
        self._detector.close()
        current = threading.current_thread()
        for thread in self._threads:
            if thread is not current:
                thread.join(timeout=self._config.shutdown_timeout_seconds)
        self._threads.clear()
