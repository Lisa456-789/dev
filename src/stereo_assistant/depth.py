"""SGBM disparity and depth estimation."""

from __future__ import annotations

import logging
from typing import Literal, Sequence

from .config import DepthConfig


LOGGER = logging.getLogger(__name__)
DepthMethod = Literal["median", "closest", "bottom_center"]


class DepthEstimator:
    def __init__(self, focal_px: float, baseline_mm: float, config: DepthConfig) -> None:
        import cv2
        import numpy as np

        self._cv2 = cv2
        self._np = np
        self.focal_px = focal_px
        self.baseline_mm = baseline_mm
        self.config = config
        block = config.block_size
        self._matcher = cv2.StereoSGBM_create(
            minDisparity=config.min_disparity,
            numDisparities=config.num_disparities,
            blockSize=block,
            P1=8 * block**2,
            P2=32 * block**2,
            disp12MaxDiff=1,
            uniquenessRatio=10,
            speckleWindowSize=100,
            speckleRange=32,
            mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY,
        )
        self._right_matcher = None
        self._wls_filter = None
        if config.use_wls:
            try:
                self._right_matcher = cv2.ximgproc.createRightMatcher(self._matcher)
                self._wls_filter = cv2.ximgproc.createDisparityWLSFilter(self._matcher)
                self._wls_filter.setLambda(8000)
                self._wls_filter.setSigmaColor(1.5)
            except (cv2.error, AttributeError):
                LOGGER.warning("WLS 不可用，回退到原始 SGBM")

        self.disparity = None
        self.depth_map = None
        self.mask = None
        self._depth_buffer = None

    def compute(self, gray_left, gray_right):
        np = self._np
        disparity_left = self._matcher.compute(gray_left, gray_right)
        if self._wls_filter is not None and self._right_matcher is not None:
            disparity_right = self._right_matcher.compute(gray_right, gray_left)
            raw = self._wls_filter.filter(
                disparity_left, gray_left, None, disparity_right
            )
        else:
            raw = disparity_left
        self.disparity = raw.astype(np.float32) / 16.0

        valid_disparity = (
            (self.disparity > self.config.min_disparity)
            & (
                self.disparity
                < self.config.min_disparity + self.config.num_disparities
            )
        )
        if self._depth_buffer is None or self._depth_buffer.shape != self.disparity.shape:
            self._depth_buffer = np.zeros_like(self.disparity)
        else:
            self._depth_buffer.fill(0)

        self._depth_buffer[valid_disparity] = (
            self.focal_px
            * self.baseline_mm
            / self.disparity[valid_disparity]
        )
        self.mask = (
            valid_disparity
            & (self._depth_buffer >= self.config.min_depth_mm)
            & (self._depth_buffer <= self.config.max_depth_mm)
        )
        self._depth_buffer[~self.mask] = 0
        self.depth_map = self._depth_buffer
        return self.disparity, self.depth_map, self.mask

    def depth_in_box(
        self, box: Sequence[float], method: DepthMethod = "median"
    ) -> float:
        if self.depth_map is None or self.mask is None:
            return -1.0
        x1, y1, x2, y2 = map(int, box)
        height, width = self.depth_map.shape
        x1, x2 = max(x1, 0), min(x2, width)
        y1, y2 = max(y1, 0), min(y2, height)
        if x1 >= x2 or y1 >= y2:
            return -1.0

        if method == "bottom_center":
            center_x = (x1 + x2) // 2
            roi_x = slice(max(center_x - 4, 0), min(center_x + 5, width))
            roi_y = slice(max(y2 - 10, 0), min(y2 + 2, height))
        else:
            roi_x, roi_y = slice(x1, x2), slice(y1, y2)

        values = self.depth_map[roi_y, roi_x][self.mask[roi_y, roi_x]]
        if not values.size:
            return -1.0
        if method == "closest":
            return float(self._np.percentile(values, 10))
        return float(self._np.median(values))

    def disparity_visualization(self):
        if self.disparity is None or self.mask is None:
            return None
        cv2, np = self._cv2, self._np
        image = cv2.normalize(
            self.disparity, None, 0, 255, cv2.NORM_MINMAX
        ).astype(np.uint8)
        image[~self.mask] = 0
        return cv2.applyColorMap(image, cv2.COLORMAP_JET)

    def depth_visualization(self, max_mm: float = 4000):
        if self.depth_map is None or self.mask is None:
            return None
        cv2, np = self._cv2, self._np
        clipped = np.clip(self.depth_map, 0, max_mm)
        image = cv2.normalize(clipped, None, 0, 255, cv2.NORM_MINMAX).astype(
            np.uint8
        )
        image[~self.mask] = 0
        return cv2.applyColorMap(image, cv2.COLORMAP_TURBO)
