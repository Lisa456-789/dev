"""
深度估计模块 —— SGBM 视差 → 逐像素深度图。
"""

import cv2
import numpy as np
from config import MIN_DISP, NUM_DISP, BLOCK_SIZE, DEPTH_MIN, DEPTH_MAX


class DepthEstimator:
    def __init__(self, stereo_camera):
        self.cam = stereo_camera
        self._sgbm = cv2.StereoSGBM_create(
            minDisparity=MIN_DISP,
            numDisparities=NUM_DISP,
            blockSize=BLOCK_SIZE,
            P1=8 * 3 * BLOCK_SIZE ** 2,
            P2=32 * 3 * BLOCK_SIZE ** 2,
            disp12MaxDiff=1,
            uniquenessRatio=10,
            speckleWindowSize=100,
            speckleRange=32,
            mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY,
        )

        self.disparity = None
        self.depth_map = None
        self.mask = None

    # ------------------------------------------------------------------
    def compute(self, grayL, grayR):
        """从灰度对计算视差图和深度图，返回 (disparity, depth_map, mask)"""
        f = self.cam.focal_px
        B = self.cam.baseline_mm

        self.disparity = self._sgbm.compute(grayL, grayR).astype(np.float32) / 16.0
        self.mask = (self.disparity > MIN_DISP) & (self.disparity < NUM_DISP)

        self.depth_map = np.zeros_like(self.disparity)
        self.depth_map[self.mask] = f * B / self.disparity[self.mask]
        self.depth_map[(self.depth_map < DEPTH_MIN) | (self.depth_map > DEPTH_MAX)] = 0
        self.mask = self.depth_map > 0

        return self.disparity, self.depth_map, self.mask

    # ------------------------------------------------------------------
    def depth_at(self, x, y):
        """获取单点深度 (mm)，无有效值时返回 -1"""
        if self.depth_map is None:
            return -1
        x = int(np.clip(x, 0, self.depth_map.shape[1] - 1))
        y = int(np.clip(y, 0, self.depth_map.shape[0] - 1))
        if self.mask[y, x]:
            return self.depth_map[y, x]
        return -1

    def depth_in_box(self, box):
        """
        获取检测框内物体深度。
        box: [x1, y1, x2, y2]
        策略：取框底部中心 5x5 区域的中位数（底部更贴近物体真实位置）。
        """
        if self.depth_map is None:
            return -1
        x1, y1, x2, y2 = map(int, box)
        # 底部中心
        cx = (x1 + x2) // 2
        by = y2
        # 采样区域
        rx = slice(max(cx - 4, 0), min(cx + 5, self.depth_map.shape[1]))
        ry = slice(max(by - 10, 0), min(by + 2, self.depth_map.shape[0]))
        roi = self.depth_map[ry, rx]
        roi_mask = self.mask[ry, rx]
        if roi_mask.any():
            return float(np.median(roi[roi_mask]))
        return -1

    # ------------------------------------------------------------------
    def disparity_vis(self):
        """视差彩色图"""
        if self.disparity is None:
            return None
        disp = cv2.normalize(self.disparity, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        disp[~self.mask] = 0
        return cv2.applyColorMap(disp, cv2.COLORMAP_JET)

    def depth_vis(self, max_mm=4000):
        """深度彩色图"""
        if self.depth_map is None:
            return None
        clipped = np.clip(self.depth_map, 0, max_mm)
        vis = cv2.normalize(clipped, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        vis[~self.mask] = 0
        return cv2.applyColorMap(vis, cv2.COLORMAP_TURBO)
