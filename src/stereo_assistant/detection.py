"""YOLO object detection and tracking adapter."""

from __future__ import annotations

import logging
from pathlib import Path

from .config import DetectionConfig
from .models import Detection


LOGGER = logging.getLogger(__name__)


class YOLODetector:
    def __init__(self, model_path: Path, config: DetectionConfig) -> None:
        if not model_path.is_file():
            raise FileNotFoundError(f"YOLO 模型不存在：{model_path}")
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError("缺少 ultralytics，无法加载 YOLO 模型") from exc

        LOGGER.info("加载 YOLO 模型：%s", model_path)
        self._model = YOLO(str(model_path))
        self._config = config
        self._class_ids = [
            class_id
            for class_id, name in self._model.names.items()
            if name in config.classes
        ]
        if not self._class_ids:
            raise ValueError("模型类别与检测类别配置没有交集")

    def detect(self, frame) -> list[Detection]:
        results = self._model.track(
            frame,
            persist=True,
            verbose=False,
            conf=self._config.confidence,
            classes=self._class_ids,
        )
        boxes = results[0].boxes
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
