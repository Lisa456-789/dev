"""
YOLO 检测模块 —— 加载模型、推理、结果解析。
"""

from ultralytics import YOLO
from config import MODEL_PATH, YOLO_CONF, DANGER_CLASSES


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
        self.model = YOLO(MODEL_PATH)

    def detect(self, frame, track=True):
        """
        对一帧做推理，返回 Detection 列表。
        frame: RGB numpy array
        """
        results = self.model.track(frame, persist=track, verbose=False, conf=YOLO_CONF)
        r = results[0]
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
