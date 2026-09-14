"""Stereo camera capture and image rectification."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from .config import CameraConfig


LOGGER = logging.getLogger(__name__)


class StereoCamera:
    def __init__(self, config: CameraConfig, calibration_path: Path) -> None:
        try:
            import cv2
            import numpy as np
            from picamera2 import Picamera2
        except ImportError as exc:
            raise RuntimeError(
                "摄像头依赖未安装；请在 Raspberry Pi OS 中安装 picamera2 和 OpenCV"
            ) from exc

        self._cv2 = cv2
        self._np = np
        self.config = config
        self._closed = False
        self.left = Picamera2(camera_num=config.left_index)
        self.right = Picamera2(camera_num=config.right_index)

        try:
            for camera in (self.left, self.right):
                video_config = camera.create_video_configuration(
                    main={
                        "size": (config.width, config.height),
                        "format": "RGB888",
                    }
                )
                camera.configure(video_config)
            self.left.start()
            self.right.start()
            time.sleep(config.warmup_seconds)
        except Exception:
            self.close()
            raise

        self.baseline_mm = config.baseline_mm
        self.focal_px = config.fallback_focal_px
        try:
            self._load_calibration(calibration_path)
        except Exception:
            self.close()
            raise

    def _load_calibration(self, path: Path) -> None:
        if path.is_file():
            try:
                data = self._np.load(path)
                self.focal_px = float(data["K0"][0, 0])
                self.baseline_mm = float(abs(data["T"][0, 0]))
                self.map_left_x = data["map0x"]
                self.map_left_y = data["map0y"]
                self.map_right_x = data["map1x"]
                self.map_right_y = data["map1y"]
                expected = (self.config.height, self.config.width)
                if self.map_left_x.shape != expected:
                    raise ValueError(
                        f"标定分辨率 {self.map_left_x.shape[::-1]} 与相机分辨率 "
                        f"{(self.config.width, self.config.height)} 不一致"
                    )
                LOGGER.info(
                    "已加载标定：f=%.0fpx，baseline=%.1fmm",
                    self.focal_px,
                    self.baseline_mm,
                )
                return
            except Exception as exc:
                LOGGER.warning("标定文件不可用，将采用估算参数：%s", exc)

        LOGGER.warning(
            "未使用标定文件，采用估算参数（baseline=%.1fmm）",
            self.baseline_mm,
        )
        self._build_fallback_maps()

    def _build_fallback_maps(self) -> None:
        cv2 = self._cv2
        np = self._np
        width, height = self.config.width, self.config.height
        intrinsic = np.array(
            [
                [self.focal_px, 0, width / 2],
                [0, self.focal_px, height / 2],
                [0, 0, 1],
            ],
            dtype=np.float64,
        )
        distortion = np.zeros((1, 5), dtype=np.float64)
        rotation = np.eye(3, dtype=np.float64)
        translation = np.array([[self.baseline_mm], [0], [0]], dtype=np.float64)
        rect_left, rect_right, proj_left, proj_right, *_ = cv2.stereoRectify(
            intrinsic,
            distortion,
            intrinsic,
            distortion,
            (width, height),
            rotation,
            translation,
            alpha=0,
        )
        self.map_left_x, self.map_left_y = cv2.initUndistortRectifyMap(
            intrinsic,
            distortion,
            rect_left,
            proj_left,
            (width, height),
            cv2.CV_32FC1,
        )
        self.map_right_x, self.map_right_y = cv2.initUndistortRectifyMap(
            intrinsic,
            distortion,
            rect_right,
            proj_right,
            (width, height),
            cv2.CV_32FC1,
        )

    def capture_rectified(self):
        cv2 = self._cv2
        left = self.left.capture_array()
        right = self.right.capture_array()
        left_rectified = cv2.remap(
            left, self.map_left_x, self.map_left_y, cv2.INTER_LINEAR
        )
        right_rectified = cv2.remap(
            right, self.map_right_x, self.map_right_y, cv2.INTER_LINEAR
        )
        gray_left = cv2.cvtColor(left_rectified, cv2.COLOR_RGB2GRAY)
        gray_right = cv2.cvtColor(right_rectified, cv2.COLOR_RGB2GRAY)
        return left_rectified, right_rectified, gray_left, gray_right

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for camera_name in ("left", "right"):
            camera = getattr(self, camera_name, None)
            if camera is not None:
                try:
                    camera.stop()
                except Exception:
                    LOGGER.debug("关闭 %s 摄像头失败", camera_name, exc_info=True)
