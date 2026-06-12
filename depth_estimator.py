"""
深度估计模块 —— SGBM 视差 → 逐像素深度图。
优化版：ROI计算、时间滤波、自适应策略。
"""

import cv2
import numpy as np
from config import (MIN_DISP, NUM_DISP, BLOCK_SIZE, DEPTH_MIN, DEPTH_MAX,
                    WLS_LAMBDA, WLS_SIGMA, DEPTH_ROI_EXPAND, DEPTH_USE_ROI,
                    DEPTH_TEMPORAL_ALPHA, DEPTH_TEMPORAL_ENABLE, CONSERVATIVE_CLASSES)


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

        self._sgbm_right = None
        self._wls = None
        self._use_wls = False
        try:
            self._sgbm_right = cv2.ximgproc.createRightMatcher(self._sgbm)
            self._wls = cv2.ximgproc.createDisparityWLSFilter(self._sgbm)
            self._wls.setLambda(WLS_LAMBDA)
            self._wls.setSigmaColor(WLS_SIGMA)
            self._use_wls = True
        except (cv2.error, AttributeError):
            print("[深度] WLS 滤波器不可用，回退到原始 SGBM")

        self.disparity = None
        self.depth_map = None
        self.mask = None
        self._depth_buf = None
        self._mask_buf = None

        # 时间滤波缓存 {track_id: smoothed_depth}
        self._temporal_cache = {}

        # ROI缓存
        self._last_rois = None

    # ------------------------------------------------------------------
    def compute(self, grayL, grayR, rois=None):
        """
        从灰度对计算视差图和深度图，返回 (disparity, depth_map, mask)
        rois: 可选的ROI列表 [(x1,y1,x2,y2), ...] 用于优化计算
        """
        f = self.cam.focal_px
        B = self.cam.baseline_mm

        # ROI优化：仅计算感兴趣区域
        if DEPTH_USE_ROI and rois is not None and len(rois) > 0:
            return self._compute_roi(grayL, grayR, rois, f, B)

        # 全图计算（原逻辑）
        if self._use_wls:
            dispL = self._sgbm.compute(grayL, grayR)
            dispR = self._sgbm_right.compute(grayR, grayL)
            self.disparity = self._wls.filter(dispL, grayL, None, dispR).astype(np.float32) / 16.0
        else:
            self.disparity = self._sgbm.compute(grayL, grayR).astype(np.float32) / 16.0

        self.mask = (self.disparity > MIN_DISP) & (self.disparity < NUM_DISP)

        if self._depth_buf is None or self._depth_buf.shape != self.disparity.shape:
            self._depth_buf = np.zeros_like(self.disparity)
            self._mask_buf = np.zeros(self.disparity.shape, dtype=bool)
        else:
            self._depth_buf.fill(0)
            self._mask_buf.fill(False)

        valid = self.mask
        self._depth_buf[valid] = f * B / self.disparity[valid]
        self._mask_buf[valid] = (self._depth_buf[valid] >= DEPTH_MIN) & (self._depth_buf[valid] <= DEPTH_MAX)
        self._depth_buf[~self._mask_buf] = 0

        self.depth_map = self._depth_buf
        self.mask = self._mask_buf

        return self.disparity, self.depth_map, self.mask

    # ------------------------------------------------------------------
    def _compute_roi(self, grayL, grayR, rois, f, B):
        """ROI优化：仅计算检测框区域的深度"""
        h, w = grayL.shape

        # 合并所有ROI为一个掩码
        roi_mask = np.zeros((h, w), dtype=np.uint8)
        expanded_rois = []

        for box in rois:
            x1, y1, x2, y2 = map(int, box)
            # 扩展ROI边界
            expand_w = int((x2 - x1) * DEPTH_ROI_EXPAND)
            expand_h = int((y2 - y1) * DEPTH_ROI_EXPAND)
            x1 = max(0, x1 - expand_w)
            y1 = max(0, y1 - expand_h)
            x2 = min(w, x2 + expand_w)
            y2 = min(h, y2 + expand_h)
            expanded_rois.append((x1, y1, x2, y2))
            roi_mask[y1:y2, x1:x2] = 255

        # 仅对ROI区域计算深度（使用遮罩优化）
        # 注意：SGBM仍需全图，但可以跳过后处理
        if self._use_wls:
            dispL = self._sgbm.compute(grayL, grayR)
            dispR = self._sgbm_right.compute(grayR, grayL)
            self.disparity = self._wls.filter(dispL, grayL, None, dispR).astype(np.float32) / 16.0
        else:
            self.disparity = self._sgbm.compute(grayL, grayR).astype(np.float32) / 16.0

        # 仅在ROI内计算深度
        self.mask = (self.disparity > MIN_DISP) & (self.disparity < NUM_DISP) & (roi_mask > 0)

        if self._depth_buf is None or self._depth_buf.shape != self.disparity.shape:
            self._depth_buf = np.zeros_like(self.disparity)
            self._mask_buf = np.zeros(self.disparity.shape, dtype=bool)
        else:
            self._depth_buf.fill(0)
            self._mask_buf.fill(False)

        valid = self.mask
        # 额外过滤掉视差接近0的点，避免除零产生inf
        safe_disparity = valid & (self.disparity > 0.1)
        np.divide(f * B, self.disparity, out=self._depth_buf, where=safe_disparity)
        self._mask_buf[safe_disparity] = (self._depth_buf[safe_disparity] >= DEPTH_MIN) & (self._depth_buf[safe_disparity] <= DEPTH_MAX)
        self._depth_buf[~self._mask_buf] = 0

        self.depth_map = self._depth_buf
        self.mask = self._mask_buf
        self._last_rois = expanded_rois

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

    def depth_in_box(self, box, method="median", cls_name=None, track_id=None):
        """
        获取检测框内物体深度（带时间滤波和自适应策略）。
        box: [x1, y1, x2, y2]
        method: "median" — 取框内所有有效深度的中位数（默认，最稳健）
                "closest" — 取框内最近点（10%分位数，适合避障）
                "bottom_center" — 原策略，底部中心区域中位数
        cls_name: 物体类别，用于自适应策略
        track_id: 跟踪ID，用于时间滤波
        """
        if self.depth_map is None:
            return -1
        x1, y1, x2, y2 = map(int, box)
        x1 = max(x1, 0)
        y1 = max(y1, 0)
        x2 = min(x2, self.depth_map.shape[1] - 1)
        y2 = min(y2, self.depth_map.shape[0] - 1)
        if x1 >= x2 or y1 >= y2:
            return -1

        # 自适应策略：危险物体使用保守估计
        if cls_name in CONSERVATIVE_CLASSES:
            method = "closest"

        if method == "bottom_center":
            cx = (x1 + x2) // 2
            by = y2
            rx = slice(max(cx - 4, 0), min(cx + 5, self.depth_map.shape[1]))
            ry = slice(max(by - 10, 0), min(by + 2, self.depth_map.shape[0]))
            roi = self.depth_map[ry, rx]
            roi_mask = self.mask[ry, rx]
            if roi_mask.any():
                raw_depth = float(np.median(roi[roi_mask]))
            else:
                return -1
        else:
            roi = self.depth_map[y1:y2, x1:x2]
            roi_mask = self.mask[y1:y2, x1:x2]
            vals = roi[roi_mask]
            if len(vals) == 0:
                return -1

            if method == "closest":
                raw_depth = float(np.percentile(vals, 20))  # 从10%提升到20%，减少噪声
            else:
                raw_depth = float(np.median(vals))

        # 时间滤波
        if DEPTH_TEMPORAL_ENABLE and track_id is not None:
            if track_id in self._temporal_cache:
                smoothed = self._temporal_cache[track_id] * (1 - DEPTH_TEMPORAL_ALPHA) + raw_depth * DEPTH_TEMPORAL_ALPHA
                self._temporal_cache[track_id] = smoothed
                return smoothed
            else:
                self._temporal_cache[track_id] = raw_depth
                return raw_depth

        return raw_depth

    # ------------------------------------------------------------------
    def cleanup_temporal_cache(self, active_track_ids):
        """清理不活跃的时间滤波缓存"""
        if not DEPTH_TEMPORAL_ENABLE:
            return
        for tid in list(self._temporal_cache.keys()):
            if tid not in active_track_ids:
                del self._temporal_cache[tid]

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
