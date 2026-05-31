"""
双目摄像头模块 —— 捕获、标定加载、图像校正。
"""

import cv2
import numpy as np
import time
import os
from picamera2 import Picamera2
from config import FRAME_W, FRAME_H, CAM_LEFT, CAM_RIGHT, CALIB_PATH, BASELINE_MM


def _estimate_intrinsics():
    """估算内参（标定前的回退方案）"""
    fx = 520.0
    cx, cy = FRAME_W / 2, FRAME_H / 2
    K = np.array([[fx, 0, cx], [0, fx, cy], [0, 0, 1]], dtype=np.float64)
    D = np.zeros((1, 5), dtype=np.float64)
    return K, D


class StereoCamera:
    def __init__(self):
        self.cam_left = Picamera2(camera_num=CAM_LEFT)
        self.cam_right = Picamera2(camera_num=CAM_RIGHT)
        cfg = self.cam_left.create_video_configuration(
            main={"size": (FRAME_W, FRAME_H), "format": "RGB888"}
        )
        self.cam_left.configure(cfg)
        self.cam_right.configure(cfg)
        self.cam_left.start()
        self.cam_right.start()
        time.sleep(1.0)

        self.baseline_mm = BASELINE_MM
        self.focal_px = 520.0
        self.mapLx = self.mapLy = self.mapRx = self.mapRy = None
        self._load_calibration()

    # ------------------------------------------------------------------
    def _load_calibration(self):
        if os.path.exists(CALIB_PATH):
            d = np.load(CALIB_PATH)
            K0 = d["K0"]
            self.focal_px = float(K0[0, 0])
            self.baseline_mm = float(abs(d["T"][0, 0]))
            self.mapLx = d["map0x"]
            self.mapLy = d["map0y"]
            self.mapRx = d["map1x"]
            self.mapRy = d["map1y"]
            print(f"[相机] 标定已加载  f={self.focal_px:.0f}px  baseline={self.baseline_mm:.1f}mm")
        else:
            print(f"[相机] 无标定文件，使用估算值  (baseline={self.baseline_mm}mm)")
            self._build_fallback_maps()

    def _build_fallback_maps(self):
        K, D = _estimate_intrinsics()
        K0 = K
        R = np.eye(3, dtype=np.float64)
        T = np.array([[self.baseline_mm], [0], [0]], dtype=np.float64)
        R1, R2, P1, P2, Q, _, _ = cv2.stereoRectify(
            K, D, K, D, (FRAME_W, FRAME_H), R, T, alpha=0
        )
        self.mapLx, self.mapLy = cv2.initUndistortRectifyMap(
            K, D, R1, P1, (FRAME_W, FRAME_H), cv2.CV_32FC1
        )
        self.mapRx, self.mapRy = cv2.initUndistortRectifyMap(
            K, D, R2, P2, (FRAME_W, FRAME_H), cv2.CV_32FC1
        )

    # ------------------------------------------------------------------
    def capture_raw(self):
        """返回原始左右图像 (不校正)"""
        return self.cam_left.capture_array(), self.cam_right.capture_array()

    def capture_rectified(self):
        """返回校正后的左右图像 + 灰度图"""
        left, right = self.capture_raw()
        left_r = cv2.remap(left, self.mapLx, self.mapLy, cv2.INTER_LINEAR)
        right_r = cv2.remap(right, self.mapRx, self.mapRy, cv2.INTER_LINEAR)
        grayL = cv2.cvtColor(left_r, cv2.COLOR_RGB2GRAY)
        grayR = cv2.cvtColor(right_r, cv2.COLOR_RGB2GRAY)
        return left_r, right_r, grayL, grayR

    # ------------------------------------------------------------------
    def close(self):
        self.cam_left.stop()
        self.cam_right.stop()
