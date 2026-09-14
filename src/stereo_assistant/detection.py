"""YOLO adapter with latest-frame asynchronous inference."""

from __future__ import annotations

import logging
import queue
import threading
import time
from pathlib import Path
from typing import Callable

from .config import DetectionConfig
from .models import Detection, DetectionBatch


LOGGER = logging.getLogger(__name__)


class YOLODetector:
    def __init__(
        self,
        model_path: Path,
        config: DetectionConfig,
        model_factory: Callable[[str], object] | None = None,
    ) -> None:
        if not model_path.is_file():
            raise FileNotFoundError(f"YOLO 模型不存在：{model_path}")
        if model_factory is None:
            try:
                from ultralytics import YOLO
            except ImportError as exc:
                raise RuntimeError("缺少 ultralytics，无法加载 YOLO 模型") from exc
            model_factory = YOLO

        LOGGER.info("加载 YOLO 模型：%s", model_path)
        self._model = model_factory(str(model_path))
        self._config = config
        names = self._model.names
        name_items = names.items() if hasattr(names, "items") else enumerate(names)
        self._class_ids = [
            class_id for class_id, name in name_items if name in config.classes
        ]
        if not self._class_ids:
            raise ValueError("模型类别与检测类别配置没有交集")

        self._input: queue.Queue[tuple[int, float, object]] = queue.Queue(
            maxsize=config.queue_size
        )
        self._results: queue.Queue[DetectionBatch] = queue.Queue(maxsize=1)
        self._running = threading.Event()
        self._worker: threading.Thread | None = None
        self._latest: DetectionBatch | None = None
        self._health_lock = threading.Lock()
        self._inference_started_at: float | None = None
        self._stall_warned = False
        if config.async_enabled:
            self._running.set()
            self._worker = threading.Thread(
                target=self._inference_worker,
                name="yolo-inference",
                daemon=True,
            )
            self._worker.start()
            LOGGER.info("YOLO 异步推理已启用")

    @property
    def async_enabled(self) -> bool:
        return self._config.async_enabled

    def submit(self, frame_id: int, frame, submitted_at: float | None = None) -> None:
        if not self.async_enabled or not self._running.is_set():
            raise RuntimeError("异步 YOLO 未启用或已经关闭")
        submitted = time.monotonic() if submitted_at is None else submitted_at
        item = (frame_id, submitted, frame)
        _put_latest(self._input, item)

    def latest(self) -> DetectionBatch | None:
        while True:
            try:
                self._latest = self._results.get_nowait()
            except queue.Empty:
                return self._latest

    def detect_batch(
        self, frame_id: int, frame, submitted_at: float | None = None
    ) -> DetectionBatch:
        submitted = time.monotonic() if submitted_at is None else submitted_at
        started = time.perf_counter()
        results = self._model.track(
            frame,
            persist=True,
            verbose=False,
            conf=self._config.confidence,
            classes=self._class_ids,
            imgsz=self._config.image_size,
        )
        duration = time.perf_counter() - started
        return DetectionBatch(
            frame_id=frame_id,
            detections=tuple(self._parse_results(results[0])),
            submitted_at=submitted,
            completed_at=time.monotonic(),
            inference_seconds=duration,
        )

    def detect(self, frame) -> list[Detection]:
        """Compatibility helper for explicit synchronous inference."""
        return list(self.detect_batch(0, frame).detections)

    def check_health(self, warning_seconds: float, failure_seconds: float) -> None:
        if not self.async_enabled:
            return
        with self._health_lock:
            started_at = self._inference_started_at
            warned = self._stall_warned
        if started_at is None:
            return
        stalled_for = time.monotonic() - started_at
        if stalled_for >= failure_seconds:
            raise TimeoutError(f"YOLO 推理线程已卡死 {stalled_for:.2f}s")
        if stalled_for >= warning_seconds and not warned:
            with self._health_lock:
                self._stall_warned = True
            LOGGER.warning("看门狗：YOLO 推理已耗时 %.0fms", stalled_for * 1000)

    def _parse_results(self, result) -> list[Detection]:
        boxes = result.boxes
        if boxes is None:
            return []
        detections: list[Detection] = []
        for index, (box, class_id) in enumerate(
            zip(boxes.xyxy, boxes.cls, strict=False)
        ):
            class_name = self._model.names[int(class_id)]
            track_id = int(boxes.id[index]) if boxes.id is not None else None
            confidence = float(boxes.conf[index]) if boxes.conf is not None else 1.0
            detections.append(
                Detection(
                    box=box.cpu().numpy(),
                    class_name=class_name,
                    class_name_cn=self._config.classes[class_name],
                    confidence=confidence,
                    track_id=track_id,
                )
            )
        return detections

    def _inference_worker(self) -> None:
        while self._running.is_set():
            try:
                frame_id, submitted_at, frame = self._input.get(timeout=0.25)
            except queue.Empty:
                continue

            # Always infer the newest waiting frame to bound latency under load.
            while True:
                try:
                    frame_id, submitted_at, frame = self._input.get_nowait()
                except queue.Empty:
                    break
            try:
                with self._health_lock:
                    self._inference_started_at = time.monotonic()
                    self._stall_warned = False
                batch = self.detect_batch(frame_id, frame, submitted_at)
                _put_latest(self._results, batch)
            except Exception:
                LOGGER.exception("YOLO 异步推理失败")
            finally:
                with self._health_lock:
                    self._inference_started_at = None
                    self._stall_warned = False

    def close(self) -> None:
        self._running.clear()
        if self._worker is not None:
            self._worker.join(timeout=1.5)
            self._worker = None


def _put_latest(target: queue.Queue, item: object) -> None:
    try:
        target.put_nowait(item)
        return
    except queue.Full:
        pass
    try:
        target.get_nowait()
    except queue.Empty:
        pass
    try:
        target.put_nowait(item)
    except queue.Full:
        # Another producer won the race; keeping its value is acceptable.
        pass
