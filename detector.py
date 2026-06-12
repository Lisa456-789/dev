"""
YOLO 检测模块 —— 加载模型、推理、结果解析。
优化版：异步推理、结果缓存。
"""

import os
import threading
import queue
from ultralytics import YOLO
from config import MODEL_PATH, YOLO_CONF, DANGER_CLASSES, YOLO_ASYNC, YOLO_IMGSZ


class Detection:
    __slots__ = ("box", "cls_name", "cls_cn", "conf", "track_id")
    def __init__(self, box, cls_name, cls_cn, conf, track_id):
        self.box = box         # [x1, y1, x2, y2]
        self.cls_name = cls_name  # English
        self.cls_cn = cls_cn      # Chinese
        self.conf = conf
        self.track_id = track_id


class YOLODetector:
    def __init__(self):
        print(f"[YOLO] 加载模型 {MODEL_PATH}")
        if not os.path.exists(MODEL_PATH):
            raise FileNotFoundError(f"YOLO 模型文件不存在: {MODEL_PATH}")
        try:
            self.model = YOLO(MODEL_PATH)
        except Exception as e:
            raise RuntimeError(f"YOLO 模型加载失败: {e}") from e

        # 异步推理相关
        self._async_mode = YOLO_ASYNC
        self._input_queue = queue.Queue(maxsize=2) if self._async_mode else None
        self._result_queue = queue.Queue(maxsize=2) if self._async_mode else None
        self._worker_thread = None
        self._running = True
        self._last_result = []

        if self._async_mode:
            self._worker_thread = threading.Thread(target=self._inference_worker, daemon=True)
            self._worker_thread.start()
            print("[YOLO] 异步推理模式已启用")

    def detect(self, frame, track=True):
        """
        对一帧做推理，返回 Detection 列表。
        frame: RGB numpy array
        """
        if not self._async_mode:
            return self._detect_sync(frame, track)

        # 异步模式：提交任务并尝试获取结果
        try:
            self._input_queue.put_nowait((frame, track))
        except queue.Full:
            # 队列满，丢弃旧帧
            try:
                self._input_queue.get_nowait()
                self._input_queue.put_nowait((frame, track))
            except:
                pass

        # 尝试获取最新结果（非阻塞）
        try:
            self._last_result = self._result_queue.get_nowait()
        except queue.Empty:
            pass

        return self._last_result

    def _detect_sync(self, frame, track):
        """同步推理（原逻辑）"""
        results = self.model.track(frame, persist=track, verbose=False, conf=YOLO_CONF, imgsz=YOLO_IMGSZ)
        return self._parse_results(results[0])

    def _inference_worker(self):
        """后台推理线程"""
        while self._running:
            try:
                frame, track = self._input_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            try:
                results = self.model.track(frame, persist=track, verbose=False, conf=YOLO_CONF, imgsz=YOLO_IMGSZ)
                detections = self._parse_results(results[0])

                # 将结果放入队列（非阻塞，满则丢弃旧结果）
                try:
                    self._result_queue.put_nowait(detections)
                except queue.Full:
                    try:
                        self._result_queue.get_nowait()
                        self._result_queue.put_nowait(detections)
                    except:
                        pass
            except Exception as e:
                print(f"[YOLO] 推理异常: {e}")

    def _parse_results(self, r):
        """解析YOLO结果"""
        if r.boxes is None:
            return []

        detections = []
        for i, (box, cls_id) in enumerate(zip(r.boxes.xyxy, r.boxes.cls)):
            cls_name = self.model.names[int(cls_id)]
            if cls_name not in DANGER_CLASSES:
                continue

            conf = float(r.boxes.conf[i]) if r.boxes.conf is not None else 1.0
            track_id = None
            if r.boxes.id is not None:
                track_id = int(r.boxes.id[i])

            detections.append(Detection(
                box=box.cpu().numpy(),
                cls_name=cls_name,
                cls_cn=DANGER_CLASSES[cls_name],
                conf=conf,
                track_id=track_id,
            ))
        return detections

    def close(self):
        """关闭检测器"""
        if self._async_mode:
            self._running = False
            if self._worker_thread:
                self._worker_thread.join(timeout=1.0)
