"""Main application orchestration for the asynchronous vision pipeline."""

from __future__ import annotations

import logging
import queue

from .announcements import AnnouncementPlanner
from .camera import StereoCamera
from .config import AppConfig
from .depth import DepthEstimator
from .detection import YOLODetector
from .performance import PerformanceMonitor
from .pipeline import ProcessedFrame, VisionPipeline
from .tts import AudioSynthesizer, TTSEngine


LOGGER = logging.getLogger(__name__)


class StereoAssistant:
    def __init__(self, config: AppConfig, quiet: bool = False) -> None:
        self.config = config
        self.quiet = quiet
        self.pipeline: VisionPipeline | None = None
        self.tts: TTSEngine | None = None
        self.monitor = PerformanceMonitor(config.monitoring)

    def run(self, headless: bool = False) -> None:
        import cv2

        LOGGER.info(
            "启动双目视觉助手：异步流水线 / %s / %s",
            "无窗口" if headless else "GUI",
            "静音" if self.quiet else "语音",
        )
        window_created = False
        camera: StereoCamera | None = None
        detector: YOLODetector | None = None
        try:
            # Start cache warmup before hardware/model initialization so both overlap.
            if not self.quiet:
                self.tts = TTSEngine(
                    AudioSynthesizer(
                        self.config.cloud_tts, self.config.paths.tts_cache
                    ),
                    self.config.tts,
                )

            camera = StereoCamera(self.config.camera, self.config.paths.calibration)
            depth = DepthEstimator(
                camera.focal_px,
                camera.baseline_mm,
                self.config.depth,
            )
            detector = YOLODetector(
                self.config.paths.model,
                self.config.detection,
            )
            planner = AnnouncementPlanner(self.config.camera, self.config.speech)
            self.pipeline = VisionPipeline(
                camera=camera,
                depth=depth,
                detector=detector,
                detection_config=self.config.detection,
                pipeline_config=self.config.pipeline,
                monitor=self.monitor,
                include_visuals=not headless,
            )
            camera = None
            detector = None

            if not headless:
                cv2.namedWindow("Stereo Assistant", cv2.WINDOW_NORMAL)
                window_created = True
            self.pipeline.start()

            while True:
                try:
                    frame = self.pipeline.get(
                        timeout=self.config.pipeline.result_timeout_seconds
                    )
                except queue.Empty:
                    self.pipeline.raise_if_failed()
                    continue

                if self.tts is not None:
                    with self.monitor.measure("announce"):
                        for message in planner.plan(frame.observations):
                            LOGGER.info("播报 P%d：%s", message.priority, message.text)
                            self.tts.speak(message.text, message.priority)

                if not headless:
                    with self.monitor.measure("visualization"):
                        dashboard = self._render_dashboard(frame)
                        cv2.imshow("Stereo Assistant", dashboard)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
        except KeyboardInterrupt:
            LOGGER.info("收到退出信号")
        finally:
            if window_created:
                cv2.destroyAllWindows()
            if self.pipeline is not None:
                self.pipeline.close()
                self.pipeline = None
            else:
                if detector is not None:
                    detector.close()
                if camera is not None:
                    camera.close()
            if self.tts is not None:
                self.tts.close()
                self.tts = None

    def _render_dashboard(self, frame: ProcessedFrame):
        import cv2
        import numpy as np

        if any(
            value is None
            for value in (
                frame.left,
                frame.right,
                frame.disparity,
                frame.depth_map,
                frame.depth_mask,
            )
        ):
            raise ValueError("GUI 模式缺少可视化帧数据")

        annotated = frame.left.copy()
        for item in frame.observations:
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

        disparity_image = cv2.normalize(
            frame.disparity, None, 0, 255, cv2.NORM_MINMAX
        ).astype(np.uint8)
        disparity_image[~frame.depth_mask] = 0
        disparity_image = cv2.applyColorMap(disparity_image, cv2.COLORMAP_JET)

        clipped_depth = np.clip(frame.depth_map, 0, 4000)
        depth_image = cv2.normalize(
            clipped_depth, None, 0, 255, cv2.NORM_MINMAX
        ).astype(np.uint8)
        depth_image[~frame.depth_mask] = 0
        depth_image = cv2.applyColorMap(depth_image, cv2.COLORMAP_TURBO)

        top = np.hstack((annotated, frame.right))
        bottom = np.hstack((disparity_image, depth_image))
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

        snapshot = self.monitor.snapshot()
        resource_text = f"FPS:{snapshot.fps:.1f}"
        if snapshot.cpu_percent is not None:
            resource_text += f" CPU:{snapshot.cpu_percent:.0f}%"
        cv2.putText(
            bottom,
            resource_text,
            (width * 2 - 190, height - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4,
            (200, 200, 200),
            1,
        )
        return np.vstack((top, bottom))

    def close(self) -> None:
        if self.pipeline is not None:
            self.pipeline.close()
            self.pipeline = None
        if self.tts is not None:
            self.tts.close()
            self.tts = None
