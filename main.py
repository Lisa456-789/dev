#!/usr/bin/env python3
"""
双目测距 + YOLO 目标检测 + TTS 语音播报
运行:  python3 main.py
    --headless  无GUI（纯语音）
    --quiet     不播报，仅显示
"""

import cv2
import numpy as np
import time
import argparse

from config import (FRAME_W, FRAME_H, YOLO_DETECT_EVERY_N,
                    COOLDOWN_SEC, MAX_ANNOUNCE_PER_FRAME,
                    ANNOUNCE_DISTANCE_NEAR, ANNOUNCE_DISTANCE_FAR)
from stereo_camera import StereoCamera
from depth_estimator import DepthEstimator
from detector import YOLODetector
from tts_engine import TTSEngine


class StereoAssistant:
    def __init__(self, quiet=False):
        self.quiet = quiet

        print("=" * 55)
        print("  双目视觉助手 —— Stereo Depth + YOLO + TTS")
        print("=" * 55)

        self.cam = StereoCamera()
        self.depth_est = DepthEstimator(self.cam)
        self.detector = YOLODetector()
        self.tts = TTSEngine() if not quiet else None

        self.last_announced = {}
        self.last_detections = []
        self.frame_count = 0
        self.fps = 0
        self.fps_timer = time.time()

    # ------------------------------------------------------------------
    def run(self, headless=False):
        print(f"[系统] 模式: {'无头(语音)' if headless else 'GUI'}"
              f"  {'静音' if self.quiet else '播报'}")

        if not headless:
            cv2.namedWindow("Stereo + YOLO", cv2.WINDOW_NORMAL)

        try:
            while True:
                t0 = time.time()

                left_r, right_r, grayL, grayR = self.cam.capture_rectified()

                # ---- 深度（每帧都算） ----
                disparity, depth_map, mask = self.depth_est.compute(grayL, grayR)

                # ---- YOLO（每 N 帧跑一次） ----
                if self.frame_count % YOLO_DETECT_EVERY_N == 0:
                    self.last_detections = self.detector.detect(left_r)
                detections = self.last_detections

                # ---- 标注 + 播报 ----
                display_left = left_r.copy()
                self._annotate(display_left, detections)
                self._announce(detections)

                # ---- 组装画面 ----
                disp_vis = self.depth_est.disparity_vis()
                depth_vis = self.depth_est.depth_vis()
                top = np.hstack([display_left, right_r])
                bot = np.hstack([disp_vis, depth_vis])

                # 标签
                for i, t in enumerate(["Left + YOLO", "Right"]):
                    cv2.putText(top, t, (i * FRAME_W + 5, 18),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
                for i, t in enumerate(["Disparity", "Depth"]):
                    cv2.putText(bot, t, (i * FRAME_W + 5, 18),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)

                # FPS
                self.frame_count += 1
                if self.frame_count % 30 == 0:
                    self.fps = 30 / (time.time() - self.fps_timer)
                    self.fps_timer = time.time()
                cv2.putText(bot, f"FPS:{self.fps:.1f}", (FRAME_W * 2 - 100, FRAME_H - 8),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)

                if not headless:
                    cv2.imshow("Stereo + YOLO", np.vstack([top, bot]))
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
                else:
                    dt = time.time() - t0
                    if dt < 0.05:
                        time.sleep(0.05 - dt)

        except KeyboardInterrupt:
            print("\n[系统] 用户中断")
        finally:
            cv2.destroyAllWindows()
            self.cam.close()

    # ------------------------------------------------------------------
    def _annotate(self, frame, detections):
        for det in detections:
            x1, y1, x2, y2 = map(int, det.box)
            # 获取真实距离
            dist_mm = self.depth_est.depth_in_box(det.box)
            if dist_mm > 0:
                label = f"{det.cls_cn} {dist_mm/10:.0f}cm"
            else:
                label = f"{det.cls_cn} ?cm"
            color = (0, 0, 255) if (dist_mm > 0 and dist_mm < 1000) else (0, 255, 0)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(frame, label, (x1, y1 - 8),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

    # ------------------------------------------------------------------
    def _announce(self, detections):
        if self.quiet or self.tts is None:
            return

        # 按距离排序（近的优先）
        scored = []
        for det in detections:
            dist_mm = self.depth_est.depth_in_box(det.box)
            scored.append((det, dist_mm))
        scored.sort(key=lambda x: x[1] if x[1] > 0 else 99999)

        announcements = []
        for det, dist_mm in scored[:MAX_ANNOUNCE_PER_FRAME]:
            tid = det.track_id or f"{det.cls_name}_{int(det.box[0])}"
            now = time.time()
            if tid in self.last_announced:
                if now - self.last_announced[tid] < COOLDOWN_SEC:
                    continue
            self.last_announced[tid] = now

            direction = self._direction(det.box)
            dist_word = ""
            if dist_mm > 0:
                if dist_mm < ANNOUNCE_DISTANCE_NEAR:
                    dist_word = "很近"
                elif dist_mm > ANNOUNCE_DISTANCE_FAR:
                    dist_word = "远处"
                # 中间距离不加描述词
            announcements.append(f"{direction}{dist_word}{det.cls_cn}")

        if announcements:
            text = "，".join(announcements)
            print(f"[播报] {text}")
            self.tts.speak(text)

    def _direction(self, box):
        cx = (box[0] + box[2]) / 2 / FRAME_W
        if cx < 0.33:
            return "左侧"
        elif cx > 0.67:
            return "右侧"
        return "前方"


# ======================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="双目视觉助手")
    parser.add_argument("--headless", action="store_true", help="无头模式（仅语音）")
    parser.add_argument("--quiet", action="store_true", help="不播报，仅显示")
    args = parser.parse_args()

    app = StereoAssistant(quiet=args.quiet)
    app.run(headless=args.headless)
