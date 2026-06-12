"""
双目摄像头模块 —— 捕获、标定加载、图像校正。
优化版：重试机制、异常恢复。
"""

import cv2
import numpy as np
import time
import os
from picamera2 import Picamera2
from config import (FRAME_W, FRAME_H, CAM_LEFT, CAM_RIGHT, CALIB_PATH,
                    BASELINE_MM, CAM_INIT_RETRY, CAM_INIT_RETRY_DELAY)


def _estimate_intrinsics():
    """估算内参（标定前的回退方案）"""
    fx = 520.0
    cx, cy = FRAME_W / 2, FRAME_H / 2
    K = np.array([[fx, 0, cx], [0, fx, cy], [0, 0, 1]], dtype=np.float64)
    D = np.zeros((1, 5), dtype=np.float64)
    return K, D


class StereoCamera:
    def __init__(self):
        self.cam_left = None
        self.cam_right = None
        self.baseline_mm = BASELINE_MM
        self.focal_px = 520.0
        self.mapLx = self.mapLy = self.mapRx = self.mapRy = None

        # 带重试的初始化
        self._init_cameras_with_retry()
        self._load_calibration()

    # ------------------------------------------------------------------
    def _init_cameras_with_retry(self):
        """带重试机制的相机初始化"""
        for attempt in range(1, CAM_INIT_RETRY + 1):
            try:
                print(f"[相机] 初始化尝试 {attempt}/{CAM_INIT_RETRY}")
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

                # 测试采集
                _ = self.cam_left.capture_array()
                _ = self.cam_right.capture_array()

                print("[相机] 初始化成功")
                return
            except Exception as e:
                print(f"[相机] 初始化失败 (尝试 {attempt}/{CAM_INIT_RETRY}): {e}")
                self._cleanup_cameras()
                if attempt < CAM_INIT_RETRY:
                    time.sleep(CAM_INIT_RETRY_DELAY)
                else:
                    raise RuntimeError(f"相机初始化失败，已重试 {CAM_INIT_RETRY} 次") from e

    def _cleanup_cameras(self):
        """清理相机资源"""
        try:
            if self.cam_left:
                self.cam_left.stop()
                self.cam_left.close()
        except:
            pass
        try:
            if self.cam_right:
                self.cam_right.stop()
                self.cam_right.close()
        except:
            pass
        self.cam_left = None
        self.cam_right = None

    # ------------------------------------------------------------------
    def _load_calibration(self):
        if os.path.exists(CALIB_PATH):
            try:
                d = np.load(CALIB_PATH)
                required_keys = ["K0", "T", "map0x", "map0y", "map1x", "map1y"]
                missing_keys = [k for k in required_keys if k not in d]
                if missing_keys:
                    raise KeyError(f"标定文件缺少键: {missing_keys}")

                K0 = d["K0"]
                self.focal_px = float(K0[0, 0])
                self.baseline_mm = float(abs(d["T"][0, 0]))
                self.mapLx = d["map0x"]
                self.mapLy = d["map0y"]
                self.mapRx = d["map1x"]
                self.mapRy = d["map1y"]
                print(f"[相机] 标定已加载  f={self.focal_px:.0f}px  baseline={self.baseline_mm:.1f}mm")
            except Exception as e:
                print(f"[相机] 标定文件损坏 ({e})，使用估算值")
                self._build_fallback_maps()
        else:
            print(f"[相机] 无标定文件，使用估算值  (baseline={self.baseline_mm}mm)")
            self._build_fallback_maps()

    def _build_fallback_maps(self):
        K, D = _estimate_intrinsics()
        K0 = K
        R = np.eye(3, dtype=np.float64)
        T = np.array([[self.baseline_mm], [0], [0]], dtype=np.float64)

        # 验证基线距离合理性
        if abs(self.baseline_mm) < 1.0 or abs(self.baseline_mm) > 200.0:
            print(f"[相机] 警告：基线距离异常 ({self.baseline_mm}mm)，使用默认值32.7mm")
            self.baseline_mm = 32.7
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
        """返回原始左右图像 (不校正)，带异常恢复"""
        try:
            return self.cam_left.capture_array(), self.cam_right.capture_array()
        except Exception as e:
            print(f"[相机] 采集异常: {e}，尝试恢复")
            # 尝试重新初始化
            try:
                self._cleanup_cameras()
                time.sleep(0.5)
                self._init_cameras_with_retry()
                return self.cam_left.capture_array(), self.cam_right.capture_array()
            except Exception as e2:
                print(f"[相机] 恢复失败: {e2}")
                raise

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
        self._cleanup_cameras()
