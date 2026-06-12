#!/usr/bin/env python3
"""
双目测距 + YOLO 目标检测 + TTS 语音播报
优化版：多线程流水线架构，大幅提升性能和响应速度

运行:  python3 main.py
    --headless  无GUI（纯语音）
    --quiet     不播报，仅显示
    --legacy    使用旧版串行架构
"""

import cv2
import numpy as np
import time
import argparse
import threading
import queue

from config import (FRAME_W, FRAME_H, YOLO_DETECT_EVERY_N,
                    COOLDOWN_SEC, MAX_ANNOUNCE_PER_FRAME,
                    ANNOUNCE_DISTANCE_NEAR, ANNOUNCE_DISTANCE_FAR,
                    USE_MULTITHREADING, PIPELINE_BUFFER_SIZE,
                    FRAME_TIMEOUT_SEC, WATCHDOG_ENABLE)
from stereo_camera import StereoCamera
from depth_estimator import DepthEstimator
from detector import YOLODetector
from tts_engine import TTSEngine
from performance_monitor import PerformanceMonitor


class StereoAssistant:
    def __init__(self, quiet=False, use_legacy=False):
        self.quiet = quiet
        self.use_legacy = use_legacy

        print("=" * 55)
        print("  双目视觉助手 —— Stereo Depth + YOLO + TTS")
        if not use_legacy:
            print("  [优化版] 多线程流水线架构")
        print("=" * 55)

        # 初始化模块
        self.cam = StereoCamera()
        self.depth_est = DepthEstimator(self.cam)
        self.detector = YOLODetector()
        self.tts = TTSEngine() if not quiet else None
        self.perf = PerformanceMonitor()

        # 播报管理
        self.last_announced = {}
        self._track_history = {}
        self._announced_trend = {}

        # 多线程相关
        self.frame_count = 0
        self.running = True
        self.capture_queue = queue.Queue(maxsize=PIPELINE_BUFFER_SIZE)
        self.depth_queue = queue.Queue(maxsize=PIPELINE_BUFFER_SIZE)
        self.detect_queue = queue.Queue(maxsize=PIPELINE_BUFFER_SIZE)

    # ==================================================================
    # 主运行逻辑
    # ==================================================================
    def run(self, headless=False):
        if self.use_legacy or not USE_MULTITHREADING:
            print("[系统] 使用旧版串行架构")
            self._run_legacy(headless)
        else:
            print("[系统] 使用多线程流水线架构")
            self._run_pipeline(headless)

    # ==================================================================
    # 新版：多线程流水线架构
    # ==================================================================
    def _run_pipeline(self, headless):
        print(f"[系统] 模式: {'无头(语音)' if headless else 'GUI'}"
              f"  {'静音' if self.quiet else '播报'}")

        if not headless:
            cv2.namedWindow("Stereo + YOLO", cv2.WINDOW_NORMAL)

        # 启动工作线程
        threads = [
            threading.Thread(target=self._capture_worker, daemon=True, name="Capture"),
            threading.Thread(target=self._depth_worker, daemon=True, name="Depth"),
        ]
        for t in threads:
            t.start()

        try:
            while self.running:
                frame_start = time.time()
                self.perf.start_stage("main_loop")

                # 从检测队列获取最新结果（非阻塞）
                try:
                    data = self.detect_queue.get(timeout=0.1)
                except queue.Empty:
                    continue

                left_r, detections, depth_map, disparity, mask = data

                # 标注 + 播报
                self.perf.start_stage("annotate")
                display_left = left_r.copy()
                self._annotate(display_left, detections)
                self.perf.end_stage("annotate")

                self.perf.start_stage("announce")
                self._announce(detections)
                self.perf.end_stage("announce")

                # 组装画面
                if not headless:
                    self.perf.start_stage("visualization")
                    self._render_display(display_left, depth_map, disparity, mask)
                    self.perf.end_stage("visualization")

                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break

                self.frame_count += 1
                frame_duration = time.time() - frame_start
                self.perf.frame_done(frame_duration)
                self.perf.end_stage("main_loop")

                # 看门狗检测
                if WATCHDOG_ENABLE:
                    self.perf.check_watchdog(frame_duration, FRAME_TIMEOUT_SEC)

        except KeyboardInterrupt:
            print("\n[系统] 用户中断")
        finally:
            self.running = False
            for t in threads:
                t.join(timeout=1.0)
            cv2.destroyAllWindows()
            self.cam.close()
            if self.detector:
                self.detector.close()
            if self.tts:
                self.tts.close()

    # ------------------------------------------------------------------
    def _capture_worker(self):
        """线程1：相机采集"""
        while self.running:
            try:
                self.perf.start_stage("capture")
                left_r, right_r, grayL, grayR = self.cam.capture_rectified()
                self.perf.end_stage("capture")

                # 传递给深度计算线程
                try:
                    self.capture_queue.put_nowait((left_r, right_r, grayL, grayR))
                except queue.Full:
                    # 队列满，丢弃旧帧
                    try:
                        self.capture_queue.get_nowait()
                        self.capture_queue.put_nowait((left_r, right_r, grayL, grayR))
                    except:
                        pass
            except Exception as e:
                print(f"[采集线程] 异常: {e}")
                time.sleep(0.1)

    # ------------------------------------------------------------------
    def _depth_worker(self):
        """线程2：深度计算 + YOLO检测（合并以减少线程开销）"""
        last_detections = []
        local_frame_count = 0

        while self.running:
            try:
                left_r, right_r, grayL, grayR = self.capture_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            try:
                local_frame_count += 1

                # YOLO检测（每N帧）
                if local_frame_count % YOLO_DETECT_EVERY_N == 0:
                    self.perf.start_stage("yolo")
                    last_detections = self.detector.detect(left_r)
                    self.perf.end_stage("yolo")

                # 提取ROI用于深度优化
                rois = [det.box for det in last_detections] if last_detections else None

                # 深度计算
                self.perf.start_stage("depth")
                disparity, depth_map, mask = self.depth_est.compute(grayL, grayR, rois)
                self.perf.end_stage("depth")

                # 传递给主线程
                try:
                    self.detect_queue.put_nowait((left_r, last_detections, depth_map, disparity, mask))
                except queue.Full:
                    try:
                        self.detect_queue.get_nowait()
                        self.detect_queue.put_nowait((left_r, last_detections, depth_map, disparity, mask))
                    except:
                        pass

            except Exception as e:
                print(f"[深度线程] 异常: {e}")
                time.sleep(0.1)

    # ------------------------------------------------------------------
    def _render_display(self, display_left, depth_map, disparity, mask):
        """渲染显示画面"""
        # 生成可视化
        disp_vis = cv2.normalize(disparity, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        disp_vis[~mask] = 0
        disp_vis = cv2.applyColorMap(disp_vis, cv2.COLORMAP_JET)

        depth_vis = np.clip(depth_map, 0, 4000)
        depth_vis = cv2.normalize(depth_vis, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        depth_vis[~mask] = 0
        depth_vis = cv2.applyColorMap(depth_vis, cv2.COLORMAP_TURBO)

        # 创建右侧占位符（简化版，不显示右相机）
        right_placeholder = np.zeros_like(display_left)
        cv2.putText(right_placeholder, "Optimized Pipeline", (20, FRAME_H // 2),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (100, 100, 100), 1)

        top = np.hstack([display_left, right_placeholder])
        bot = np.hstack([disp_vis, depth_vis])

        # 标签
        for i, t in enumerate(["Left + YOLO", "---"]):
            cv2.putText(top, t, (i * FRAME_W + 5, 18),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
        for i, t in enumerate(["Disparity", "Depth"]):
            cv2.putText(bot, t, (i * FRAME_W + 5, 18),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)

        # FPS
        stats = self.perf.get_stats()
        fps_text = f"FPS:{stats.get('fps', 0):.1f} CPU:{stats.get('cpu_percent', 0):.0f}%"
        cv2.putText(bot, fps_text, (FRAME_W * 2 - 180, FRAME_H - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)

        cv2.imshow("Stereo + YOLO", np.vstack([top, bot]))

    # ==================================================================
    # 旧版：串行架构（兼容性）
    # ==================================================================
    def _run_legacy(self, headless):
        """旧版串行架构"""
        print(f"[系统] 模式: {'无头(语音)' if headless else 'GUI'}"
              f"  {'静音' if self.quiet else '播报'}")

        if not headless:
            cv2.namedWindow("Stereo + YOLO", cv2.WINDOW_NORMAL)

        last_detections = []
        fps_timer = time.time()

        try:
            while True:
                t0 = time.time()

                left_r, right_r, grayL, grayR = self.cam.capture_rectified()
                disparity, depth_map, mask = self.depth_est.compute(grayL, grayR)

                if self.frame_count % YOLO_DETECT_EVERY_N == 0:
                    last_detections = self.detector.detect(left_r)
                detections = last_detections

                display_left = left_r.copy()
                self._annotate(display_left, detections)
                self._announce(detections)

                disp_vis = self.depth_est.disparity_vis()
                depth_vis = self.depth_est.depth_vis()
                top = np.hstack([display_left, right_r])
                bot = np.hstack([disp_vis, depth_vis])

                for i, t in enumerate(["Left + YOLO", "Right"]):
                    cv2.putText(top, t, (i * FRAME_W + 5, 18),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
                for i, t in enumerate(["Disparity", "Depth"]):
                    cv2.putText(bot, t, (i * FRAME_W + 5, 18),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)

                self.frame_count += 1
                if self.frame_count % 30 == 0:
                    elapsed = time.time() - fps_timer
                    fps = 30 / elapsed if elapsed > 0 else 0
                    fps_timer = time.time()
                    cv2.putText(bot, f"FPS:{fps:.1f}", (FRAME_W * 2 - 100, FRAME_H - 8),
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
            if self.tts:
                self.tts.close()

    # ==================================================================
    # 标注和播报逻辑（共用）
    # ==================================================================
    def _annotate(self, frame, detections):
        for det in detections:
            x1, y1, x2, y2 = map(int, det.box)
            # 使用新的深度提取API（带时间滤波和自适应）
            dist_mm = self.depth_est.depth_in_box(
                det.box,
                cls_name=det.cls_name,
                track_id=det.track_id
            )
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

        # 清理过期 track 历史
        active_ids = {det.track_id for det in detections if det.track_id is not None}
        for tid in list(self._track_history.keys()):
            if tid not in active_ids:
                del self._track_history[tid]
                self._announced_trend.pop(tid, None)

        # 清理深度时间滤波缓存
        self.depth_est.cleanup_temporal_cache(active_ids)

        urgent = []
        normal = []

        for det in detections:
            dist_mm = self.depth_est.depth_in_box(
                det.box,
                cls_name=det.cls_name,
                track_id=det.track_id
            )
            tid = det.track_id or f"{det.cls_name}_{int(det.box[0])}"
            now = time.time()
            if tid in self.last_announced:
                if now - self.last_announced[tid] < COOLDOWN_SEC:
                    continue
            self.last_announced[tid] = now

            direction = self._direction(det.box)
            dist_word = self._distance_word(dist_mm) if dist_mm > 0 else ""
            trend = self._trend(det.track_id, dist_mm)

            if trend and dist_word:
                text = f"{direction}{det.cls_cn}{trend}，{dist_word}"
            elif trend:
                text = f"{direction}{det.cls_cn}{trend}"
            elif dist_word:
                text = f"{direction}{dist_word}{det.cls_cn}"
            else:
                text = f"{direction}{det.cls_cn}"

            is_danger = det.cls_name in ("person", "car", "motorcycle", "bicycle")
            if is_danger and 0 < dist_mm < 500:
                urgent.append(text)
            else:
                normal.append(text)

        if urgent:
            text = "，".join(urgent)
            print(f"[播报-紧急] {text}")
            self.tts.speak(text, priority=0)

        if normal:
            text = "，".join(normal[:MAX_ANNOUNCE_PER_FRAME])
            print(f"[播报] {text}")
            self.tts.speak(text, priority=2)

    def _trend(self, track_id, current_dist):
        if track_id is None or current_dist <= 0:
            return ""

        history = self._track_history.get(track_id, [])
        history.append((time.time(), current_dist))
        history = [(t, d) for t, d in history if time.time() - t <= 2.0]
        self._track_history[track_id] = history

        if len(history) < 3:
            return ""

        first_dist = history[0][1]
        last_dist = history[-1][1]
        if first_dist <= 0 or last_dist <= 0:
            return ""

        if last_dist < first_dist * 0.7:
            trend = "靠近中"
        elif last_dist > first_dist * 1.3:
            trend = "远离中"
        else:
            return ""

        last_trend = self._announced_trend.get(track_id)
        if last_trend == trend:
            return ""
        self._announced_trend[track_id] = trend
        return trend

    def _distance_word(self, mm):
        if mm <= 0:
            return ""
        cm = mm / 10
        if cm < 50:
            return f"约{cm:.0f}厘米"
        elif cm < 300:
            s = f"约{cm/100:.1f}米"
            return s.replace(".0米", "米")
        else:
            return "远处"

    def _direction(self, box):
        cx = (box[0] + box[2]) / 2 / FRAME_W
        if cx < 0.20:
            return "左侧"
        elif cx < 0.40:
            return "左前方"
        elif cx < 0.60:
            return "前方"
        elif cx < 0.80:
            return "右前方"
        else:
            return "右侧"


# ======================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="双目视觉助手")
    parser.add_argument("--headless", action="store_true", help="无头模式（仅语音）")
    parser.add_argument("--quiet", action="store_true", help="不播报，仅显示")
    parser.add_argument("--legacy", action="store_true", help="使用旧版串行架构")
    args = parser.parse_args()

    app = StereoAssistant(quiet=args.quiet, use_legacy=args.legacy)
    app.run(headless=args.headless)
