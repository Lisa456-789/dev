"""Main stereo perception application."""

from __future__ import annotations

import logging
import time

from .announcements import AnnouncementPlanner
from .camera import StereoCamera
from .config import AppConfig
from .depth import DepthEstimator
from .detection import YOLODetector
from .models import Observation
from .tts import AudioSynthesizer, TTSEngine


LOGGER = logging.getLogger(__name__)


class StereoAssistant:
    def __init__(self, config: AppConfig, quiet: bool = False) -> None:
        self.config = config
        self.quiet = quiet
        self.camera: StereoCamera | None = None
        self.tts: TTSEngine | None = None
        self._last_detections = []
        self._frame_count = 0
        self._fps = 0.0
        self._fps_started = time.monotonic()

    def run(self, headless: bool = False) -> None:
        import cv2

        LOGGER.info(
            "启动双目视觉助手：%s / %s",
            "无窗口" if headless else "GUI",
            "静音" if self.quiet else "语音",
        )
        self.camera = StereoCamera(self.config.camera, self.config.paths.calibration)
        try:
            depth = DepthEstimator(
                self.camera.focal_px,
                self.camera.baseline_mm,
                self.config.depth,
            )
            detector = YOLODetector(self.config.paths.model, self.config.detection)
            planner = AnnouncementPlanner(self.config.camera, self.config.speech)
            if not self.quiet:
                self.tts = TTSEngine(
                    AudioSynthesizer(
                        self.config.cloud_tts, self.config.paths.tts_cache
                    )
                )
            if not headless:
                cv2.namedWindow("Stereo Assistant", cv2.WINDOW_NORMAL)
        except Exception:
            self.close()
            raise

        try:
            while True:
                frame_started = time.monotonic()
                left, right, gray_left, gray_right = self.camera.capture_rectified()
                depth.compute(gray_left, gray_right)

                if self._frame_count % self.config.detection.every_n_frames == 0:
                    self._last_detections = detector.detect(left)
                observations = [
                    Observation(detection, depth.depth_in_box(detection.box))
                    for detection in self._last_detections
                ]

                if self.tts is not None:
                    for message in planner.plan(observations):
                        LOGGER.info("播报 P%d：%s", message.priority, message.text)
                        self.tts.speak(message.text, message.priority)

                self._update_fps()
                if not headless:
                    dashboard = self._render_dashboard(left, right, depth, observations)
                    cv2.imshow("Stereo Assistant", dashboard)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
                else:
                    elapsed = time.monotonic() - frame_started
                    if elapsed < 0.05:
                        time.sleep(0.05 - elapsed)
        except KeyboardInterrupt:
            LOGGER.info("收到退出信号")
        finally:
            if not headless:
                cv2.destroyAllWindows()
            self.close()

    def _render_dashboard(self, left, right, depth, observations):
        import cv2
        import numpy as np

        annotated = left.copy()
        for item in observations:
            detection = item.detection
            x1, y1, x2, y2 = map(int, detection.box)
            distance = item.distance_mm
            label = (
                f"{detection.class_name_cn} {distance / 10:.0f}cm"
                if distance > 0
                else f"{detection.class_name_cn} ?cm"
            )
            color = (0, 0, 255) if 0 < distance < 1000 else (0, 255, 0)
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
            cv2.putText(
                annotated,
                label,
                (x1, max(y1 - 8, 15)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                2,
            )

        top = np.hstack((annotated, right))
        bottom = np.hstack(
            (depth.disparity_visualization(), depth.depth_visualization())
        )
        width, height = self.config.camera.width, self.config.camera.height
        for index, label in enumerate(("Left + YOLO", "Right")):
            cv2.putText(
                top,
                label,
                (index * width + 5, 18),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (0, 255, 255),
                1,
            )
        for index, label in enumerate(("Disparity", "Depth")):
            cv2.putText(
                bottom,
                label,
                (index * width + 5, 18),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (0, 255, 255),
                1,
            )
        cv2.putText(
            bottom,
            f"FPS:{self._fps:.1f}",
            (width * 2 - 100, height - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4,
            (200, 200, 200),
            1,
        )
        return np.vstack((top, bottom))

    def _update_fps(self) -> None:
        self._frame_count += 1
        if self._frame_count % 30:
            return
        now = time.monotonic()
        self._fps = 30 / max(now - self._fps_started, 1e-6)
        self._fps_started = now
        LOGGER.debug("FPS %.1f", self._fps)

    def close(self) -> None:
        if self.tts is not None:
            self.tts.close()
            self.tts = None
        if self.camera is not None:
            self.camera.close()
            self.camera = None
